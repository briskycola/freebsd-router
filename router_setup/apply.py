"""Carry out a plan on this machine.

The order matters. Everything that can fail without side effects comes first, so
most problems are found before any configuration file is touched. After that, any
failure puts all the files back.

The changes only take effect after a reboot. Until then, the network and firewall
keep running with their old settings.
"""

import os
import tempfile
from pathlib import Path

from router_setup.backup import BACKUP_ROOT, create_backup, restore_backup
from router_setup.dnsmasq import DNSMASQ_FILE
from router_setup.firewall import PF_FILE
from router_setup.plan import Plan
from router_setup.system import CommandError, run_command

# The full path works even if /usr/local/sbin is missing from root's PATH.
DNSMASQ_PROGRAM = "/usr/local/sbin/dnsmasq"

# How to check a configuration file without using it. The file's path is added to
# the end. The -n in pfctl -nf means that the rules are not loaded.
# Handbook: https://docs.freebsd.org/en/books/handbook/firewalls/#firewalls-pf
CHECK_COMMANDS = {
    DNSMASQ_FILE: (DNSMASQ_PROGRAM, "--test", "-C"),
    PF_FILE: ("pfctl", "-nf"),
}


def apply_plan(plan: Plan, backup_root: Path = BACKUP_ROOT) -> Path:
    """Carry out the plan and return the folder with the backup."""
    install_packages(plan.packages)

    print("Checking the new configuration files...")
    load_firewall_module()
    check_files(plan.files)

    backup = create_backup(plan.changed_files, backup_root)
    print(f"Saved a backup in {backup}")

    try:
        print("Writing the new configuration...")
        for path, contents in plan.files.items():
            write_file(Path(path), contents)
        for group in plan.sysrc_settings.values():
            for setting in group:
                run_command(*setting.command)
    except BaseException:
        # BaseException also covers Ctrl-C. A half-configured router might not
        # start its network, so always go back to the old files.
        print("Something went wrong. Restoring the backup...")
        restore_backup(backup)
        print("All configuration files are back to how they were.")
        raise

    return backup


def install_packages(packages: tuple[str, ...]) -> None:
    """Install the packages that are missing."""
    for package in packages:
        if is_installed(package):
            continue
        print(f"Installing {package}...")
        # -y answers yes to pkg's questions.
        # Handbook: https://docs.freebsd.org/en/books/handbook/ports/#pkgng-intro
        _run_pkg("install", "-y", package)


def is_installed(package: str) -> bool:
    """Return whether a package is already installed."""
    try:
        _run_pkg("info", "-e", package)
    except CommandError:
        return False
    return True


def load_firewall_module() -> None:
    """Load PF into the kernel, which pfctl needs even to check a file."""
    # This does not turn the firewall on, so no traffic is blocked yet. The -n skips
    # loading if PF is already there.
    # Handbook: https://docs.freebsd.org/en/books/handbook/firewalls/#_enabling_pf
    run_command("kldload", "-n", "pf")


def check_files(files: dict[str, str]) -> None:
    """Raise CommandError if a program does not accept its new configuration."""
    # Check temporary copies, so a mistake never reaches the real files.
    with tempfile.TemporaryDirectory() as folder:
        for path, contents in files.items():
            # pf.conf includes the other PF files by their full path. Point these to
            # the copies too, or PF would look for files that do not exist yet.
            for other in files:
                contents = contents.replace(f'"{other}"', f'"{folder}{other}"')
            copy = Path(f"{folder}{path}")
            copy.parent.mkdir(parents=True, exist_ok=True)
            copy.write_text(contents, encoding="utf-8")

        for path, command in CHECK_COMMANDS.items():
            if path in files:
                run_command(*command, f"{folder}{path}")


def write_file(path: Path, contents: str) -> None:
    """Replace a file in one step, so that it is never half written."""
    path.parent.mkdir(parents=True, exist_ok=True)
    new_path = path.with_name(f"{path.name}.new")
    new_path.write_text(contents, encoding="utf-8")
    # Everyone may read these files, but only root may change them.
    new_path.chmod(0o644)
    os.replace(new_path, path)


def reboot() -> None:
    """Restart the machine so that the new settings take effect."""
    run_command("shutdown", "-r", "now")


def _run_pkg(*arguments: str) -> None:
    # A fresh FreeBSD only has a small helper that downloads the real pkg when it is
    # first used. ASSUME_ALWAYS_YES lets it do that without asking.
    run_command("env", "ASSUME_ALWAYS_YES=yes", "pkg", *arguments)
