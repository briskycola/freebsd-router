import unittest
from dataclasses import replace
from ipaddress import IPv4Address, IPv4Interface, IPv6Address, IPv6Interface

from router_setup.rc_conf import SysrcSetting, build_sysrc_settings
from router_setup.settings import (
    DnsSettings,
    Ipv4Mode,
    Ipv6Mode,
    StaticIpv4,
    StaticIpv6,
    WanSettings,
)
from tests.examples import GUEST, HOME, ROUTER


def sysrc_values(settings):
    """Return the sysrc settings as a simple {name: value} dictionary."""
    return {
        setting.name: setting.value
        for group in build_sysrc_settings(settings).values()
        for setting in group
    }


class SysrcSettingTests(unittest.TestCase):
    def test_commands(self):
        cases = {
            ("sysrc", "pf_enable=YES"): SysrcSetting("pf_enable", "YES"),
            ("sysrc", "cloned_interfaces+=bridge0"): SysrcSetting(
                "cloned_interfaces", "bridge0", add_to_list=True
            ),
            ("sysrc", "-f", "/etc/other.conf", "a=b"): SysrcSetting(
                "a", "b", file="/etc/other.conf"
            ),
        }
        for command, setting in cases.items():
            with self.subTest(command=command):
                self.assertEqual(setting.command, command)


class WanTests(unittest.TestCase):
    def assert_wan_values(self, wan, expected):
        values = sysrc_values(replace(ROUTER, wan=wan))
        self.assertEqual(values, values | expected)

    def test_dhcp(self):
        self.assert_wan_values(
            WanSettings("em0"), {"ifconfig_em0": "DHCP", "defaultrouter": "NO"}
        )

    def test_static_ipv4(self):
        static = StaticIpv4(
            IPv4Interface("203.0.113.10/24"), IPv4Address("203.0.113.1")
        )
        self.assert_wan_values(
            WanSettings("em0", ipv4_mode=Ipv4Mode.STATIC, ipv4_static=static),
            {"ifconfig_em0": "inet 203.0.113.10/24", "defaultrouter": "203.0.113.1"},
        )

    def test_automatic_ipv6(self):
        for mode, dhcp6c_enable, dhcp6c_interfaces in (
            (Ipv6Mode.SLAAC, "NO", ""),
            (Ipv6Mode.DHCPV6, "YES", "em0"),
        ):
            with self.subTest(mode=mode):
                self.assert_wan_values(
                    WanSettings("em0", ipv6_mode=mode),
                    {
                        "ifconfig_em0_ipv6": "inet6 accept_rtadv",
                        "ipv6_defaultrouter": "NO",
                        "ipv6_cpe_wanif": "em0",
                        "rtsold_enable": "YES",
                        "dhcp6c_enable": dhcp6c_enable,
                        "dhcp6c_interfaces": dhcp6c_interfaces,
                    },
                )

    def test_static_ipv6(self):
        for gateway, expected_gateway in (
            ("2001:db8::1", "2001:db8::1"),
            ("fe80::1", "fe80::1%em0"),
        ):
            with self.subTest(gateway=gateway):
                static = StaticIpv6(
                    IPv6Interface("2001:db8::10/64"), IPv6Address(gateway)
                )
                self.assert_wan_values(
                    WanSettings("em0", ipv6_mode=Ipv6Mode.STATIC, ipv6_static=static),
                    {
                        "ifconfig_em0_ipv6": "inet6 2001:db8::10/64",
                        "ipv6_defaultrouter": expected_gateway,
                        "ipv6_cpe_wanif": "NO",
                        "rtsold_enable": "NO",
                    },
                )

    def test_ipv6_off(self):
        self.assert_wan_values(
            WanSettings("em0", ipv6_mode=Ipv6Mode.OFF),
            {"ifconfig_em0_ipv6": "", "ipv6_cpe_wanif": "NO", "rtsold_enable": "NO"},
        )


class LanTests(unittest.TestCase):
    def test_single_port(self):
        self.assertEqual(
            build_sysrc_settings(ROUTER)["LAN: Home"],
            [
                SysrcSetting("ifconfig_em1", "inet 192.168.10.1/24"),
                SysrcSetting("ifconfig_em1_ipv6", "inet6 fd12:3456:789a::1/64"),
            ],
        )

    def test_bridge(self):
        self.assertEqual(
            build_sysrc_settings(ROUTER)["LAN: Guest"],
            [
                SysrcSetting("cloned_interfaces", "bridge0", add_to_list=True),
                SysrcSetting("ifconfig_em2", "up"),
                SysrcSetting("ifconfig_em2_ipv6", ""),
                SysrcSetting("ifconfig_em3", "up"),
                SysrcSetting("ifconfig_em3_ipv6", ""),
                SysrcSetting(
                    "ifconfig_bridge0", "inet 192.168.20.1/24 addm em2 addm em3 up"
                ),
                SysrcSetting(
                    "ifconfig_bridge0_ipv6",
                    "inet6 fd12:3456:789a:1::1/64 auto_linklocal",
                ),
            ],
        )

    def test_ipv6_can_be_left_out(self):
        lans = (replace(HOME, ipv6=None), replace(GUEST, ipv6=None))
        values = sysrc_values(replace(ROUTER, lans=lans))
        self.assertEqual(values["ifconfig_em1_ipv6"], "")
        self.assertEqual(values["ifconfig_bridge0_ipv6"], "")
        self.assertEqual(values["gateway_enable"], "YES")
        self.assertEqual(values["ipv6_gateway_enable"], "NO")


class ServiceTests(unittest.TestCase):
    def test_router_services_are_enabled(self):
        values = sysrc_values(ROUTER)
        for name in ("gateway_enable", "pf_enable", "dnsmasq_enable", "sshd_enable"):
            with self.subTest(name):
                self.assertEqual(values[name], "YES")

    def test_sshd_is_left_alone_when_no_lan_uses_it(self):
        router = replace(ROUTER, lans=(replace(HOME, allow_ssh=False),))
        self.assertNotIn("sshd_enable", sysrc_values(router))

    def test_isp_dns_is_passed_to_dnsmasq(self):
        router = replace(ROUTER, dns=DnsSettings(use_isp=True))
        self.assertEqual(
            sysrc_values(router)["dnsmasq_resolv"], "/var/run/dnsmasq-resolv.conf"
        )
        self.assertEqual(sysrc_values(ROUTER)["dnsmasq_resolv"], "")


if __name__ == "__main__":
    unittest.main()
