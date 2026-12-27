"""Checks that the router settings make sense before anything is changed.

Each check returns a list of problems written for the user. An empty list means
no problems were found.
"""

import re
from collections.abc import Collection
from ipaddress import (
    IPv4Address,
    IPv4Interface,
    IPv4Network,
    IPv6Address,
    IPv6Interface,
    IPv6Network,
)
from itertools import combinations

from router_setup.private_ipv6 import LAN_PREFIX_LENGTH, PRIVATE_IPV6_NETWORK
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

# LANs must use the networks that RFC 1918 reserves for private use. Any other
# address could belong to a real website, which the LAN could then never reach.
PRIVATE_IPV4_NETWORKS = (
    IPv4Network("10.0.0.0/8"),
    IPv4Network("172.16.0.0/12"),
    IPv4Network("192.168.0.0/16"),
)

# A /30 is the smallest network with room for the router and one device.
LONGEST_LAN_IPV4_PREFIX = 30

# DNS allows 253 characters in a full name and 63 in each part between the dots.
MAX_HOSTNAME_LENGTH = 253
HOSTNAME_LABEL = re.compile(r"[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?")

# These names end up in system configuration files, so characters with a special
# meaning there, such as quotes and line breaks, are not allowed.
INTERFACE_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]*")
LAN_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _-]*")

# FreeBSD creates a bridge when it sees an interface named "bridge" and a number.
# Handbook: https://docs.freebsd.org/en/books/handbook/advanced-networking/#network-bridging
BRIDGE_NAME = re.compile(r"bridge[0-9]+")


def validate_settings(settings: RouterSettings) -> list[str]:
    """Return every problem found in the settings."""
    # First check each part on its own, then check that the parts fit together.
    problems = validate_hostname(settings.hostname)
    problems += validate_wan(settings.wan)

    if not settings.lans:
        problems.append("Add at least one LAN.")
    for lan in settings.lans:
        problems += validate_lan(lan)

    problems += validate_dns_choice(settings)
    problems += validate_lans_together(settings)
    return problems


def validate_dns_choice(settings: RouterSettings) -> list[str]:
    """Check the DNS servers and that they work with the rest of the settings."""
    return (
        validate_dns(settings.dns)
        + _check_isp_dns_available(settings)
        + _check_dns_is_not_router(settings)
    )


def validate_lans_together(settings: RouterSettings) -> list[str]:
    """Check that the LANs do not clash with each other or with the WAN."""
    return _check_names_are_unique(settings) + _check_networks_do_not_overlap(settings)


def validate_interfaces_exist(
    settings: RouterSettings, available: Collection[str]
) -> list[str]:
    """Check that every chosen port is present on this machine."""
    chosen = [settings.wan.interface]
    for lan in settings.lans:
        chosen += lan.ports

    return [
        f"Interface {name} was not found on this machine."
        for name in chosen
        if name not in available
    ]


def validate_hostname(hostname: str) -> list[str]:
    """Check a hostname such as "router" or "router.home.arpa"."""
    labels = hostname.split(".")
    is_valid = len(hostname) <= MAX_HOSTNAME_LENGTH and all(
        HOSTNAME_LABEL.fullmatch(label) for label in labels
    )
    if is_valid:
        return []
    return ["The hostname may only contain letters, numbers, hyphens and dots."]


def validate_wan(wan: WanSettings) -> list[str]:
    """Check the WAN interface and any static addresses."""
    problems = []
    if not wan.interface:
        problems.append("Choose a WAN interface.")
    elif not INTERFACE_NAME.fullmatch(wan.interface):
        problems.append(f"{wan.interface!r} is not a valid interface name.")

    if wan.ipv4_mode is Ipv4Mode.STATIC:
        if wan.ipv4_static is None:
            problems.append("Enter the static IPv4 address and gateway for the WAN.")
        else:
            problems += _validate_static_address(wan.ipv4_static)

    if wan.ipv6_mode is Ipv6Mode.STATIC:
        if wan.ipv6_static is None:
            problems.append("Enter the static IPv6 address and gateway for the WAN.")
        else:
            problems += _validate_static_address(wan.ipv6_static)

    return problems


def validate_lan(lan: LanSettings) -> list[str]:
    """Check one LAN on its own, without looking at the other networks."""
    problems = _validate_lan_name(lan.name)
    problems += _validate_lan_ports(lan)
    problems += _validate_lan_ipv4(lan)
    if lan.ipv6 is not None:
        problems += _validate_lan_ipv6(lan.name, lan.ipv6)
    if lan.dhcp is not None:
        problems += _validate_dhcp_range(lan.name, lan.dhcp, lan.ipv4)
    return problems


