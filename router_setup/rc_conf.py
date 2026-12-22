"""Turn the router settings into sysrc commands.

sysrc safely edits FreeBSD's settings files, such as /etc/rc.conf. This module
only decides which values to set. It does not run anything.

Options that are not needed are set to "NO" or left empty instead of being
skipped, so that old values from an earlier setup do not stay active.

The comments link to the FreeBSD Handbook where it covers a setting. Settings it
does not cover are described in the rc.conf(5) and resolvconf.conf(5) manuals.
"""

from dataclasses import dataclass

from router_setup.settings import (
    DnsSettings,
    Ipv4Mode,
    Ipv6Mode,
    LanSettings,
    RouterSettings,
    WanSettings,
)

# resolvconf manages /etc/resolv.conf, the list of DNS servers this machine uses.
# Editing /etc/resolv.conf directly would not last, because resolvconf rewrites it.
RESOLVCONF_FILE = "/etc/resolvconf.conf"

# resolvconf writes the ISP's DNS servers here for dnsmasq to read. They change
# with the WAN connection, so the file belongs in /var/run with other live data.
ISP_DNS_FILE = "/var/run/dnsmasq-resolv.conf"


@dataclass(frozen=True)
class SysrcSetting:
    """One value to set with sysrc.

    The value goes in rc.conf unless another file is given. Set add_to_list to
    add the value to a list and keep what is already there.
    """

    name: str
    value: str
    file: str | None = None
    add_to_list: bool = False

    @property
    def command(self) -> tuple[str, ...]:
        """The sysrc command that applies this setting."""
        # "+=" adds to a list and does nothing if the value is already in it.
        operator = "+=" if self.add_to_list else "="
        assignment = f"{self.name}{operator}{self.value}"
        if self.file is not None:
            return ("sysrc", "-f", self.file, assignment)
        return ("sysrc", assignment)


def build_sysrc_settings(settings: RouterSettings) -> dict[str, list[SysrcSetting]]:
    """Return every sysrc setting for the router, grouped under a title."""
    groups = {
        # The name this machine calls itself.
        # Handbook: https://docs.freebsd.org/en/books/handbook/network/#hostname
        "Hostname": [SysrcSetting("hostname", settings.hostname)],
        "WAN IPv4": _wan_ipv4(settings.wan),
        "WAN IPv6": _wan_ipv6(settings.wan),
    }
    for lan in settings.lans:
        groups[f"LAN: {lan.name}"] = _lan(lan)

    groups["Routing"] = _routing(settings.lans)
    groups["Services"] = _services(settings.lans)
    groups["DNS for the router itself"] = _router_dns(settings.dns)
    return groups


def _wan_ipv4(wan: WanSettings) -> list[SysrcSetting]:
    # With DHCP, the ISP supplies the address and the gateway.
    # Handbook: https://docs.freebsd.org/en/books/handbook/network/#config-dynamic-ip-v4
    address = "DHCP"
    gateway = "NO"

    # A static address does not come with a gateway, so we must set both.
    # Handbook: https://docs.freebsd.org/en/books/handbook/network/#config-static-ip-v4
    if wan.ipv4_mode is Ipv4Mode.STATIC and wan.ipv4_static is not None:
        address = f"inet {wan.ipv4_static.address}"
        gateway = str(wan.ipv4_static.gateway)

    return [
        SysrcSetting(f"ifconfig_{wan.interface}", address),
        # The default route: where to send traffic that is not for a local
        # network. With DHCP this must be "NO", because an old static gateway
        # would conflict with the one from the ISP.
        # Handbook: https://docs.freebsd.org/en/books/handbook/advanced-networking/#network-routing-default
        SysrcSetting("defaultrouter", gateway),
    ]


def _wan_ipv6(wan: WanSettings) -> list[SysrcSetting]:
    # DHCPv6 only supplies addresses. The gateway still comes from the ISP's
    # router advertisements, so both automatic modes must accept them.
    uses_dhcpv6 = wan.ipv6_mode is Ipv6Mode.DHCPV6
    is_automatic = uses_dhcpv6 or wan.ipv6_mode is Ipv6Mode.SLAAC

    # FreeBSD keeps IPv6 disabled on an interface whose IPv6 setting is empty.
    address = ""
    gateway = "NO"
    if is_automatic:
        # accept_rtadv lets the interface configure itself from the router
        # advertisements that the ISP sends (SLAAC).
        # Handbook: https://docs.freebsd.org/en/books/handbook/network/#config-dynamic-ip-v6
        address = "inet6 accept_rtadv"
    elif wan.ipv6_mode is Ipv6Mode.STATIC and wan.ipv6_static is not None:
        # Handbook: https://docs.freebsd.org/en/books/handbook/network/#config-static-ip-v6
        address = f"inet6 {wan.ipv6_static.address}"
        gateway = str(wan.ipv6_static.gateway)
        if wan.ipv6_static.gateway.is_link_local:
            # Every interface has its own fe80:: network, so a link-local gateway
            # must say which interface it is on, such as fe80::1%em0.
            gateway = f"{gateway}%{wan.interface}"

    return [
        SysrcSetting(f"ifconfig_{wan.interface}_ipv6", address),
        # The IPv6 default route. The automatic modes learn it from the ISP's
        # router advertisements, so it is only set for a static address.
        SysrcSetting("ipv6_defaultrouter", gateway),
        # A machine that forwards IPv6 ignores router advertisements, because it
        # is a router itself. This makes an exception for the WAN interface, which
        # would otherwise never get a default route.
        SysrcSetting("ipv6_cpe_wanif", wan.interface if is_automatic else "NO"),
        # rtsold asks the ISP for a router advertisement right away instead of
        # waiting for the next scheduled one.
        # Handbook: https://docs.freebsd.org/en/books/handbook/network/#config-dynamic-ip-v6
        SysrcSetting("rtsold_enable", _yes_or_no(is_automatic)),
        # FreeBSD has no DHCPv6 client of its own. dhcp6c is from the dhcp6 package.
        SysrcSetting("dhcp6c_enable", _yes_or_no(uses_dhcpv6)),
        SysrcSetting("dhcp6c_interfaces", wan.interface if uses_dhcpv6 else ""),
    ]


