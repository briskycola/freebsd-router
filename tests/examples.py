"""An example router shared by the tests."""

from ipaddress import IPv4Address, IPv4Interface, IPv6Interface

from router_setup.dns_providers import DNS_PROVIDERS
from router_setup.settings import (
    DhcpRange,
    LanSettings,
    RouterSettings,
    WanSettings,
)

# One plain LAN and one bridged LAN.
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
