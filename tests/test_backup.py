import json
import tempfile
import unittest
from pathlib import Path

from router_setup.backup import (
    BackupError,
    create_backup,
    find_latest_backup,
    restore_backup,
)


class BackupTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.backup_root = self.folder / "backups"

        self.existing = self.folder / "rc.conf"
        self.existing.write_text("old")
        self.existing.chmod(0o640)
        self.missing = self.folder / "pf.conf"

    def create_backup(self):
        return create_backup([str(self.existing), str(self.missing)], self.backup_root)

    def test_restore_undoes_all_changes(self):
        backup = self.create_backup()
        self.existing.write_text("new")
        self.existing.chmod(0o644)
        self.missing.write_text("new")

        restore_backup(backup)
        self.assertEqual(self.existing.read_text(), "old")
        self.assertEqual(self.existing.stat().st_mode & 0o777, 0o640)
        self.assertFalse(self.missing.exists())

    def test_files_with_the_same_name_are_kept_apart(self):
        other = self.folder / "other" / "rc.conf"
        other.parent.mkdir()
        other.write_text("other")
        backup = create_backup([str(self.existing), str(other)], self.backup_root)
        self.existing.write_text("new")
        other.write_text("new")

        restore_backup(backup)
        self.assertEqual(self.existing.read_text(), "old")
        self.assertEqual(other.read_text(), "other")

    def test_backup_is_private(self):
        self.assertEqual(self.create_backup().stat().st_mode & 0o777, 0o700)

    def test_latest_complete_backup_is_found(self):
        for name in ("2025-12-31_23-59-59", "2026-01-01_00-00-00"):
            (self.backup_root / name).mkdir(parents=True)
            (self.backup_root / name / "manifest.json").write_text("{}")
        # A newer backup without a manifest was interrupted.
        (self.backup_root / "2026-02-01_00-00-00").mkdir()
        self.assertEqual(
            find_latest_backup(self.backup_root).name, "2026-01-01_00-00-00"
        )

    def test_no_backups(self):
        with self.assertRaisesRegex(BackupError, "no backups"):
            find_latest_backup(self.backup_root)

    def test_damaged_backup_changes_nothing(self):
        backup = self.create_backup()
        manifest = json.loads((backup / "manifest.json").read_text())
        (backup / manifest[str(self.existing)]).unlink()
        self.existing.write_text("new")
        self.missing.write_text("new")

        with self.assertRaisesRegex(BackupError, "is missing"):
            restore_backup(backup)
        self.assertEqual(self.existing.read_text(), "new")
        self.assertEqual(self.missing.read_text(), "new")


if __name__ == "__main__":
    unittest.main()
