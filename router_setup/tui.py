"""The screens that ask the user about their router.

Each screen is a method that receives the settings so far. It returns the updated
settings, or None to go back to the previous screen. Nothing here changes the
machine: the finished settings are returned to the caller.
"""

import tempfile
from collections.abc import Callable, Sequence
from dataclasses import replace
from functools import partial
from ipaddress import (
    IPv4Address,
    IPv4Interface,
    IPv6Address,
    IPv6Interface,
    ip_address,
)
from pathlib import Path
from typing import TypeVar

from router_setup.dialog import Dialog
from router_setup.dns_providers import DNS_PROVIDERS
from router_setup.plan import build_plan, format_plan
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
from router_setup.settings_file import save_settings
from router_setup.suggestions import (
    suggest_bridge,
    suggest_dhcp_range,
    suggest_ipv6,
    suggest_lan,
)
from router_setup.system import NetworkInterface
from router_setup.validation import (
    validate_dns_choice,
    validate_hostname,
    validate_interfaces_exist,
    validate_lan,
    validate_lans_together,
    validate_settings,
    validate_wan,
)

# The settings a new setup starts with.
DEFAULT_SETTINGS = RouterSettings(
    hostname="router",
    wan=WanSettings(interface=""),
    lans=(),
    dns=DNS_PROVIDERS["Quad9"],
)

T = TypeVar("T")


def run_steps(steps: Sequence[Callable[[T], T | None]], value: T) -> T | None:
    """Pass a value through every step, going one step back after a None.

    Returns None if the user goes back from the first step.
    """
    position = 0
    while position < len(steps):
        result = steps[position](value)
        if result is not None:
            value = result
            position += 1
        elif position > 0:
            position -= 1
        else:
            return None
    return value