def validate_dns(dns: DnsSettings) -> list[str]:
    """Check that exactly one source of DNS servers is chosen."""
    if dns.use_isp and dns.servers:
        return ["Choose either ISP DNS or specific DNS servers, not both."]
    if not dns.use_isp and not dns.servers:
        return ["Choose at least one DNS server."]

    return [
        f"{server} cannot be used as a DNS server."
        for server in dns.servers
        if not _is_normal_address(server)
    ]


def _validate_static_address(static: StaticIpv4 | StaticIpv6) -> list[str]:
    address = static.address
    gateway = static.gateway
    problems = []

    if not _is_usable_host(address):
        problems.append(f"{address} cannot be used as the WAN address.")
    # The gateway is the ISP's router, so it cannot be this machine.
    if gateway == address.ip:
        problems.append("The WAN address and its gateway must be different.")

    # We can only send packets straight to machines on our own network.
    # Handbook: https://docs.freebsd.org/en/books/handbook/advanced-networking/#network-routing-default
    #
    # ISPs often use a link-local (fe80::) IPv6 gateway, which is reachable
    # even though it is outside the WAN's own network.
    is_link_local_ipv6 = isinstance(gateway, IPv6Address) and gateway.is_link_local
    if not is_link_local_ipv6 and gateway not in address.network:
        problems.append(f"Gateway {gateway} is not in the network {address.network}.")

    return problems


def _validate_lan_name(name: str) -> list[str]:
    if name.lower() == "wan":
        return ["Choose another LAN name. That one is reserved for the WAN."]
    if LAN_NAME.fullmatch(name):
        return []
    return [
        f"LAN name {name!r} may only contain letters, numbers, spaces, "
        "hyphens and underscores."
    ]


def _validate_lan_ports(lan: LanSettings) -> list[str]:
    if not lan.ports:
        return [f"{lan.name}: choose at least one port."]
    for port in lan.ports:
        if not INTERFACE_NAME.fullmatch(port):
            return [f"{lan.name}: {port!r} is not a valid interface name."]
    if len(lan.ports) > 1 and lan.bridge is None:
        return [f"{lan.name}: several ports must be joined with a bridge."]
    if lan.bridge is not None and not BRIDGE_NAME.fullmatch(lan.bridge):
        return [f"{lan.name}: the bridge name must look like bridge0."]
    return []


def _validate_lan_ipv4(lan: LanSettings) -> list[str]:
    network = lan.ipv4.network
    if not any(network.subnet_of(private) for private in PRIVATE_IPV4_NETWORKS):
        return [
            f"{lan.name}: {network} is not a private network. "
            "Use one inside 10.0.0.0/8, 172.16.0.0/12 or 192.168.0.0/16."
        ]
    if network.prefixlen > LONGEST_LAN_IPV4_PREFIX:
        return [f"{lan.name}: {network} is too small for a LAN."]
    if not _is_usable_host(lan.ipv4):
        return [f"{lan.name}: {lan.ipv4.ip} cannot be used as the router's address."]
    return []


def _validate_lan_ipv6(lan_name: str, address: IPv6Interface) -> list[str]:
    if address.ip not in PRIVATE_IPV6_NETWORK:
        return [f"{lan_name}: the IPv6 address must be private (start with fd)."]
    if address.network.prefixlen != LAN_PREFIX_LENGTH:
        return [f"{lan_name}: the IPv6 network must be a /{LAN_PREFIX_LENGTH}."]
    if not _is_usable_host(address):
        return [f"{lan_name}: {address.ip} cannot be used as the router's address."]
    return []


def _validate_dhcp_range(
    lan_name: str, dhcp: DhcpRange, router: IPv4Interface
) -> list[str]:
    network = router.network
    problems = []

    # Handbook: https://docs.freebsd.org/en/books/handbook/network-servers/#network-dhcp
    for address in (dhcp.first, dhcp.last):
        if not _is_usable_host(IPv4Interface((address, network.prefixlen))):
            problems.append(f"{lan_name}: {address} cannot be given to a device.")
        elif address not in network:
            problems.append(f"{lan_name}: DHCP address {address} is not in {network}.")

    if dhcp.first > dhcp.last:
        problems.append(f"{lan_name}: the DHCP range must start before it ends.")
    # A device that was given the router's address would break the whole LAN.
    elif dhcp.first <= router.ip <= dhcp.last:
        problems.append(
            f"{lan_name}: the DHCP range includes the router's address {router.ip}."
        )

    if dhcp.lease_hours < 1:
        problems.append(f"{lan_name}: the DHCP lease must be at least 1 hour.")
    return problems


