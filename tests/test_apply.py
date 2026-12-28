import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from router_setup import apply
from router_setup.apply import apply_plan, check_files, install_packages
from router_setup.plan import Plan
from router_setup.rc_conf import SysrcSetting
from router_setup.system import CommandError


class FakeSystem:
    """Stands in for run_command: records commands and can make one fail."""

    def __init__(self, rc_conf, installed=()):
        self.rc_conf = rc_conf
        self.installed = installed
        self.commands = []
        self.fail_on = None
        self.error = CommandError("it failed")

    def run(self, *command):
        self.commands.append(command)
        if self.fail_on is not None and self.fail_on in command:
            raise self.error
        if "info" in command and command[-1] not in self.installed:
            raise CommandError("not installed")
        if command[0] == "sysrc":
            with self.rc_conf.open("a") as file:
                file.write(command[-1] + "\n")
        return ""


class ApplyTestCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

        self.rc_conf = self.folder / "rc.conf"
        self.rc_conf.write_text("old\n")
        self.pf_conf = self.folder / "pf.conf"
        self.pf_conf.write_text("old rules\n")
        self.dnsmasq_conf = self.folder / "etc" / "dnsmasq.conf"
        self.plan = Plan(
            packages=("dnsmasq",),
            files={
                str(self.dnsmasq_conf): "new dns\n",
                str(self.pf_conf): "new rules\n",
            },
            sysrc_settings={"Test": [SysrcSetting("a", "1"), SysrcSetting("b", "2")]},
            sysrc_files=(str(self.rc_conf),),
        )

        self.system = FakeSystem(self.rc_conf)
        checks = {str(self.pf_conf): ("pfctl", "-nf")}
        for patcher in (
            patch.object(apply, "run_command", self.system.run),
            patch.object(apply, "CHECK_COMMANDS", checks),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.enterContext(patcher)

    def apply(self):
        return apply_plan(self.plan, self.folder / "backups")

    def assert_nothing_changed(self):
        self.assertEqual(self.rc_conf.read_text(), "old\n")
        self.assertEqual(self.pf_conf.read_text(), "old rules\n")
        self.assertFalse(self.dnsmasq_conf.exists())


class ApplyPlanTests(ApplyTestCase):
    def test_success(self):
        backup = self.apply()
        self.assertEqual(self.dnsmasq_conf.read_text(), "new dns\n")
        self.assertEqual(self.pf_conf.read_text(), "new rules\n")
        self.assertEqual(self.pf_conf.stat().st_mode & 0o777, 0o644)
        self.assertEqual(self.rc_conf.read_text(), "old\na=1\nb=2\n")
        self.assertTrue((backup / "manifest.json").exists())

    def test_steps_happen_in_a_safe_order(self):
        self.apply()
        known_steps = {"install", "kldload", "pfctl", "sysrc"}
        steps = [
            next(word for word in command if word in known_steps)
            for command in self.system.commands
            if "info" not in command
        ]
        self.assertEqual(steps, ["install", "kldload", "pfctl", "sysrc", "sysrc"])

    def test_early_failures_change_nothing(self):
        for step in ("install", "kldload", "pfctl"):
            with self.subTest(step):
                self.system.fail_on = step
                with self.assertRaises(CommandError):
                    self.apply()
                self.assert_nothing_changed()
                self.assertFalse((self.folder / "backups").exists())

    def test_late_failure_restores_everything(self):
        # The first sysrc command works and the second one fails.
        self.system.fail_on = "b=2"
        with self.assertRaises(CommandError):
            self.apply()
        self.assertIn(("sysrc", "a=1"), self.system.commands)
        self.assert_nothing_changed()

    def test_ctrl_c_restores_everything(self):
        self.system.fail_on = "b=2"
        self.system.error = KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            self.apply()
        self.assert_nothing_changed()


class StepTests(ApplyTestCase):
    def test_installed_packages_are_skipped(self):
        self.system.installed = ("dnsmasq",)
        install_packages(("dnsmasq", "dhcp6"))
        installs = [c[-1] for c in self.system.commands if "install" in c]
        self.assertEqual(installs, ["dhcp6"])

    def test_only_temporary_copies_are_checked(self):
        check_files(self.plan.files)
        (command,) = self.system.commands
        self.assertEqual(command[:2], ("pfctl", "-nf"))
        self.assertNotEqual(command[2], str(self.pf_conf))
        self.assertFalse(Path(command[2]).exists())

    def test_included_files_are_checked_as_copies(self):
        included = str(self.folder / "pf" / "macros.conf")
        files = {str(self.pf_conf): f'include "{included}"\n', included: "new\n"}

        def check(*command):
            # Follow the include line, like pfctl does.
            path = Path(command[-1]).read_text().split('"')[1]
            self.assertNotEqual(path, included)
            self.assertEqual(Path(path).read_text(), "new\n")

        with patch.object(apply, "run_command", check):
            check_files(files)


if __name__ == "__main__":
    unittest.main()