class SetupScreens:
    """Guides the user through all settings."""

    def __init__(self, dialog: Dialog, interfaces: list[NetworkInterface]) -> None:
        self._dialog = dialog
        self._interfaces = interfaces
        # The LANs entered so far. Going back normally drops a screen's changes, but
        # nobody wants to enter a whole list of LANs twice.
        self._entered_lans: tuple[LanSettings, ...] | None = None

    def run(self, settings: RouterSettings = DEFAULT_SETTINGS) -> RouterSettings | None:
        """Return the settings to apply, or None if the user quits."""
        steps = [
            self._welcome,
            self._hostname,
            self._wan_interface,
            self._wan_ipv4,
            self._wan_ipv6,
            self._lans,
            self._dns,
            self._review,
        ]
        return run_steps(steps, settings)

    # ----- Welcome and hostname -----

    def _welcome(self, settings: RouterSettings) -> RouterSettings | None:
        choice = self._dialog.choose(
            "Welcome",
            "This program sets up FreeBSD as a router.\n\n"
            "Nothing is changed until you confirm at the end. "
            "Choose Back on any screen to return to the one before it.",
            {"Start": "Set up this router", "Quit": "Leave without changes"},
        )
        return settings if choice == "Start" else None

    def _hostname(self, settings: RouterSettings) -> RouterSettings | None:
        hostname = self._ask(
            "Hostname",
            "Choose a name for this router.",
            {"Hostname": settings.hostname},
            build=lambda values: values[0],
            check=validate_hostname,
        )
        return None if hostname is None else replace(settings, hostname=hostname)

    # ----- WAN -----

    def _wan_interface(self, settings: RouterSettings) -> RouterSettings | None:
        interface = self._dialog.choose(
            "WAN port",
            "Which port is connected to the internet, such as to your modem?",
            self._describe_ports(used=set()),
            default=settings.wan.interface,
        )
        if interface is None:
            return None
        return replace(settings, wan=replace(settings.wan, interface=interface))

    def _wan_ipv4(self, settings: RouterSettings) -> RouterSettings | None:
        wan = settings.wan
        while True:
            choice = self._dialog.choose(
                "WAN IPv4",
                "How does your ISP provide your IPv4 address?",
                {
                    Ipv4Mode.DHCP.value: "Automatic (most common)",
                    Ipv4Mode.STATIC.value: "A fixed address from your ISP",
                },
                default=wan.ipv4_mode.value,
            )
            if choice is None:
                return None
            if choice == Ipv4Mode.DHCP.value:
                new_wan = replace(wan, ipv4_mode=Ipv4Mode.DHCP, ipv4_static=None)
                return replace(settings, wan=new_wan)

            static_wan = self._ask(
                "WAN IPv4",
                "Enter the values from your ISP.\n"
                "Example: 203.0.113.10/24 with gateway 203.0.113.1",
                _static_fields(wan.ipv4_static),
                build=partial(_with_static_ipv4, wan),
                check=validate_wan,
            )
            if static_wan is not None:
                return replace(settings, wan=static_wan)

    def _wan_ipv6(self, settings: RouterSettings) -> RouterSettings | None:
        wan = settings.wan
        while True:
            choice = self._dialog.choose(
                "WAN IPv6",
                "How does your ISP provide IPv6? If you are not sure, choose slaac.",
                {
                    Ipv6Mode.SLAAC.value: "Automatic (most common)",
                    Ipv6Mode.DHCPV6.value: "Automatic, for ISPs that require DHCPv6",
                    Ipv6Mode.STATIC.value: "A fixed address from your ISP",
                    Ipv6Mode.OFF.value: "Do not use IPv6 on the internet",
                },
                default=wan.ipv6_mode.value,
            )
            if choice is None:
                return None
            if choice != Ipv6Mode.STATIC.value:
                new_wan = replace(wan, ipv6_mode=Ipv6Mode(choice), ipv6_static=None)
                return replace(settings, wan=new_wan)

            static_wan = self._ask(
                "WAN IPv6",
                "Enter the values from your ISP.\n"
                "Example: 2001:db8::10/64 with gateway 2001:db8::1",
                _static_fields(wan.ipv6_static),
                build=partial(_with_static_ipv6, wan),
                check=validate_wan,
            )
            if static_wan is not None:
                return replace(settings, wan=static_wan)

    # ----- LANs -----

    def _lans(self, settings: RouterSettings) -> RouterSettings | None:
        """Show the list of LANs until the user continues or goes back."""
        if self._entered_lans is not None:
            settings = replace(settings, lans=self._entered_lans)

        while True:
            self._entered_lans = settings.lans
            # The LANs are numbered so that a LAN's name cannot be confused with
            # the other two choices.
            items = {
                str(number): f"Change {lan.name} ({', '.join(lan.ports)}, {lan.ipv4})"
                for number, lan in enumerate(settings.lans, start=1)
            }
            items["Add"] = "Add a LAN"
            if settings.lans:
                items["Continue"] = "The LANs are complete"

            choice = self._dialog.choose(
                "LANs",
                "A LAN is a local network for your devices. You can have several, "
                "such as one for home and one for guests.",
                items,
                default="Continue",
            )
            if choice is None:
                return None
            if choice == "Continue":
                problems = validate_lans_together(settings)
                if not problems:
                    return settings
                self._show_problems(problems)
            elif choice == "Add":
                settings = self._add_lan(settings)
            else:
                settings = self._change_lan(settings, settings.lans[int(choice) - 1])

    def _add_lan(self, settings: RouterSettings) -> RouterSettings:
        if not self._describe_ports(_used_ports(settings)):
            self._dialog.message("LANs", "All network ports are already in use.")
            return settings

        lan = self._edit_lan(settings, suggest_lan(settings))
        if lan is None:
            return settings
        return replace(settings, lans=(*settings.lans, lan))

    def _change_lan(self, settings: RouterSettings, lan: LanSettings) -> RouterSettings:
        choice = self._dialog.choose(
            lan.name,
            "What do you want to do with this LAN?",
            {"Edit": "Change its settings", "Remove": "Remove this LAN"},
        )
        if choice is None:
            return settings

        # Leave this LAN out while editing, so that it does not clash with itself.
        position = settings.lans.index(lan)
        before, after = settings.lans[:position], settings.lans[position + 1 :]
        others = replace(settings, lans=before + after)
        if choice == "Remove":
            return others

        new_lan = self._edit_lan(others, lan)
        if new_lan is None:
            return settings
        return replace(settings, lans=(*before, new_lan, *after))

    def _edit_lan(self, others: RouterSettings, lan: LanSettings) -> LanSettings | None:
        """Ask for all settings of one LAN.

        The other settings are only used to avoid clashes with this LAN.
        """
        steps: list[Callable[[LanSettings], LanSettings | None]] = [
            partial(self._lan_name, others),
            partial(self._lan_ports, others),
            partial(self._lan_ipv4, others),
            partial(self._lan_ipv6, others),
            self._lan_dhcp,
            self._lan_access,
        ]
        return run_steps(steps, lan)

    def _lan_name(self, others: RouterSettings, lan: LanSettings) -> LanSettings | None:
        def check(name: str) -> list[str]:
            # The ports are asked for next, so only look at the name here.
            renamed = replace(lan, name=name, ports=("em0",), bridge=None)
            if renamed.short_name in {other.short_name for other in others.lans}:
                return [f"There is already a LAN named {name}."]
            return validate_lan(renamed)

        name = self._ask(
            "LAN name",
            "Choose a name for this LAN, such as Home or Guest.",
            {"Name": lan.name},
            build=lambda values: values[0],
            check=check,
        )
        return None if name is None else replace(lan, name=name)

    def _lan_ports(
        self, others: RouterSettings, lan: LanSettings
    ) -> LanSettings | None:
        while True:
            ports = self._dialog.choose_many(
                lan.name,
                "Which ports belong to this LAN? Select with the space bar. "
                "Several ports are joined with a bridge and work like a switch.",
                self._describe_ports(_used_ports(others)),
                selected=lan.ports,
            )
            if ports is None:
                return None
            if ports:
                break
            self._show_problems(["Select at least one port with the space bar."])

        bridge = None
        if len(ports) > 1:
            bridge = lan.bridge or suggest_bridge(others)
        return replace(lan, ports=tuple(ports), bridge=bridge)

    def _lan_ipv4(self, others: RouterSettings, lan: LanSettings) -> LanSettings | None:
        def build(values: list[str]) -> LanSettings:
            ipv4 = IPv4Interface(_require_prefix(values[0]))
            if ipv4 == lan.ipv4:
                return lan
            # The old DHCP range does not fit the new network.
            dhcp = suggest_dhcp_range(ipv4) if lan.dhcp is not None else None
            return replace(lan, ipv4=ipv4, dhcp=dhcp)

        return self._ask(
            lan.name,
            "Choose the router's IPv4 address on this LAN. The suggested one is "
            "fine for most networks.",
            {"IPv4 address": str(lan.ipv4)},
            build=build,
            check=partial(_check_lan, others),
        )

    def _lan_ipv6(self, others: RouterSettings, lan: LanSettings) -> LanSettings | None:
        def build(values: list[str]) -> LanSettings:
            return replace(lan, ipv6=IPv6Interface(_require_prefix(values[0])))

        while True:
            choice = self._dialog.choose(
                lan.name,
                "Use IPv6 on this LAN? Devices get private addresses and share the "
                "router's IPv6 address on the internet.",
                {"Yes": "Use private IPv6 addresses", "No": "Only use IPv4"},
                default="No" if lan.ipv6 is None else "Yes",
            )
            if choice is None:
                return None
            if choice == "No":
                return replace(lan, ipv6=None)

            new_lan: LanSettings | None = self._ask(
                lan.name,
                "Choose the router's IPv6 address on this LAN. The suggested one was "
                "made for you and is fine for most networks.",
                {"IPv6 address": str(lan.ipv6 or suggest_ipv6(others))},
                build=build,
                check=partial(_check_lan, others),
            )
            if new_lan is not None:
                return new_lan

    def _lan_dhcp(self, lan: LanSettings) -> LanSettings | None:
        while True:
            choice = self._dialog.choose(
                lan.name,
                "Should the router give IPv4 addresses to devices on this LAN (DHCP)?",
                {
                    "Yes": "Set up devices automatically (recommended)",
                    "No": "Every device needs a fixed address",
                },
                default="No" if lan.dhcp is None else "Yes",
            )
            if choice is None:
                return None
            if choice == "No":
                return replace(lan, dhcp=None)

            dhcp = lan.dhcp or suggest_dhcp_range(lan.ipv4)
            new_lan = self._ask(
                lan.name,
                f"Which addresses in {lan.ipv4.network} may be given to devices?",
                {
                    "First address": str(dhcp.first),
                    "Last address": str(dhcp.last),
                    "Lease in hours": str(dhcp.lease_hours),
                },
                build=lambda values: replace(lan, dhcp=_parse_dhcp_range(values)),
                check=validate_lan,
            )
            if new_lan is not None:
                return new_lan

    def _lan_access(self, lan: LanSettings) -> LanSettings | None:
        selected = []
        if lan.allow_ssh:
            selected.append("SSH")
        if lan.allow_other_lans:
            selected.append("LANs")

        choices = self._dialog.choose_many(
            lan.name,
            "Every LAN can use the internet. What else may devices on this LAN do? "
            "Select with the space bar.",
            {
                "SSH": "Log in to this router with SSH",
                "LANs": "Connect to devices on the other LANs",
            },
            selected=selected,
        )
        if choices is None:
            return None
        return replace(
            lan, allow_ssh="SSH" in choices, allow_other_lans="LANs" in choices
        )

    # ----- DNS -----

    def _dns(self, settings: RouterSettings) -> RouterSettings | None:
        items = {
            name: ", ".join(str(server) for server in provider.servers[:2])
            for name, provider in DNS_PROVIDERS.items()
        }
        items["ISP"] = "The servers of your internet provider"
        items["Custom"] = "Enter your own servers"

        while True:
            choice = self._dialog.choose(
                "DNS",
                "Which DNS servers should the router use? They turn names such as "
                "freebsd.org into addresses.",
                items,
                default=_dns_choice(settings.dns),
            )
            if choice is None:
                return None
            if choice == "Custom":
                new_settings = self._custom_dns(settings)
                if new_settings is not None:
                    return new_settings
                continue

            dns = DNS_PROVIDERS.get(choice, DnsSettings(use_isp=True))
            new_settings = replace(settings, dns=dns)
            problems = validate_dns_choice(new_settings)
            if not problems:
                return new_settings
            self._show_problems(problems)

    def _custom_dns(self, settings: RouterSettings) -> RouterSettings | None:
        servers = []
        if _dns_choice(settings.dns) == "Custom":
            servers = [str(server) for server in settings.dns.servers]
        # Always leave room to add more servers.
        servers += [""] * max(4 - len(servers), 1)
        fields = {
            f"Server {number}": server for number, server in enumerate(servers, 1)
        }

        return self._ask(
            "DNS",
            "Enter the addresses of your DNS servers. Empty fields are ignored.",
            fields,
            build=lambda values: replace(
                settings,
                dns=DnsSettings(
                    servers=tuple(ip_address(value) for value in values if value)
                ),
            ),
            check=validate_dns_choice,
        )

    # ----- Review -----

    def _review(self, settings: RouterSettings) -> RouterSettings | None:
        """Let the user look at, save or apply the finished settings."""
        # Going back can create new problems, such as a WAN port that a LAN already
        # uses, so check everything once more.
        problems = validate_settings(settings) + validate_interfaces_exist(
            settings, [interface.name for interface in self._interfaces]
        )
        if problems:
            self._show_problems(problems)
            return None

        while True:
            choice = self._dialog.choose(
                "Review",
                _summarize(settings),
                {
                    "Apply": "Set up this router now",
                    "Details": "Show every command and file",
                    "Save": "Save these settings to a file",
                },
                default="Details",
            )
            if choice is None:
                return None
            if choice == "Details":
                self._show_details(settings)
            elif choice == "Save":
                self._save(settings)
            elif self._dialog.confirm(
                "Apply",
                "This replaces the network and firewall settings of this machine. "
                "Use the console instead of SSH, because the connection may not work "
                "afterwards.\n\nA backup is made first. Continue?",
            ):
                return settings

    def _show_details(self, settings: RouterSettings) -> None:
        # bsddialog can only scroll through text that comes from a file.
        with tempfile.NamedTemporaryFile("w", encoding="utf-8") as file:
            file.write(format_plan(build_plan(settings)) + "\n")
            file.flush()
            self._dialog.view_file("Details", file.name)

    def _save(self, settings: RouterSettings) -> None:
        values = self._dialog.fill_in(
            "Save", "Where should the settings be saved?", {"File": "router.json"}
        )
        if values is None:
            return

        path = Path(values[0])
        if path.exists() and not self._dialog.confirm("Save", f"Replace {path}?"):
            return
        try:
            save_settings(settings, path)
        except OSError as error:
            self._show_problems([f"Cannot save {path}: {error.strerror}"])
        else:
            self._dialog.message("Save", f"Saved the settings in {path.absolute()}")

    # ----- Shared helpers -----

    def _ask(
        self,
        title: str,
        text: str,
        fields: dict[str, str],
        build: Callable[[list[str]], T],
        check: Callable[[T], list[str]],
    ) -> T | None:
        """Show a form until its values are valid or the user goes back.

        "build" turns the typed text into a result and "check" lists what is wrong
        with that result.
        """
        while True:
            values = self._dialog.fill_in(title, text, fields)
            if values is None:
                return None
            # Keep what the user typed, so that a mistake is easy to correct.
            fields = dict(zip(fields, values, strict=True))

            try:
                result = build(values)
                problems = check(result)
            except ValueError as error:
                problems = [str(error)]
            else:
                if not problems:
                    return result
            self._show_problems(problems)

    def _show_problems(self, problems: list[str]) -> None:
        self._dialog.message("Please check", "\n\n".join(problems))

    def _describe_ports(self, used: set[str]) -> dict[str, str]:
        """Return the unused ports with a description of each."""
        return {
            interface.name: f"{interface.mac_address}, {interface.status}"
            for interface in self._interfaces
            if interface.name not in used
        }


