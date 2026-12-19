"""Private IPv6 addresses for the LANs (RFC 4193).

A private prefix is "fd" followed by 40 random bits. The randomness makes it
very unlikely that two networks clash if they are ever joined by a VPN.
"""

import secrets
from ipaddress import IPv6Interface, IPv6Network

# RFC 4193 reserves fc00::/7 for private use, but only the fd half may be used
# for prefixes that people generate themselves.
PRIVATE_IPV6_NETWORK = IPv6Network("fd00::/8")

# The whole site shares a /48. Each LAN needs a /64, because devices use the other
# 64 bits to pick their own address (SLAAC).
# Handbook: https://docs.freebsd.org/en/books/handbook/network/#_router_advertisement_and_host_auto_configuration
SITE_PREFIX_LENGTH = 48
LAN_PREFIX_LENGTH = 64
MAX_LANS = 2 ** (LAN_PREFIX_LENGTH - SITE_PREFIX_LENGTH)


def generate_site_prefix() -> IPv6Network:
    """Return a random private /48 prefix to share between all LANs."""
    # An IPv6 address has 128 bits. Shift the random bits left so that they sit
    # directly after "fd" and everything after the /48 stays zero.
    random_bits = secrets.randbits(SITE_PREFIX_LENGTH - PRIVATE_IPV6_NETWORK.prefixlen)
    offset = random_bits << (128 - SITE_PREFIX_LENGTH)
    first_address = PRIVATE_IPV6_NETWORK.network_address + offset
    return IPv6Network((first_address, SITE_PREFIX_LENGTH))


def lan_address(site_prefix: IPv6Network, lan_number: int) -> IPv6Interface:
    """Return the router's address on a LAN, counting LANs from 0.

    For example, LAN 1 of fd12:3456:789a::/48 gets fd12:3456:789a:1::1/64.
    """
    if not 0 <= lan_number < MAX_LANS:
        raise ValueError(f"LAN number must be between 0 and {MAX_LANS - 1}")

    # The LAN number fills the 16 bits between the /48 and the /64.
    subnet_offset = lan_number << (128 - LAN_PREFIX_LENGTH)
    router_address = site_prefix.network_address + subnet_offset + 1
    return IPv6Interface((router_address, LAN_PREFIX_LENGTH))
