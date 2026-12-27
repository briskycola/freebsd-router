"""Suggest sensible values, so that the user can often just press Enter."""

from ipaddress import IPv4Address, IPv4Interface, IPv6Interface, IPv6Network

from router_setup.private_ipv6 import (
    SITE_PREFIX_LENGTH,
    generate_site_prefix,
    lan_address,
)
from router_setup.settings import DhcpRange, LanSettings, RouterSettings


def suggest_lan(settings: RouterSettings) -> LanSettings:
    """Return a new LAN that does not clash with the existing ones.

    It has no ports yet, because only the user knows which cables go where.
    """
    names = {lan.name for lan in settings.lans}
    number = 1
    while f"LAN {number}" in names:
        number += 1

    ipv4 = suggest_ipv4(settings)
    return LanSettings(
        name=f"LAN {number}",
        ports=(),
        ipv4=ipv4,
        ipv6=suggest_ipv6(settings),
        dhcp=suggest_dhcp_range(ipv4),
    )


def suggest_ipv4(settings: RouterSettings) -> IPv4Interface:
    """Return an unused address such as 192.168.10.1/24."""
    used = [lan.ipv4.network for lan in settings.lans]
    if settings.wan.ipv4_static is not None:
        used.append(settings.wan.ipv4_static.address.network)

    # Many modems use 192.168.0.0/24 or 192.168.1.0/24, and that would clash with
    # the WAN. Starting at 10 avoids them.
    for third_number in range(10, 255):
        address = IPv4Interface(f"192.168.{third_number}.1/24")
        if not any(address.network.overlaps(network) for network in used):
            return address
    # Every suggestion is taken, so the user has to change this one.
    return IPv4Interface("10.0.0.1/24")


def suggest_ipv6(settings: RouterSettings) -> IPv6Interface:
    """Return an unused private address, sharing the prefix of the other LANs."""
    used = [lan.ipv6.network for lan in settings.lans if lan.ipv6 is not None]
    if not used:
        return lan_address(generate_site_prefix(), 0)

    # Shorten an existing LAN's /64 to the /48 that all LANs share.
    site_prefix: IPv6Network = used[0].supernet(new_prefix=SITE_PREFIX_LENGTH)
    number = 0
    while lan_address(site_prefix, number).network in used:
        number += 1
    return lan_address(site_prefix, number)


def suggest_dhcp_range(router: IPv4Interface) -> DhcpRange:
    """Return the half of the network that does not contain the router.

    The other half stays free for devices with a fixed address, such as printers.
    """
    network = router.network
    middle = network.network_address + network.num_addresses // 2
    if router.ip < middle:
        # The last address is reserved for broadcasts.
        return DhcpRange(IPv4Address(middle), network.broadcast_address - 1)
    # The first address is reserved for the network itself.
    return DhcpRange(network.network_address + 1, middle - 1)


def suggest_bridge(settings: RouterSettings) -> str:
    """Return an unused bridge name such as bridge0."""
    used = {lan.bridge for lan in settings.lans}
    number = 0
    while f"bridge{number}" in used:
        number += 1
    return f"bridge{number}"
