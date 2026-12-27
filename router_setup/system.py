"""Run system commands and find out about the machine we are running on."""

import os
import platform
import re
import subprocess
from dataclasses import dataclass

# The oldest FreeBSD release this program supports. Older releases no longer get
# security updates, which a router needs.
MINIMUM_FREEBSD_VERSION = 14


class SystemCheckError(Exception):
    """This machine cannot be set up as a router."""


class CommandError(Exception):
    """A system command could not be run or reported a failure."""


@dataclass(frozen=True)
class NetworkInterface:
    """A physical network port."""

    name: str
    mac_address: str
    status: str

    @property
    def is_connected(self) -> bool:
        """Whether a cable is plugged in and the link is up."""
        # Handbook: https://docs.freebsd.org/en/books/handbook/network/#config-identify-network-adapter
        return self.status == "active"


def run_command(*command: str) -> str:
    """Run a command and return what it printed."""
    # The command is a list of words and never goes through a shell, so special
    # characters in the user's settings cannot run other commands.
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=True,
            # The user cannot see questions from the command, so never wait for an
            # answer to one.
            stdin=subprocess.DEVNULL,
        )
    except FileNotFoundError as error:
        raise CommandError(f"Command not found: {command[0]}") from error
    except subprocess.CalledProcessError as error:
        details = error.stderr.strip() or f"exit code {error.returncode}"
        raise CommandError(f"{' '.join(command)} failed: {details}") from error
    return result.stdout


def check_system() -> None:
    """Raise SystemCheckError unless this is root on a supported FreeBSD."""
    if platform.system() != "FreeBSD":
        raise SystemCheckError("This program only runs on FreeBSD.")

    # A release looks like "14.3-RELEASE-p2".
    major_version = int(platform.release().split(".")[0])
    if major_version < MINIMUM_FREEBSD_VERSION:
        raise SystemCheckError(
            f"FreeBSD {MINIMUM_FREEBSD_VERSION} or newer is required."
        )

    # Only root (user ID 0) may change system settings.
    if os.geteuid() != 0:
        raise SystemCheckError("Run this program as root.")


def list_network_interfaces() -> list[NetworkInterface]:
    """Return the machine's physical network ports."""
    # "-l ether" lists only the names of Ethernet interfaces.
    names = run_command("ifconfig", "-l", "ether").split()
    # "-C" lists the types of virtual interface FreeBSD can create, called cloners.
    # Filtering by them works for any network card, without a list of drivers.
    cloners = run_command("ifconfig", "-C").split()

    return [
        parse_interface(name, run_command("ifconfig", name))
        for name in names
        if not is_virtual(name, cloners)
    ]


def is_virtual(name: str, cloners: list[str]) -> bool:
    """Return whether an interface such as bridge0 was created by a cloner."""
    return any(re.match(rf"{re.escape(cloner)}\d", name) for cloner in cloners)


def parse_interface(name: str, ifconfig_output: str) -> NetworkInterface:
    """Read the MAC address and link status from ifconfig's output."""
    return NetworkInterface(
        name=name,
        mac_address=_find_field("ether", ifconfig_output),
        status=_find_field("status:", ifconfig_output),
    )


def _find_field(label: str, ifconfig_output: str) -> str:
    """Return the text after a label, or "unknown" if the label is missing."""
    for line in ifconfig_output.splitlines():
        line = line.strip()
        if line.startswith(f"{label} "):
            return line.removeprefix(label).strip()
    return "unknown"
