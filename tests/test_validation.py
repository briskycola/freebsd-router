import unittest
from dataclasses import replace
from ipaddress import (
    IPv4Address,
    IPv4Interface,
    IPv6Address,
    IPv6Interface,
    ip_address,
)

from router_setup.dns_providers import DNS_PROVIDERS
from router_setup.settings import (
    DhcpRange,
    DnsSettings,
    Ipv4Mode,
    Ipv6Mode,
    LanSettings,
    RouterSettings,
    StaticIpv4,
    StaticIpv6,
    WanSettings,
)
from router_setup.validation import (
    validate_dns,
    validate_hostname,
    validate_interfaces_exist,
    validate_lan,
    validate_settings,
    validate_wan,
)

# An example router with one plain LAN and one bridged LAN.
HOME = LanSettings(
    name="Home",
    ports=("em1",),
    ipv4=IPv4Interface("192.168.10.1/24"),
    ipv6=IPv6Interface("fd12:3456:789a::1/64"),
    dhcp=DhcpRange(IPv4Address("192.168.10.100"), IPv4Address("192.168.10.200")),
    allow_ssh=True,
)
GUEST = LanSettings(
    name="Guest",
    ports=("em2", "em3"),
    bridge="bridge0",
    ipv4=IPv4Interface("192.168.20.1/24"),
    ipv6=IPv6Interface("fd12:3456:789a:1::1/64"),
    dhcp=DhcpRange(IPv4Address("192.168.20.100"), IPv4Address("192.168.20.200")),
)
ROUTER = RouterSettings(
    hostname="router",
    wan=WanSettings(interface="em0"),
    lans=(HOME, GUEST),
    dns=DNS_PROVIDERS["Quad9"],
)


class ValidationTestCase(unittest.TestCase):
    def assert_problem(self, problems, expected_text):
        """Check that exactly one problem was found and it says what we expect."""
        self.assertEqual(len(problems), 1, problems)
        self.assertIn(expected_text, problems[0])


class HostnameTests(ValidationTestCase):
    def test_valid_hostnames(self):
        for hostname in ("router", "Router-1", "router.home.arpa"):
            with self.subTest(hostname=hostname):
                self.assertEqual(validate_hostname(hostname), [])

    def test_invalid_hostnames(self):
        for hostname in ("", "-router", "my router", "a..b", "x" * 64, 'r"; reboot'):
            with self.subTest(hostname=hostname):
                self.assert_problem(validate_hostname(hostname), "hostname")


class WanTests(ValidationTestCase):
    def static_ipv4(self, address, gateway):
        static = StaticIpv4(IPv4Interface(address), IPv4Address(gateway))
        return WanSettings("em0", ipv4_mode=Ipv4Mode.STATIC, ipv4_static=static)

    def static_ipv6(self, address, gateway):
        static = StaticIpv6(IPv6Interface(address), IPv6Address(gateway))
        return WanSettings("em0", ipv6_mode=Ipv6Mode.STATIC, ipv6_static=static)

    def test_automatic_modes(self):
        for mode in (Ipv6Mode.OFF, Ipv6Mode.SLAAC, Ipv6Mode.DHCPV6):
            with self.subTest(mode=mode):
                self.assertEqual(validate_wan(WanSettings("em0", ipv6_mode=mode)), [])

    def test_valid_static_addresses(self):
        for wan in (
            self.static_ipv4("203.0.113.10/24", "203.0.113.1"),
            self.static_ipv4("203.0.113.0/31", "203.0.113.1"),
            self.static_ipv6("2001:db8::10/64", "2001:db8::1"),
            self.static_ipv6("2001:db8::10/64", "fe80::1"),
        ):
            with self.subTest(wan=wan):
                self.assertEqual(validate_wan(wan), [])

    def test_interface_is_required(self):
        self.assert_problem(validate_wan(WanSettings("")), "WAN interface")

    def test_static_mode_needs_an_address(self):
        ipv4 = WanSettings("em0", ipv4_mode=Ipv4Mode.STATIC)
        ipv6 = WanSettings("em0", ipv6_mode=Ipv6Mode.STATIC)
        self.assert_problem(validate_wan(ipv4), "static IPv4")
        self.assert_problem(validate_wan(ipv6), "static IPv6")

    def test_gateway_must_be_reachable(self):
        ipv4 = self.static_ipv4("203.0.113.10/24", "198.51.100.1")
        ipv6 = self.static_ipv6("2001:db8::10/64", "2001:db8:1::1")
        self.assert_problem(validate_wan(ipv4), "not in the network")
        self.assert_problem(validate_wan(ipv6), "not in the network")

    def test_gateway_must_differ_from_address(self):
        wan = self.static_ipv4("203.0.113.10/24", "203.0.113.10")
        self.assert_problem(validate_wan(wan), "must be different")

    def test_reserved_addresses_are_rejected(self):
        for address in ("203.0.113.0/24", "203.0.113.255/24"):
            with self.subTest(address=address):
                wan = self.static_ipv4(address, "203.0.113.1")
                self.assert_problem(validate_wan(wan), "cannot be used")


