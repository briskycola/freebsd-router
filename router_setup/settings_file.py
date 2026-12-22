"""Save router settings to a JSON file and load them again.

The file is written by hand or by this program, so mistakes are reported with
their location instead of being ignored. A misspelled security option that was
silently skipped would be dangerous.
"""

import json
from ipaddress import (
    IPv4Address,
    IPv4Interface,
    IPv6Address,
    IPv6Interface,
    ip_address,
)
from pathlib import Path
from typing import Any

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

# Marks a value that has no default and must be in the file.
REQUIRED = object()


class SettingsFileError(Exception):
    """The settings file could not be read or understood."""


class _Section:
    """One {...} block of the file, which reports mistakes by their location."""

    def __init__(self, data: Any, location: str) -> None:
        if not isinstance(data, dict):
            raise SettingsFileError(f"{location} must be a {{...}} block.")
        self._unread = dict(data)
        self._location = location

    def read(self, key: str, expected_type: type, default: Any = REQUIRED) -> Any:
        """Return the value for a key after checking its type."""
        value = self._unread.pop(key, default)
        if value is REQUIRED:
            raise SettingsFileError(f"{self._location}: {key} is missing.")
        # Compare types exactly because Python treats True as the number 1.
        if value is not default and type(value) is not expected_type:
            raise SettingsFileError(f"{self._location}: {key} has the wrong type.")
        return value

    def read_section(self, key: str) -> "_Section":
        """Return a required block nested inside this one."""
        return _Section(self.read(key, dict), f"{self._location}, {key}")

    def read_strings(self, key: str, default: Any = REQUIRED) -> tuple[str, ...]:
        """Return a list of text values."""
        values = self.read(key, list, default)
        if not all(isinstance(value, str) for value in values):
            raise SettingsFileError(f"{self._location}: {key} must only contain text.")
        return tuple(values)

    def finish(self) -> None:
        """Reject keys that were never read, which are usually typos."""
        if self._unread:
            unknown = ", ".join(self._unread)
            raise SettingsFileError(f"{self._location}: unknown setting {unknown}.")


def load_settings(path: Path) -> RouterSettings:
    """Read router settings from a JSON file."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return settings_from_dict(data)
    except OSError as error:
        raise SettingsFileError(f"Cannot read {path}: {error.strerror}") from error
    except json.JSONDecodeError as error:
        raise SettingsFileError(f"{path} is not valid JSON: {error}") from error
    except ValueError as error:
        # The ipaddress module and the enums explain which value is wrong.
        raise SettingsFileError(f"{path}: {error}") from error


def save_settings(settings: RouterSettings, path: Path) -> None:
    """Write router settings to a JSON file."""
    text = json.dumps(settings_to_dict(settings), indent=2)
    path.write_text(text + "\n", encoding="utf-8")


def settings_from_dict(data: Any) -> RouterSettings:
    """Build the settings from the contents of a JSON file."""
    section = _Section(data, "Settings")
    settings = RouterSettings(
        hostname=section.read("hostname", str),
        wan=_read_wan(section.read_section("wan")),
        lans=tuple(
            _read_lan(_Section(lan, f"LAN {number}"))
            for number, lan in enumerate(section.read("lans", list), start=1)
        ),
        dns=_read_dns(section.read_section("dns")),
    )
    section.finish()
    return settings


def settings_to_dict(settings: RouterSettings) -> dict[str, Any]:
    """Turn the settings into plain values that JSON can store."""
    wan = settings.wan
    ipv4: dict[str, Any] = {"mode": wan.ipv4_mode.value}
    if wan.ipv4_static is not None:
        ipv4["address"] = str(wan.ipv4_static.address)
        ipv4["gateway"] = str(wan.ipv4_static.gateway)
    ipv6: dict[str, Any] = {"mode": wan.ipv6_mode.value}
    if wan.ipv6_static is not None:
        ipv6["address"] = str(wan.ipv6_static.address)
        ipv6["gateway"] = str(wan.ipv6_static.gateway)

    return {
        "hostname": settings.hostname,
        "wan": {"interface": wan.interface, "ipv4": ipv4, "ipv6": ipv6},
        "lans": [_lan_to_dict(lan) for lan in settings.lans],
        "dns": {
            "use_isp": settings.dns.use_isp,
            "servers": [str(server) for server in settings.dns.servers],
        },
    }


# Each _read function below takes the values it knows out of a section and then
# calls finish(), which reports anything that is left over.


def _read_wan(section: _Section) -> WanSettings:
    interface = section.read("interface", str)
    ipv4 = section.read_section("ipv4")
    ipv6 = section.read_section("ipv6")
    section.finish()

    ipv4_mode = Ipv4Mode(ipv4.read("mode", str))
    ipv4_static = None
    if ipv4_mode is Ipv4Mode.STATIC:
        ipv4_static = StaticIpv4(
            address=IPv4Interface(ipv4.read("address", str)),
            gateway=IPv4Address(ipv4.read("gateway", str)),
        )
    ipv4.finish()

    ipv6_mode = Ipv6Mode(ipv6.read("mode", str))
    ipv6_static = None
    if ipv6_mode is Ipv6Mode.STATIC:
        ipv6_static = StaticIpv6(
            address=IPv6Interface(ipv6.read("address", str)),
            gateway=IPv6Address(ipv6.read("gateway", str)),
        )
    ipv6.finish()

    return WanSettings(interface, ipv4_mode, ipv6_mode, ipv4_static, ipv6_static)


def _read_lan(section: _Section) -> LanSettings:
    ipv6 = section.read("ipv6", str, default=None)
    dhcp = section.read("dhcp", dict, default=None)
    lan = LanSettings(
        name=section.read("name", str),
        ports=section.read_strings("ports"),
        ipv4=IPv4Interface(section.read("ipv4", str)),
        ipv6=IPv6Interface(ipv6) if ipv6 is not None else None,
        bridge=section.read("bridge", str, default=None),
        dhcp=_read_dhcp(_Section(dhcp, "DHCP")) if dhcp is not None else None,
        allow_ssh=section.read("allow_ssh", bool, default=False),
        allow_other_lans=section.read("allow_other_lans", bool, default=False),
    )
    section.finish()
    return lan


def _read_dhcp(section: _Section) -> DhcpRange:
    dhcp = DhcpRange(
        first=IPv4Address(section.read("first", str)),
        last=IPv4Address(section.read("last", str)),
        lease_hours=section.read("lease_hours", int, default=12),
    )
    section.finish()
    return dhcp


def _read_dns(section: _Section) -> DnsSettings:
    servers = section.read_strings("servers", default=())
    dns = DnsSettings(
        use_isp=section.read("use_isp", bool, default=False),
        servers=tuple(ip_address(server) for server in servers),
    )
    section.finish()
    return dns


def _lan_to_dict(lan: LanSettings) -> dict[str, Any]:
    """Convert one LAN, leaving out the optional parts it does not use."""
    data: dict[str, Any] = {"name": lan.name, "ports": list(lan.ports)}
    if lan.bridge is not None:
        data["bridge"] = lan.bridge
    data["ipv4"] = str(lan.ipv4)
    if lan.ipv6 is not None:
        data["ipv6"] = str(lan.ipv6)
    if lan.dhcp is not None:
        data["dhcp"] = {
            "first": str(lan.dhcp.first),
            "last": str(lan.dhcp.last),
            "lease_hours": lan.dhcp.lease_hours,
        }
    data["allow_ssh"] = lan.allow_ssh
    data["allow_other_lans"] = lan.allow_other_lans
    return data
