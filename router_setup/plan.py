"""The complete list of changes that turn a machine into the router.

The dry run prints a plan and --apply carries it out. Both use the same plan, so
the preview always matches what really happens.
"""

import shlex
from dataclasses import dataclass

from router_setup.dhcp6c import DHCP6C_FILE, build_dhcp6c_conf
from router_setup.dnsmasq import DNSMASQ_FILE, build_dnsmasq_conf
from router_setup.firewall import build_pf_files
from router_setup.rc_conf import RESOLVCONF_FILE, SysrcSetting, build_sysrc_settings
from router_setup.settings import Ipv6Mode, RouterSettings

# sysrc changes a setting wherever it is already defined. That can be rc.conf.local
# instead of rc.conf, so both need a backup.
# Handbook: https://docs.freebsd.org/en/books/handbook/config/#configtuning-core-configuration
SYSRC_FILES = ("/etc/rc.conf", "/etc/rc.conf.local", RESOLVCONF_FILE)


@dataclass(frozen=True)
class Plan:
    """Everything that will be installed, written and set."""

    packages: tuple[str, ...]
    # The full contents of each file to write, by path.
    files: dict[str, str]
    # The sysrc settings, grouped under a title.
    sysrc_settings: dict[str, list[SysrcSetting]]
    # Files that sysrc may edit.
    sysrc_files: tuple[str, ...] = SYSRC_FILES

    @property
    def changed_files(self) -> tuple[str, ...]:
        """Every file that may change and therefore needs a backup."""
        return (*self.files, *self.sysrc_files)


def build_plan(settings: RouterSettings) -> Plan:
    """Work out every change needed for the given settings."""
    packages = ["dnsmasq"]
    files = {
        DNSMASQ_FILE: build_dnsmasq_conf(settings),
        **build_pf_files(settings),
    }
    if settings.wan.ipv6_mode is Ipv6Mode.DHCPV6:
        packages.append("dhcp6")
        files[DHCP6C_FILE] = build_dhcp6c_conf(settings.wan)

    return Plan(tuple(packages), files, build_sysrc_settings(settings))


def format_plan(plan: Plan) -> str:
    """Return the plan as text for the user to read."""
    lines = ["# Packages", shlex.join(("pkg", "install", *plan.packages))]
    for path, contents in plan.files.items():
        lines += ["", f"# ===== File: {path} =====", contents.rstrip()]

    lines += ["", "# ===== Settings ====="]
    for title, group in plan.sysrc_settings.items():
        lines += ["", f"# {title}"]
        # shlex.join adds quotes where a shell needs them, so the commands can be
        # copied and run by hand.
        lines += [shlex.join(setting.command) for setting in group]
    return "\n".join(lines)