def _used_ports(settings: RouterSettings) -> set[str]:
    ports = {settings.wan.interface}
    for lan in settings.lans:
        ports.update(lan.ports)
    return ports


def _check_lan(others: RouterSettings, lan: LanSettings) -> list[str]:
    """Check a LAN on its own and together with the other networks."""
    together = replace(others, lans=(*others.lans, lan))
    return validate_lan(lan) + validate_lans_together(together)


def _static_fields(static: StaticIpv4 | StaticIpv6 | None) -> dict[str, str]:
    if static is None:
        return {"Address": "", "Gateway": ""}
    return {"Address": str(static.address), "Gateway": str(static.gateway)}


def _with_static_ipv4(wan: WanSettings, values: list[str]) -> WanSettings:
    address, gateway = values
    static = StaticIpv4(IPv4Interface(_require_prefix(address)), IPv4Address(gateway))
    return replace(wan, ipv4_mode=Ipv4Mode.STATIC, ipv4_static=static)


def _with_static_ipv6(wan: WanSettings, values: list[str]) -> WanSettings:
    address, gateway = values
    static = StaticIpv6(IPv6Interface(_require_prefix(address)), IPv6Address(gateway))
    return replace(wan, ipv6_mode=Ipv6Mode.STATIC, ipv6_static=static)


