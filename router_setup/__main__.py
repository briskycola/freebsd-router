"""Entry point: python3 -m router_setup"""

import sys

from router_setup.system import (
    CommandError,
    SystemCheckError,
    check_system,
    list_network_interfaces,
)


def main() -> int:
    """Check the machine and show its network ports."""
    try:
        check_system()
        interfaces = list_network_interfaces()
    except (SystemCheckError, CommandError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1

    for interface in interfaces:
        print(f"{interface.name:<10} {interface.mac_address:<18} {interface.status}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