def _check_isp_dns_available(settings: RouterSettings) -> list[str]:
    """ISP DNS servers are only announced when the WAN is set up automatically."""
    # DHCPv6 is not enough, because dhcp6c does not pass DNS servers on to the rest
    # of the system by itself.
    wan = settings.wan
    is_announced = wan.ipv4_mode is Ipv4Mode.DHCP or wan.ipv6_mode is Ipv6Mode.SLAAC
    if settings.dns.use_isp and not is_announced:
        return [
            "ISP DNS needs a WAN that uses DHCP or SLAAC. "
            "Enter the ISP's servers instead."
        ]
    return []


def _check_dns_is_not_router(settings: RouterSettings) -> list[str]:
    """Forwarding DNS queries back to the router would create a loop."""
    router_addresses: set[IPv4Address | IPv6Address] = set()
    for lan in settings.lans:
        router_addresses.add(lan.ipv4.ip)
        if lan.ipv6 is not None:
            router_addresses.add(lan.ipv6.ip)

    return [
        f"DNS server {server} is the router itself."
        for server in settings.dns.servers
        if server in router_addresses
    ]


def _check_names_are_unique(settings: RouterSettings) -> list[str]:
    """A port can only belong to the WAN, one LAN or one bridge."""
    ports = [settings.wan.interface]
    for lan in settings.lans:
        ports += lan.ports
    bridges = [lan.bridge for lan in settings.lans if lan.bridge is not None]
    # Compare the short names, because each LAN's firewall rules are named after it.
    lan_names = [lan.short_name for lan in settings.lans]

    problems = [
        f"Interface {name} is used more than once." for name in _repeated(ports)
    ]
    problems += [f"{name} is used by more than one LAN." for name in _repeated(bridges)]
    problems += [
        f"The LAN name {name} is used more than once." for name in _repeated(lan_names)
    ]
    return problems


def _check_networks_do_not_overlap(settings: RouterSettings) -> list[str]:
    """The router could not tell which interface leads to an address in both."""
    ipv4_networks: list[tuple[str, IPv4Network]] = []
    ipv6_networks: list[tuple[str, IPv6Network]] = []

    # An automatic WAN address is not known until the router is running, so only a
    # static one can be compared.
    wan = settings.wan
    if wan.ipv4_mode is Ipv4Mode.STATIC and wan.ipv4_static is not None:
        ipv4_networks.append(("WAN", wan.ipv4_static.address.network))
    if wan.ipv6_mode is Ipv6Mode.STATIC and wan.ipv6_static is not None:
        ipv6_networks.append(("WAN", wan.ipv6_static.address.network))

    for lan in settings.lans:
        ipv4_networks.append((lan.name, lan.ipv4.network))
        if lan.ipv6 is not None:
            ipv6_networks.append((lan.name, lan.ipv6.network))

    problems = []
    for (name_a, ipv4_a), (name_b, ipv4_b) in combinations(ipv4_networks, 2):
        if ipv4_a.overlaps(ipv4_b):
            problems.append(f"{name_a} and {name_b} have overlapping IPv4 networks.")
    for (name_a, ipv6_a), (name_b, ipv6_b) in combinations(ipv6_networks, 2):
        if ipv6_a.overlaps(ipv6_b):
            problems.append(f"{name_a} and {name_b} have overlapping IPv6 networks.")
    return problems


def _is_normal_address(address: IPv4Address | IPv6Address) -> bool:
    """Return False for addresses that never belong to a single remote machine."""
    return not (address.is_unspecified or address.is_loopback or address.is_multicast)


def _is_usable_host(interface: IPv4Interface | IPv6Interface) -> bool:
    """Return whether a machine can use this address on its network."""
    if not _is_normal_address(interface.ip):
        return False

    network = interface.network
    # Networks with one or two addresses have no reserved addresses.
    if network.num_addresses <= 2:
        return True
    if interface.ip == network.network_address:
        return False
    # Only IPv4 reserves the last address, for broadcasts.
    return interface.version == 6 or interface.ip != network.broadcast_address


def _repeated(names: list[str]) -> list[str]:
    """Return each name that appears more than once."""
    return sorted({name for name in names if names.count(name) > 1})
