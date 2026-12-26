import unittest
from dataclasses import replace

from router_setup.plan import build_plan, format_plan
from router_setup.settings import Ipv6Mode, WanSettings
from tests.examples import ROUTER

DHCPV6_ROUTER = replace(ROUTER, wan=WanSettings("em0", ipv6_mode=Ipv6Mode.DHCPV6))


class PlanTests(unittest.TestCase):
    def test_every_changed_file_is_backed_up(self):
        plan = build_plan(ROUTER)
        self.assertLessEqual(set(plan.files), set(plan.changed_files))
        for path in (
            "/usr/local/etc/dnsmasq.conf",
            "/etc/pf.conf",
            "/etc/pf/filtering/home.conf",
            "/etc/rc.conf",
            "/etc/rc.conf.local",
            "/etc/resolvconf.conf",
        ):
            with self.subTest(path):
                self.assertIn(path, plan.changed_files)

    def test_dhcpv6_client_is_only_added_when_used(self):
        self.assertEqual(build_plan(ROUTER).packages, ("dnsmasq",))

        plan = build_plan(DHCPV6_ROUTER)
        self.assertEqual(plan.packages, ("dnsmasq", "dhcp6"))
        self.assertIn(
            "interface em0 {\n    send ia-na 0;\n};",
            plan.files["/usr/local/etc/dhcp6c.conf"],
        )

    def test_text_shows_everything_in_the_plan(self):
        plan = build_plan(DHCPV6_ROUTER)
        text = format_plan(plan)
        self.assertIn("pkg install dnsmasq dhcp6\n", text)
        for path, contents in plan.files.items():
            with self.subTest(path):
                self.assertIn(path, text)
                self.assertIn(contents.rstrip(), text)
        self.assertIn("sysrc 'ifconfig_em1=inet 192.168.10.1/24'\n", text)


if __name__ == "__main__":
    unittest.main()
