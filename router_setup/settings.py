"""The choices a user makes about their router.

These classes only hold data. Checking that the data makes sense is the job of
validation.py, and turning it into FreeBSD configuration happens elsewhere.
"""

import re
from dataclasses import dataclass
from enum import Enum
from ipaddress import IPv4Address, IPv4Interface, IPv6Address, IPv6Interface


class Ipv4Mode(Enum):
    """How the WAN interface gets its IPv4 address."""

    # The ISP assigns the address automatically. Most home connections use this.
    DHCP = "dhcp"
    # The ISP gave the user a fixed address to type in.
    STATIC = "static"


class Ipv6Mode(Enum):
    """How the WAN interface gets its IPv6 address."""

    # The ISP does not offer IPv6, or the user does not want it.
    OFF = "off"
    # The router picks its own address in a network announced by the ISP.
    # Handbook: https://docs.freebsd.org/en/books/handbook/network/#_router_advertisement_and_host_auto_configuration
    SLAAC = "slaac"
    # The ISP assigns the address, much like DHCP does for IPv4.
    DHCPV6 = "dhcpv6"
    # The ISP gave the user a fixed address to type in.
    STATIC = "static"


@dataclass(frozen=True)
class StaticIpv4:
    """A fixed IPv4 address, such as 203.0.113.10/24, and its gateway."""

    address: IPv4Interface
    gateway: IPv4Address


@dataclass(frozen=True)
class StaticIpv6:
    """A fixed IPv6 address, such as 2001:db8::10/64, and its gateway."""

    address: IPv6Interface
    gateway: IPv6Address


@dataclass(frozen=True)
class WanSettings:
    """The interface that connects to the internet.

    The static fields are only used when the matching mode is STATIC.
    """

    interface: str
    ipv4_mode: Ipv4Mode = Ipv4Mode.DHCP
    ipv6_mode: Ipv6Mode = Ipv6Mode.SLAAC
    ipv4_static: StaticIpv4 | None = None
    ipv6_static: StaticIpv6 | None = None


@dataclass(frozen=True)
class DhcpRange:
    """The IPv4 addresses handed out to devices on a LAN."""

    first: IPv4Address
    last: IPv4Address
    lease_hours: int = 12


@dataclass(frozen=True)
class LanSettings:
    """One local network, made of a single port or several bridged ports."""

    name: str
    ports: tuple[str, ...]
    # The router's own address on this LAN, such as 192.168.10.1/24. Devices use
    # it as their gateway and DNS server.
    ipv4: IPv4Interface
    # None leaves IPv6 off for this LAN.
    ipv6: IPv6Interface | None = None
    # The name of the bridge that joins the ports, such as bridge0.
    bridge: str | None = None
    # None means devices on this LAN must set their own addresses.
    dhcp: DhcpRange | None = None
    # Both are off by default so that a LAN gets no more access than it needs.
    allow_ssh: bool = False
    allow_other_lans: bool = False

    @property
    def interface(self) -> str:
        """The interface that holds this LAN's IP addresses."""
        # Handbook: https://docs.freebsd.org/en/books/handbook/advanced-networking/#network-bridging
        return self.bridge or self.ports[0]

    @property
    def short_name(self) -> str:
        """The name for use in file names and firewall rules: LAN 1 is lan_1."""
        return re.sub(r"[^a-z0-9]+", "_", self.name.lower())


@dataclass(frozen=True)
class DnsSettings:
    """Where dnsmasq forwards DNS queries.

    Use either the servers supplied by the ISP or a list of chosen servers.
    """

    use_isp: bool = False
    servers: tuple[IPv4Address | IPv6Address, ...] = ()


@dataclass(frozen=True)
class RouterSettings:
    """Everything needed to set up the router."""

    hostname: str
    wan: WanSettings
    lans: tuple[LanSettings, ...]
    dns: DnsSettings
