import contextlib
import io
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from router_setup.__main__ import main
from router_setup.settings_file import save_settings
from tests.examples import ROUTER


class MainTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "router.json"

    def run_main(self, *arguments):
        """Run the program and return its exit code, output and error output."""
        output, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            try:
                exit_code = main(list(arguments))
            except SystemExit as error:
                exit_code = error.code
        return exit_code, output.getvalue(), errors.getvalue()

    def test_dry_run_prints_commands_without_running_any(self):
        save_settings(ROUTER, self.path)
        with patch("subprocess.run") as run:
            exit_code, output, _ = self.run_main(
                "--dry-run", "--settings", str(self.path)
            )
        run.assert_not_called()
        self.assertEqual(exit_code, 0)
        self.assertIn("# LAN: Guest\nsysrc cloned_interfaces+=bridge0\n", output)
        self.assertIn("sysrc 'ifconfig_em1=inet 192.168.10.1/24'\n", output)
        self.assertIn("/usr/local/etc/dnsmasq.conf", output)
        self.assertIn("interface=em1\n", output)
        self.assertIn("/etc/pf.conf", output)
        self.assertIn("block all\n", output)

    def test_dry_run_reports_problems(self):
        save_settings(replace(ROUTER, lans=()), self.path)
        exit_code, output, errors = self.run_main(
            "--dry-run", "--settings", str(self.path)
        )
        self.assertEqual(exit_code, 1)
        self.assertEqual(output, "")
        self.assertIn("Add at least one LAN.", errors)

    def test_options_must_be_used_together(self):
        for arguments in (["--dry-run"], ["--settings", "router.json"]):
            with self.subTest(arguments=arguments):
                exit_code, _, _ = self.run_main(*arguments)
                self.assertEqual(exit_code, 2)


if __name__ == "__main__":
    unittest.main()
