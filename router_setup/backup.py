"""Back up configuration files and put them back.

Each backup is a folder named after the date and time. It holds a copy of every
file and a manifest, which lists the files and says which ones did not exist yet.
"""

import json
import shutil
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

# FreeBSD keeps its own backups of system files in /var/backups too.
BACKUP_ROOT = Path("/var/backups/router_setup")

MANIFEST_NAME = "manifest.json"


class BackupError(Exception):
    """A backup could not be found or used."""


def create_backup(paths: Iterable[str], backup_root: Path = BACKUP_ROOT) -> Path:
    """Copy the files into a new backup folder and return that folder."""
    # Settings files can contain passwords, so only root (mode 700) may look inside.
    backup_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder = backup_root / datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    folder.mkdir(mode=0o700)

    manifest: dict[str, str | None] = {}
    for number, path in enumerate(paths):
        if Path(path).exists():
            # The number keeps files with the same name apart.
            copy_name = f"{number}-{Path(path).name}"
            # copy2 also keeps the permissions and the modification time.
            shutil.copy2(path, folder / copy_name)
            manifest[path] = copy_name
        else:
            manifest[path] = None

    # The manifest is written last, so a folder that has one is always complete.
    manifest_text = json.dumps(manifest, indent=2) + "\n"
    (folder / MANIFEST_NAME).write_text(manifest_text, encoding="utf-8")
    return folder


def restore_backup(folder: Path) -> None:
    """Put every file back the way it was when the backup was made."""
    for path, copy_name in _read_manifest(folder).items():
        if copy_name is not None:
            shutil.copy2(folder / copy_name, path)
        else:
            # The file did not exist before, so remove the one we created.
            Path(path).unlink(missing_ok=True)


def find_latest_backup(backup_root: Path = BACKUP_ROOT) -> Path:
    """Return the newest complete backup."""
    # The folder names start with the year, so sorting them also sorts by time.
    folders = sorted(path.parent for path in backup_root.glob(f"*/{MANIFEST_NAME}"))
    if not folders:
        raise BackupError(f"There are no backups in {backup_root}.")
    return folders[-1]


def _read_manifest(folder: Path) -> dict[str, str | None]:
    try:
        text = (folder / MANIFEST_NAME).read_text(encoding="utf-8")
        manifest: dict[str, str | None] = json.loads(text)
    except (OSError, ValueError) as error:
        raise BackupError(f"{folder} is not a complete backup.") from error

    # Check every copy first, so that a damaged backup does not restore only half
    # of the files.
    for copy_name in manifest.values():
        if copy_name is not None and not (folder / copy_name).is_file():
            raise BackupError(f"{folder} is missing {copy_name}.")
    return manifest
