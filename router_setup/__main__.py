"""Entry point: python3 -m router_setup"""

import argparse
import sys
from pathlib import Path

from router_setup.apply import apply_plan, reboot
from router_setup.backup import BackupError, find_latest_backup, restore_backup
from router_setup.plan import Plan, build_plan, format_plan
from router_setup.settings import RouterSettings
from router_setup.settings_file import SettingsFileError, load_settings
from router_setup.system import (
    CommandError,
    SystemCheckError,
    check_system,
    list_network_interfaces,
)
from router_setup.validation import validate_interfaces_exist, validate_settings


class SettingsError(Exception):
    """The settings contain problems that the user has to fix."""


def main(arguments: list[str] | None = None) -> int:
    """Run the program and return its exit code."""
    parser = build_parser()
    options = parser.parse_args(arguments)

    needs_settings = options.dry_run or options.apply
    if needs_settings and options.settings is None:
        parser.error("--dry-run and --apply need --settings FILE")
    if options.settings is not None and not needs_settings:
        parser.error("--settings needs --dry-run or --apply")

    try:
        if options.dry_run:
            show_dry_run(options.settings)
        elif options.apply:
            apply_settings(options.settings)
        elif options.restore:
            restore_latest_backup()
        else:
            show_interfaces()
    except KeyboardInterrupt:
        print("\nStopped.", file=sys.stderr)
        return 1
    except (
        BackupError,
        CommandError,
        OSError,
        SettingsError,
        SettingsFileError,
        SystemCheckError,
    ) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Describe the command line options."""
    parser = argparse.ArgumentParser(
        prog="router_setup",
        description="Set up a FreeBSD machine as a router. "
        "Without options, list this machine's network ports.",
    )
    parser.add_argument(
        "--settings", type=Path, metavar="FILE", help="JSON file with router settings"
    )
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument(
        "--dry-run",
        action="store_true",
        help="show what would be done without changing anything",
    )
    actions.add_argument(
        "--apply", action="store_true", help="set up this machine as the router"
    )
    actions.add_argument(
        "--restore",
        action="store_true",
        help="put back the files from before the last --apply",
    )
    return parser


def show_dry_run(settings_path: Path) -> None:
    """Print what the settings would do."""
    plan = load_plan(settings_path)
    print("Dry run: nothing will be changed.\n")
    print(format_plan(plan))


def apply_settings(settings_path: Path) -> None:
    """Set up this machine after the user confirms."""
    check_system()
    interfaces = [interface.name for interface in list_network_interfaces()]
    plan = load_plan(settings_path, interfaces)

    print(format_plan(plan))
    print(
        "\nThis replaces the network and firewall settings of this machine. Use the "
        "console\ninstead of SSH, because the connection may not work afterwards."
    )
    if not confirm("Apply these changes?"):
        print("Nothing was changed.")
        return

    apply_plan(plan)
    print("Done. To undo this, run the program with --restore.")
    offer_reboot()


def restore_latest_backup() -> None:
    """Undo the last --apply after the user confirms."""
    check_system()
    backup = find_latest_backup()
    if not confirm(f"Restore the files from {backup}?"):
        print("Nothing was changed.")
        return

    restore_backup(backup)
    print("The old files are back.")
    offer_reboot()


def show_interfaces() -> None:
    """Print this machine's physical network ports."""
    check_system()
    for interface in list_network_interfaces():
        print(f"{interface.name:<10} {interface.mac_address:<18} {interface.status}")


def load_plan(settings_path: Path, interfaces: list[str] | None = None) -> Plan:
    """Load the settings, check them and return the plan.

    A dry run may happen on another machine, so the ports are only checked when a
    list of interfaces is given.
    """
    settings: RouterSettings = load_settings(settings_path)
    problems = validate_settings(settings)
    if interfaces is not None:
        problems += validate_interfaces_exist(settings, interfaces)
    if problems:
        details = "".join(f"\n  - {problem}" for problem in problems)
        raise SettingsError(f"Fix these problems in the settings:{details}")
    return build_plan(settings)


def offer_reboot() -> None:
    """Restart the machine if the user wants to."""
    if confirm("Reboot now to use the new settings?"):
        reboot()
    else:
        print("The settings take effect after the next reboot.")


def confirm(question: str) -> bool:
    """Return whether the user typed yes."""
    try:
        return input(f"{question} Type yes to continue: ").strip().lower() == "yes"
    except EOFError:
        # There is no keyboard to answer with, such as in a script.
        return False


if __name__ == "__main__":
    sys.exit(main())