def _lan(lan: LanSettings) -> list[SysrcSetting]:
    ipv4 = f"inet {lan.ipv4}"
    ipv6 = f"inet6 {lan.ipv6}" if lan.ipv6 is not None else ""
    if lan.bridge is None:
        # Devices on the LAN use the router's address as their gateway, so it is
        # always static.
        # Handbook: https://docs.freebsd.org/en/books/handbook/network/#config-static-ip-v4
        return [
            SysrcSetting(f"ifconfig_{lan.interface}", ipv4),
            SysrcSetting(f"ifconfig_{lan.interface}_ipv6", ipv6),
        ]

    # A bridge joins several ports into one network, like a switch. The bridge
    # holds the IP addresses and its ports only need to be up.
    # Handbook: https://docs.freebsd.org/en/books/handbook/advanced-networking/#network-bridging
    #
    # cloned_interfaces lists the virtual interfaces to create at boot. We add to
    # the list so that existing ones, such as a VPN, are kept.
    settings = [SysrcSetting("cloned_interfaces", lan.bridge, add_to_list=True)]
    for port in lan.ports:
        settings.append(SysrcSetting(f"ifconfig_{port}", "up"))
        # Remove any IPv6 address the port had before it joined the bridge.
        settings.append(SysrcSetting(f"ifconfig_{port}_ipv6", ""))

    # "addm" adds a member port to the bridge.
    members = " ".join(f"addm {port}" for port in lan.ports)
    settings.append(SysrcSetting(f"ifconfig_{lan.bridge}", f"{ipv4} {members} up"))
    if ipv6:
        # Router advertisements are sent from a link-local (fe80::) address.
        # Unlike physical ports, bridges do not get one unless we ask for it.
        ipv6 = f"{ipv6} auto_linklocal"
    settings.append(SysrcSetting(f"ifconfig_{lan.bridge}_ipv6", ipv6))
    return settings


def _routing(lans: tuple[LanSettings, ...]) -> list[SysrcSetting]:
    has_ipv6 = any(lan.ipv6 is not None for lan in lans)
    # FreeBSD drops packets meant for other machines unless forwarding is on.
    # These two settings are what turn the machine into a router.
    # Handbook: https://docs.freebsd.org/en/books/handbook/advanced-networking/#network-routing
    return [
        SysrcSetting("gateway_enable", "YES"),
        SysrcSetting("ipv6_gateway_enable", _yes_or_no(has_ipv6)),
    ]


def _services(lans: tuple[LanSettings, ...]) -> list[SysrcSetting]:
    services = [
        # PF is the firewall. It also does NAT, which lets every device on the LANs
        # share the WAN address.
        # Handbook: https://docs.freebsd.org/en/books/handbook/firewalls/#firewalls-pf
        SysrcSetting("pf_enable", "YES"),
        # pflog saves the packets that PF is told to log in /var/log/pflog.
        SysrcSetting("pflog_enable", "YES"),
        # dnsmasq answers DNS and DHCP requests from the LANs.
        SysrcSetting("dnsmasq_enable", "YES"),
        # Unbound is FreeBSD's built-in DNS resolver. Only one program can use the
        # DNS port, and here that is dnsmasq.
        # Handbook: https://docs.freebsd.org/en/books/handbook/network-servers/#network-dns
        SysrcSetting("local_unbound_enable", "NO"),
    ]
    # sshd is never turned off, because that could lock out an administrator. The
    # firewall decides which LANs can reach it.
    # Handbook: https://docs.freebsd.org/en/books/handbook/security/#_enabling_the_ssh_server
    if any(lan.allow_ssh for lan in lans):
        services.append(SysrcSetting("sshd_enable", "YES"))
    return services


def _router_dns(dns: DnsSettings) -> list[SysrcSetting]:
    return [
        # The router looks up names through its own dnsmasq, like the LANs do.
        SysrcSetting("name_servers", "127.0.0.1", RESOLVCONF_FILE),
        # Without this, the router could also ask the ISP's servers directly and
        # bypass the DNS servers the user chose.
        SysrcSetting("resolv_conf_local_only", "YES", RESOLVCONF_FILE),
        # For ISP DNS, save the servers announced on the WAN where dnsmasq can
        # find them. Leaving this empty turns it off.
        SysrcSetting(
            "dnsmasq_resolv", ISP_DNS_FILE if dns.use_isp else "", RESOLVCONF_FILE
        ),
    ]


def _yes_or_no(enabled: bool) -> str:
    return "YES" if enabled else "NO"
