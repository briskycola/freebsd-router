import unittest
from ipaddress import IPv6Interface, IPv6Network

from router_setup.private_ipv6 import (
    PRIVATE_IPV6_NETWORK,
    generate_site_prefix,
    lan_address,
)


class PrivateIpv6Tests(unittest.TestCase):
    def test_site_prefix_is_a_private_48(self):
        prefix = generate_site_prefix()
        self.assertEqual(prefix.prefixlen, 48)
        self.assertTrue(prefix.subnet_of(PRIVATE_IPV6_NETWORK))

    def test_site_prefixes_are_random(self):
        self.assertNotEqual(generate_site_prefix(), generate_site_prefix())

    def test_each_lan_gets_its_own_64(self):
        prefix = IPv6Network("fd12:3456:789a::/48")
        self.assertEqual(lan_address(prefix, 0), IPv6Interface("fd12:3456:789a::1/64"))
        self.assertEqual(
            lan_address(prefix, 1), IPv6Interface("fd12:3456:789a:1::1/64")
        )

    def test_lan_number_must_fit_in_the_prefix(self):
        prefix = IPv6Network("fd12:3456:789a::/48")
        for lan_number in (-1, 65536):
            with self.subTest(lan_number=lan_number), self.assertRaises(ValueError):
                lan_address(prefix, lan_number)


if __name__ == "__main__":
    unittest.main()
