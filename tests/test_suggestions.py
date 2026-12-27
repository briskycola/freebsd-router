import unittest
from dataclasses import replace
from ipaddress import IPv4Address, IPv4Interface, IPv6Interface

from router_setup.settings import Ipv4Mode, StaticIpv4, WanSettings
from router_setup.suggestions import (
    suggest_bridge,
    suggest_dhcp_range,
    suggest_ipv4,
    suggest_ipv6,
    suggest_lan,
)
from router_setup.validation import validate_settings
from tests.examples import HOME, ROUTER


class SuggestionTests(unittest.TestCase):
    def test_suggested_lans_are_valid_and_do_not_clash(self):
        settings = replace(ROUTER, lans=())
        for port in ("em1", "em2", "em3"):
            lan = replace(suggest_lan(settings), ports=(port,))
            settings = replace(settings, lans=(*settings.lans, lan))
        self.assertEqual(validate_settings(settings), [])
        self.assertEqual(
            [lan.name for lan in settings.lans], ["LAN 1", "LAN 2", "LAN 3"]
        )

    def test_ipv4_avoids_the_static_wan(self):
        static = StaticIpv4(
            IPv4Interface("192.168.10.50/24"), IPv4Address("192.168.10.1")
        )
        wan = WanSettings("em0", ipv4_mode=Ipv4Mode.STATIC, ipv4_static=static)
        self.assertEqual(
            suggest_ipv4(replace(ROUTER, wan=wan, lans=())),
            IPv4Interface("192.168.11.1/24"),
        )

    def test_ipv6_shares_the_prefix_of_other_lans(self):
        self.assertEqual(suggest_ipv6(ROUTER), IPv6Interface("fd12:3456:789a:2::1/64"))

    def test_dhcp_range_avoids_the_router(self):
        cases = {
            "192.168.10.1/24": ("192.168.10.128", "192.168.10.254"),
            "192.168.10.254/24": ("192.168.10.1", "192.168.10.127"),
            "10.0.0.1/30": ("10.0.0.2", "10.0.0.2"),
            "10.0.0.2/30": ("10.0.0.1", "10.0.0.1"),
        }
        for router, (first, last) in cases.items():
            with self.subTest(router=router):
                dhcp = suggest_dhcp_range(IPv4Interface(router))
                self.assertEqual((str(dhcp.first), str(dhcp.last)), (first, last))

    def test_bridge_names_are_not_reused(self):
        self.assertEqual(suggest_bridge(ROUTER), "bridge1")
        self.assertEqual(suggest_bridge(replace(ROUTER, lans=(HOME,))), "bridge0")


if __name__ == "__main__":
    unittest.main()
