"""Entry point: python3 -m router_setup"""

import argparse
import sys
from pathlib import Path

from router_setup.dry_run import format_dry_run
from router_setup.settings_file import SettingsFileError, load_settings
from router_setup.system import (
    CommandError,
    SystemCheckError,
    check_system,
    list_network_interfaces,
)
from router_setup.validation import validate_settings


def main(arguments: list[str] | None = None) -> int:
    """Run the program and return its exit code."""
    parser = argparse.ArgumentParser(
        prog="router_setup",
        description="Set up a FreeBSD machine as a router. "
        "Without options, list this machine's network ports.",
    )
    parser.add_argument(
        "--settings", type=Path, metavar="FILE", help="JSON file with router settings"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="show what would be done without changing anything",
    )
    options = parser.parse_args(arguments)

    if options.dry_run and options.settings is None:
        parser.error("--dry-run needs --settings FILE")
    if options.settings is not None and not options.dry_run:
        parser.error("applying settings is not supported yet, so add --dry-run")

    try:
        if options.dry_run:
            return show_dry_run(options.settings)
        return show_interfaces()
    except (SettingsFileError, SystemCheckError, CommandError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


def show_dry_run(settings_path: Path) -> int:
    """Print what the settings would do, or the problems found in them."""
    settings = load_settings(settings_path)
    problems = validate_settings(settings)
    if problems:
        print("Fix these problems in the settings:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1

    print(format_dry_run(settings))
    return 0


def show_interfaces() -> int:
    """Print this machine's physical network ports."""
    check_system()
    for interface in list_network_interfaces():
        print(f"{interface.name:<10} {interface.mac_address:<18} {interface.status}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
