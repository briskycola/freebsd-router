import tempfile
import unittest
from dataclasses import replace
from ipaddress import IPv4Address, IPv4Interface, IPv6Interface, ip_address
from pathlib import Path

from router_setup.dns_providers import DNS_PROVIDERS
from router_setup.settings import DnsSettings, Ipv4Mode, Ipv6Mode
from router_setup.settings_file import load_settings
from router_setup.system import NetworkInterface
from router_setup.tui import DEFAULT_SETTINGS, SetupScreens, run_steps
from tests.examples import ROUTER

BACK = None
# Leaves the form as it is and presses Next.
KEEP = "keep"

INTERFACES = [
    NetworkInterface(name, "00:11:22:33:44:55", "active")
    for name in ("em0", "em1", "em2", "em3")
]


class FakeDialog:
    """Gives scripted answers and remembers the messages that were shown."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.messages = []
        self.viewed = ""

    def message(self, title, text):
        self.messages.append(text)

    def view_file(self, title, path):
        self.viewed = Path(path).read_text()

    def confirm(self, title, text):
        return self.answers.pop(0)

    def choose(self, title, text, items, default=""):
        answer = self.answers.pop(0)
        if answer is KEEP:
            answer = default
        if answer is not BACK and answer not in items:
            raise AssertionError(f"{title}: {answer!r} is not one of {list(items)}")
        return answer

    def choose_many(self, title, text, items, selected):
        answer = self.answers.pop(0)
        if answer is KEEP:
            answer = list(selected)
        if answer is not BACK and not set(answer) <= set(items):
            raise AssertionError(f"{title}: {answer!r} is not in {list(items)}")
        return answer

    def fill_in(self, title, text, fields):
        answer = self.answers.pop(0)
        if answer is KEEP:
            return list(fields.values())
        if answer is not BACK and len(answer) != len(fields):
            raise AssertionError(f"{title}: {answer!r} does not fit {list(fields)}")
        return answer


START = ["Start", ["router"], "em0", "dhcp", "slaac"]
# Accepts all suggestions for a LAN after its name and ports.
LAN_DEFAULTS = [KEEP, "Yes", KEEP, "Yes", KEEP]
ADD_HOME = ["Add", ["Home"], ["em1"], *LAN_DEFAULTS, ["SSH"]]
FINISH = ["Continue", "Quad9", "Apply", True]


class RunStepsTests(unittest.TestCase):
    def test_going_back_repeats_the_previous_step(self):
        visited = []
        answers = {"b": [None, "b"]}

        def step(name):
            def run(value):
                visited.append(name)
                results = answers.get(name)
                result = results.pop(0) if results else name
                return None if result is None else value + result

            return run

        run_steps([step("a"), step("b"), step("c")], "")
        self.assertEqual(visited, ["a", "b", "a", "b", "c"])

    def test_going_back_from_the_first_step(self):
        self.assertIsNone(run_steps([lambda value: None], ""))


class SetupScreensTests(unittest.TestCase):
    def run_screens(self, *answers, start=DEFAULT_SETTINGS):
        self.dialog = FakeDialog(answers)
        result = SetupScreens(self.dialog, INTERFACES).run(start)
        self.assertEqual(self.dialog.answers, [], "Some answers were not used")
        return result

    def test_simple_setup(self):
        settings = self.run_screens(*START, *ADD_HOME, *FINISH)
        self.assertEqual(settings.hostname, "router")
        self.assertEqual(settings.wan.interface, "em0")
        self.assertEqual(settings.dns, DNS_PROVIDERS["Quad9"])
        self.assertEqual(self.dialog.messages, [])

        (lan,) = settings.lans
        self.assertEqual((lan.name, lan.ports, lan.bridge), ("Home", ("em1",), None))
        self.assertEqual(lan.ipv4, IPv4Interface("192.168.10.1/24"))
        self.assertIsNotNone(lan.ipv6)
        self.assertEqual(lan.dhcp.first, IPv4Address("192.168.10.128"))
        self.assertTrue(lan.allow_ssh)
        self.assertFalse(lan.allow_other_lans)

    def test_second_lan_can_be_bridged(self):
        add_guest = ["Add", ["Guest"], ["em2", "em3"], *LAN_DEFAULTS, []]
        settings = self.run_screens(*START, *ADD_HOME, *add_guest, *FINISH)
        home, guest = settings.lans
        self.assertEqual(guest.bridge, "bridge0")
        self.assertFalse(home.ipv4.network.overlaps(guest.ipv4.network))
        self.assertFalse(home.ipv6.network.overlaps(guest.ipv6.network))

    def test_static_wan(self):
        settings = self.run_screens(
            *["Start", KEEP, "em0"],
            *["static", ["203.0.113.10/24", "203.0.113.1"]],
            *["static", ["2001:db8::10/64", "fe80::1"]],
            *ADD_HOME,
            *FINISH,
        )
        self.assertEqual(settings.wan.ipv4_mode, Ipv4Mode.STATIC)
        self.assertEqual(settings.wan.ipv4_static.gateway, IPv4Address("203.0.113.1"))
        self.assertEqual(settings.wan.ipv6_mode, Ipv6Mode.STATIC)

    def test_existing_settings_can_be_kept(self):
        answers = ["Start", KEEP, KEEP, KEEP, KEEP, "Continue", KEEP, "Apply", True]
        self.assertEqual(self.run_screens(*answers, start=ROUTER), ROUTER)

    def test_mistakes_are_explained_and_asked_again(self):
        cases = {
            "hostname": (["Start", ["-bad"]], [["router"], *START[2:], *ADD_HOME]),
            "Add the network size": (
                [*START[:3], "static", ["203.0.113.10", "203.0.113.1"]],
                [["203.0.113.10/24", "203.0.113.1"], "slaac", *ADD_HOME],
            ),
            "at least one port": (
                [*START, "Add", ["Home"], []],
                [["em1"], *LAN_DEFAULTS, []],
            ),
            "whole number": (
                [*START, "Add", ["Home"], ["em1"], KEEP, "Yes", KEEP, "Yes"]
                + [["192.168.10.100", "192.168.10.200", "soon"]],
                [["192.168.10.100", "192.168.10.200", "12"], []],
            ),
        }
        for expected_text, (mistake, rest) in cases.items():
            with self.subTest(expected_text):
                self.assertIsNotNone(self.run_screens(*mistake, *rest, *FINISH))
                self.assertEqual(len(self.dialog.messages), 1)
                self.assertIn(expected_text, self.dialog.messages[0])

    def test_lans_cannot_clash(self):
        settings = self.run_screens(
            *START,
            *ADD_HOME,
            *["Add", ["Home"], ["Guest"], ["em2"]],
            *[["192.168.10.5/24"], ["192.168.20.1/24"], "No", "No", []],
            *FINISH,
        )
        self.assertEqual(len(settings.lans), 2)
        self.assertIn("already a LAN named Home", self.dialog.messages[0])
        self.assertIn("overlapping IPv4", self.dialog.messages[1])

    def test_lan_can_be_edited_and_removed(self):
        settings = self.run_screens(
            *["Start", KEEP, KEEP, KEEP, KEEP],
            *["1", "Edit", ["Office"], KEEP, ["10.1.1.1/24"], "No", "Yes", KEEP, KEEP],
            *["2", "Remove"],
            *FINISH,
            start=ROUTER,
        )
        (lan,) = settings.lans
        self.assertEqual((lan.name, lan.ports), ("Office", ("em1",)))
        self.assertIsNone(lan.ipv6)
        # The DHCP range follows the new address.
        self.assertEqual(lan.dhcp.first, IPv4Address("10.1.1.128"))
        self.assertTrue(lan.allow_ssh)

    def test_cancelled_edit_changes_nothing(self):
        settings = self.run_screens(
            *["Start", KEEP, KEEP, KEEP, KEEP],
            *["1", "Edit", ["Office"], BACK, BACK],
            *["Continue", KEEP, "Apply", True],
            start=ROUTER,
        )
        self.assertEqual(settings, ROUTER)

    def test_no_more_lans_than_ports(self):
        add_guest = ["Add", ["Guest"], ["em2", "em3"], *LAN_DEFAULTS, []]
        self.run_screens(*START, *ADD_HOME, *add_guest, "Add", *FINISH)
        self.assertIn("already in use", self.dialog.messages[0])

    def test_dns_choices(self):
        cases = (
            (["ISP"], DnsSettings(use_isp=True)),
            (["Google"], DNS_PROVIDERS["Google"]),
            (
                ["Custom", BACK, "Custom", ["192.0.2.53", "", "", ""]],
                DnsSettings(servers=(ip_address("192.0.2.53"),)),
            ),
        )
        for answers, expected in cases:
            with self.subTest(answers=answers):
                settings = self.run_screens(
                    *START, *ADD_HOME, "Continue", *answers, "Apply", True
                )
                self.assertEqual(settings.dns, expected)

    def test_long_custom_dns_list_is_kept(self):
        servers = tuple(ip_address(f"192.0.2.{number}") for number in range(1, 7))
        router = replace(ROUTER, dns=DnsSettings(servers=servers))
        settings = self.run_screens(
            *["Start", KEEP, KEEP, KEEP, KEEP],
            *["Continue", "Custom", KEEP, "Apply", True],
            start=router,
        )
        self.assertEqual(settings, router)

    def test_problems_from_going_back_are_found(self):
        # After setting up a LAN on em1, go back and choose em1 for the WAN too.
        settings = self.run_screens(
            *START,
            *ADD_HOME,
            *[BACK, BACK, BACK, "em1", "dhcp", "slaac", "Continue"],
            *["1", "Edit", KEEP, ["em2"], *LAN_DEFAULTS, KEEP],
            *FINISH,
        )
        self.assertIn("em1 is used more than once", self.dialog.messages[0])
        self.assertEqual(settings.lans[0].ports, ("em2",))

    def test_review(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "router.json"
            settings = self.run_screens(
                *START,
                *ADD_HOME,
                *["Continue", "Quad9", "Details", "Save", [str(path)]],
                # Saving again asks before replacing the file.
                *["Save", [str(path)], False],
                # Saying no to the last question returns to the review.
                *["Apply", False, "Apply", True],
            )
            self.assertEqual(load_settings(path), settings)
        self.assertIn("/etc/pf.conf", self.dialog.viewed)

    def test_quitting(self):
        self.assertIsNone(self.run_screens("Quit"))
        self.assertIsNone(self.run_screens("Start", BACK, BACK))

    def test_ipv6_address_is_kept_when_editing(self):
        settings = self.run_screens(
            *["Start", KEEP, KEEP, KEEP, KEEP],
            *["1", "Edit", KEEP, KEEP, KEEP, "Yes", KEEP, KEEP, KEEP, KEEP],
            *["Continue", KEEP, "Apply", True],
            start=replace(ROUTER, lans=ROUTER.lans[:1]),
        )
        self.assertEqual(settings.lans[0].ipv6, IPv6Interface("fd12:3456:789a::1/64"))


if __name__ == "__main__":
    unittest.main()
