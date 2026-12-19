"""Public DNS providers the user can pick from.

Each provider has two IPv4 and two IPv6 servers, so DNS keeps working if one of
them is unreachable.
"""

from ipaddress import ip_address

from router_setup.settings import DnsSettings


def _provider(*servers: str) -> DnsSettings:
    """Build DNS settings from server addresses written as text."""
    return DnsSettings(servers=tuple(ip_address(server) for server in servers))


DNS_PROVIDERS = {
    # Blocks known malicious sites.
    "Quad9": _provider("9.9.9.9", "149.112.112.112", "2620:fe::fe", "2620:fe::9"),
    "Cloudflare": _provider(
        "1.1.1.1", "1.0.0.1", "2606:4700:4700::1111", "2606:4700:4700::1001"
    ),
    "Google": _provider(
        "8.8.8.8", "8.8.4.4", "2001:4860:4860::8888", "2001:4860:4860::8844"
    ),
    # Blocks ads and trackers.
    "AdGuard": _provider(
        "94.140.14.14", "94.140.15.15", "2a10:50c0::ad1:ff", "2a10:50c0::ad2:ff"
    ),
}
