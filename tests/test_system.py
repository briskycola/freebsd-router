import sys
import unittest
from unittest.mock import patch

from router_setup import system
from router_setup.system import (
    CommandError,
    NetworkInterface,
    SystemCheckError,
    check_system,
    list_network_interfaces,
    parse_interface,
    run_command,
)

EM0_OUTPUT = """\
em0: flags=1008843<UP,BROADCAST,RUNNING,SIMPLEX,MULTICAST,LOWER_UP> metric 0 mtu 1500
\toptions=4e504bb<RXCSUM,TXCSUM,VLAN_MTU,VLAN_HWTAGGING,LRO>
\tether 00:11:22:33:44:55
\tinet 203.0.113.10 netmask 0xffffff00 broadcast 203.0.113.255
\tmedia: Ethernet autoselect (1000baseT <full-duplex>)
\tstatus: active
"""
IGB0_OUTPUT = """\
igb0: flags=8802<BROADCAST,SIMPLEX,MULTICAST> metric 0 mtu 1500
\tether 00:11:22:33:44:66
\tmedia: Ethernet autoselect
\tstatus: no carrier
"""


class CheckSystemTests(unittest.TestCase):
    def check(self, name="FreeBSD", release="14.3-RELEASE-p2", user_id=0):
        """Run check_system as if on the given machine."""
        with (
            patch.object(system.platform, "system", return_value=name),
            patch.object(system.platform, "release", return_value=release),
            patch.object(system.os, "geteuid", return_value=user_id),
        ):
            check_system()

    def test_supported_systems(self):
        for release in ("14.0-RELEASE", "15.0-RELEASE-p1", "16.0-CURRENT"):
            with self.subTest(release=release):
                self.check(release=release)

    def test_other_operating_systems_are_rejected(self):
        with self.assertRaisesRegex(SystemCheckError, "only runs on FreeBSD"):
            self.check(name="Linux")

    def test_old_releases_are_rejected(self):
        with self.assertRaisesRegex(SystemCheckError, "14 or newer"):
            self.check(release="13.5-RELEASE")

    def test_root_is_required(self):
        with self.assertRaisesRegex(SystemCheckError, "as root"):
            self.check(user_id=1001)


class RunCommandTests(unittest.TestCase):
    def test_output_is_returned(self):
        self.assertEqual(run_command(sys.executable, "-c", "print('hi')"), "hi\n")

    def test_failure_includes_the_error_message(self):
        with self.assertRaisesRegex(CommandError, "it broke"):
            run_command(sys.executable, "-c", "import sys; sys.exit('it broke')")

    def test_missing_command(self):
        with self.assertRaisesRegex(CommandError, "not found: no-such-command"):
            run_command("no-such-command")


class InterfaceTests(unittest.TestCase):
    def test_only_physical_interfaces_are_listed(self):
        outputs = {
            ("ifconfig", "-l", "ether"): "em0 igb0 bridge0 epair0a\n",
            ("ifconfig", "-C"): "bridge epair lo\n",
            ("ifconfig", "em0"): EM0_OUTPUT,
            ("ifconfig", "igb0"): IGB0_OUTPUT,
        }
        with patch.object(
            system, "run_command", side_effect=lambda *command: outputs[command]
        ):
            interfaces = list_network_interfaces()

        self.assertEqual(
            interfaces,
            [
                NetworkInterface("em0", "00:11:22:33:44:55", "active"),
                NetworkInterface("igb0", "00:11:22:33:44:66", "no carrier"),
            ],
        )
        self.assertTrue(interfaces[0].is_connected)
        self.assertFalse(interfaces[1].is_connected)

    def test_missing_details_are_unknown(self):
        interface = parse_interface("ue0", "ue0: flags=8802<BROADCAST> mtu 1500\n")
        self.assertEqual(interface, NetworkInterface("ue0", "unknown", "unknown"))


if __name__ == "__main__":
    unittest.main()
