import contextlib
import io
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from router_setup import __main__ as program
from router_setup.plan import build_plan
from router_setup.settings_file import save_settings
from router_setup.system import NetworkInterface, SystemCheckError
from tests.examples import ROUTER

PORTS = ("em0", "em1", "em2", "em3")


class MainTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "router.json"
        save_settings(ROUTER, self.path)

        # Replace everything that would look at or change the real machine.
        self.check_system = self.replace("check_system")
        self.apply_plan = self.replace("apply_plan")
        self.reboot = self.replace("reboot")
        self.restore_backup = self.replace("restore_backup")
        self.replace("find_latest_backup").return_value = Path("/backup")
        self.replace("list_network_interfaces").return_value = [
            NetworkInterface(name, "00:11:22:33:44:55", "active") for name in PORTS
        ]

    def replace(self, name):
        return self.enterContext(patch.object(program, name))

    def run_main(self, *arguments, answers=()):
        """Run the program and return its exit code, output and error output."""
        output, errors = io.StringIO(), io.StringIO()
        with (
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(errors),
            patch("builtins.input", side_effect=[*answers, EOFError]),
        ):
            try:
                exit_code = program.main(list(arguments))
            except SystemExit as error:
                exit_code = error.code
        return exit_code, output.getvalue(), errors.getvalue()

    def apply(self, *answers):
        return self.run_main("--apply", "--settings", str(self.path), answers=answers)

    def test_setup_screens_are_shown_by_default(self):
        self.replace("Dialog")
        screens = self.replace("SetupScreens").return_value
        self.replace("sys").stdin.isatty.return_value = True

        screens.run.return_value = None
        _, output, _ = self.run_main()
        self.assertIn("Nothing was changed.", output)
        self.apply_plan.assert_not_called()

        screens.run.return_value = ROUTER
        self.run_main("--settings", str(self.path))
        screens.run.assert_called_with(ROUTER)
        self.apply_plan.assert_called_once_with(build_plan(ROUTER))

    def test_setup_screens_need_a_terminal(self):
        with patch("sys.stdin", io.StringIO()):
            exit_code, _, errors = self.run_main()
        self.assertEqual(exit_code, 1)
        self.assertIn("need a terminal", errors)

    def test_setup_screens_need_two_ports(self):
        self.replace("sys").stdin.isatty.return_value = True
        self.replace("SetupScreens")
        del program.list_network_interfaces.return_value[1:]
        self.assertEqual(self.run_main()[0], 1)
        program.SetupScreens.assert_not_called()

    def test_ports_are_listed(self):
        exit_code, output, _ = self.run_main("--list-ports")
        self.assertEqual(exit_code, 0)
        self.assertIn("em0        00:11:22:33:44:55  active\n", output)

    def test_dry_run_only_prints(self):
        with patch("subprocess.run") as run:
            exit_code, output, _ = self.run_main(
                "--dry-run", "--settings", str(self.path)
            )
        run.assert_not_called()
        self.apply_plan.assert_not_called()
        self.assertEqual(exit_code, 0)
        self.assertIn("nothing will be changed", output)
        self.assertIn("/etc/pf.conf", output)

    def test_problems_are_reported(self):
        save_settings(replace(ROUTER, lans=()), self.path)
        for action in ("--dry-run", "--apply"):
            with self.subTest(action):
                exit_code, _, errors = self.run_main(
                    action, "--settings", str(self.path), answers=["yes"]
                )
                self.assertEqual(exit_code, 1)
                self.assertIn("Add at least one LAN.", errors)
        self.apply_plan.assert_not_called()

    def test_apply_needs_a_yes(self):
        for answers in ([], [""], ["y"], ["no"]):
            with self.subTest(answers=answers):
                exit_code, output, _ = self.apply(*answers)
                self.assertEqual(exit_code, 0)
                self.assertIn("Nothing was changed.", output)
        self.apply_plan.assert_not_called()

    def test_apply_and_reboot_are_confirmed_separately(self):
        self.apply("yes")
        self.apply_plan.assert_called_once()
        self.reboot.assert_not_called()

        self.apply("yes", "yes")
        self.reboot.assert_called_once()

    def test_apply_checks_the_machine_first(self):
        self.check_system.side_effect = SystemCheckError("Run this program as root.")
        exit_code, _, errors = self.apply("yes")
        self.assertEqual(exit_code, 1)
        self.assertIn("as root", errors)
        self.apply_plan.assert_not_called()

    def test_apply_needs_the_chosen_ports(self):
        program.list_network_interfaces.return_value.pop()
        exit_code, _, errors = self.apply("yes")
        self.assertEqual(exit_code, 1)
        self.assertIn("em3 was not found", errors)
        self.apply_plan.assert_not_called()

    def test_failed_apply_does_not_reboot(self):
        self.apply_plan.side_effect = OSError("disk full")
        exit_code, _, errors = self.apply("yes", "yes")
        self.assertEqual(exit_code, 1)
        self.assertIn("disk full", errors)
        self.reboot.assert_not_called()

    def test_restore_needs_a_yes(self):
        self.run_main("--restore")
        self.restore_backup.assert_not_called()
        self.run_main("--restore", answers=["yes"])
        self.restore_backup.assert_called_once_with(Path("/backup"))

    def test_wrong_option_combinations(self):
        for arguments in (
            ["--dry-run"],
            ["--apply"],
            ["--restore", "--settings", "router.json"],
            ["--dry-run", "--apply", "--settings", "router.json"],
        ):
            with self.subTest(arguments=arguments):
                exit_code, _, _ = self.run_main(*arguments)
                self.assertEqual(exit_code, 2)


if __name__ == "__main__":
    unittest.main()