class LanTests(ValidationTestCase):
    def test_valid_lans(self):
        for lan in (HOME, GUEST, replace(GUEST, ipv6=None, dhcp=None)):
            with self.subTest(lan=lan):
                self.assertEqual(validate_lan(lan), [])

    def test_invalid_lans(self):
        cases = {
            "at least one port": replace(HOME, ports=()),
            "joined with a bridge": replace(GUEST, bridge=None),
            "must look like bridge0": replace(GUEST, bridge="home"),
            "not a private network": replace(
                HOME, ipv4=IPv4Interface("8.8.8.1/24"), dhcp=None
            ),
            "too small": replace(
                HOME, ipv4=IPv4Interface("192.168.10.1/31"), dhcp=None
            ),
            "router's address": replace(HOME, ipv4=IPv4Interface("192.168.10.0/24")),
            "must be private": replace(HOME, ipv6=IPv6Interface("2001:db8::1/64")),
            "must be a /64": replace(HOME, ipv6=IPv6Interface("fd12:3456:789a::1/56")),
            "fd12:3456:789a:: cannot": replace(
                HOME, ipv6=IPv6Interface("fd12:3456:789a::/64")
            ),
        }
        for expected_text, lan in cases.items():
            with self.subTest(expected_text):
                self.assert_problem(validate_lan(lan), expected_text)

    def test_invalid_dhcp_ranges(self):
        cases = {
            "is not in 192.168.10.0/24": ("192.168.10.100", "192.168.20.200"),
            "cannot be given to a device": ("192.168.10.100", "192.168.10.255"),
            "start before it ends": ("192.168.10.200", "192.168.10.100"),
            "includes the router's address": ("192.168.10.1", "192.168.10.200"),
        }
        for expected_text, (first, last) in cases.items():
            with self.subTest(expected_text):
                dhcp = DhcpRange(IPv4Address(first), IPv4Address(last))
                lan = replace(HOME, dhcp=dhcp)
                self.assert_problem(validate_lan(lan), expected_text)

    def test_lease_must_be_at_least_an_hour(self):
        lan = replace(HOME, dhcp=replace(HOME.dhcp, lease_hours=0))
        self.assert_problem(validate_lan(lan), "at least 1 hour")


class DnsTests(ValidationTestCase):
    def test_providers_are_valid(self):
        for name, provider in DNS_PROVIDERS.items():
            with self.subTest(name):
                self.assertEqual(validate_dns(provider), [])

    def test_exactly_one_source_is_required(self):
        both = replace(DNS_PROVIDERS["Quad9"], use_isp=True)
        self.assert_problem(validate_dns(both), "not both")
        self.assert_problem(validate_dns(DnsSettings()), "at least one")

    def test_loopback_server_is_rejected(self):
        dns = DnsSettings(servers=(ip_address("127.0.0.1"),))
        self.assert_problem(validate_dns(dns), "cannot be used")


class RouterTests(ValidationTestCase):
    def test_example_router_is_valid(self):
        self.assertEqual(validate_settings(ROUTER), [])

    def test_at_least_one_lan_is_required(self):
        self.assert_problem(validate_settings(replace(ROUTER, lans=())), "one LAN")

    def test_port_cannot_be_used_twice(self):
        router = replace(ROUTER, wan=WanSettings("em2"))
        self.assert_problem(validate_settings(router), "em2 is used more than once")

    def test_bridge_cannot_be_used_twice(self):
        home = replace(HOME, bridge="bridge0")
        router = replace(ROUTER, lans=(home, GUEST))
        self.assert_problem(validate_settings(router), "bridge0 is used by more")

    def test_lan_names_must_be_unique(self):
        router = replace(ROUTER, lans=(HOME, replace(GUEST, name="Home")))
        self.assert_problem(validate_settings(router), "named Home")

    def test_lans_cannot_overlap(self):
        ipv4 = replace(GUEST, ipv4=IPv4Interface("192.168.10.2/16"), dhcp=None)
        ipv6 = replace(GUEST, ipv6=IPv6Interface("fd12:3456:789a::2/64"))
        for lan, expected_text in ((ipv4, "IPv4"), (ipv6, "IPv6")):
            with self.subTest(expected_text):
                router = replace(ROUTER, lans=(HOME, lan))
                self.assert_problem(validate_settings(router), expected_text)

    def test_lan_cannot_overlap_static_wan(self):
        static = StaticIpv4(
            IPv4Interface("192.168.20.50/24"), IPv4Address("192.168.20.254")
        )
        wan = WanSettings("em0", ipv4_mode=Ipv4Mode.STATIC, ipv4_static=static)
        router = replace(ROUTER, wan=wan)
        self.assert_problem(validate_settings(router), "WAN and Guest")

    def test_isp_dns_needs_an_automatic_wan(self):
        static = StaticIpv4(
            IPv4Interface("203.0.113.10/24"), IPv4Address("203.0.113.1")
        )
        wan = WanSettings(
            "em0",
            ipv4_mode=Ipv4Mode.STATIC,
            ipv6_mode=Ipv6Mode.OFF,
            ipv4_static=static,
        )
        router = replace(ROUTER, dns=DnsSettings(use_isp=True))
        self.assertEqual(validate_settings(router), [])
        self.assert_problem(
            validate_settings(replace(router, wan=wan)), "automatic WAN"
        )

    def test_dns_server_cannot_be_the_router(self):
        dns = DnsSettings(servers=(ip_address("192.168.10.1"),))
        router = replace(ROUTER, dns=dns)
        self.assert_problem(validate_settings(router), "router itself")

    def test_missing_interfaces_are_reported(self):
        available = {"em0", "em1", "em2"}
        problems = validate_interfaces_exist(ROUTER, available)
        self.assert_problem(problems, "em3 was not found")


if __name__ == "__main__":
    unittest.main()