def _require_prefix(address: str) -> str:
    """Return the address if it says how large its network is."""
    # Python would otherwise assume a network with only one address.
    if "/" not in address:
        raise ValueError(
            f"Add the network size to {address or 'the address'}, "
            "such as /24 for IPv4 or /64 for IPv6."
        )
    return address


def _parse_dhcp_range(values: list[str]) -> DhcpRange:
    first, last, lease_hours = values
    if not lease_hours.isdecimal():
        raise ValueError("The lease must be a whole number of hours.")
    return DhcpRange(IPv4Address(first), IPv4Address(last), int(lease_hours))


def _dns_choice(dns: DnsSettings) -> str:
    """Return the menu item that matches the DNS settings."""
    if dns.use_isp:
        return "ISP"
    for name, provider in DNS_PROVIDERS.items():
        if dns == provider:
            return name
    return "Custom"


def _summarize(settings: RouterSettings) -> str:
    """Return a short overview of the settings."""
    wan = settings.wan
    lines = [
        f"Hostname: {settings.hostname}",
        f"WAN: {wan.interface}, IPv4 {wan.ipv4_mode.value}, IPv6 {wan.ipv6_mode.value}",
    ]
    for lan in settings.lans:
        lines.append(f"{lan.name}: {', '.join(lan.ports)}, {lan.ipv4}")
    lines.append(f"DNS: {_dns_choice(settings.dns)}")

    if not any(lan.allow_ssh for lan in settings.lans):
        lines += ["", "No LAN may use SSH, so this router needs a screen and keyboard."]
    return "\n".join(lines)
