import subprocess
import unittest
from unittest.mock import patch

from router_setup.dialog import Dialog, DialogError


class DialogTests(unittest.TestCase):
    def setUp(self):
        self.run_command = self.enterContext(patch("subprocess.run"))
        self.dialog = Dialog()

    def answer(self, text="", exit_code=0):
        self.run_command.return_value = subprocess.CompletedProcess(
            [], exit_code, stderr=text
        )

    def arguments(self):
        """Return what was passed to bsddialog after its options."""
        command = self.run_command.call_args.args[0]
        return command[command.index("--") + 1 :]

    def test_choose(self):
        self.answer("b")
        choice = self.dialog.choose("Title", "Text", {"a": "First", "b": "Second"})
        self.assertEqual(choice, "b")
        self.assertEqual(
            self.arguments(), ["Text", "0", "0", "0", "a", "First", "b", "Second"]
        )

    def test_choose_many(self):
        items = {"em1": "First", "em2": "Second"}
        self.answer("em1\nem2\n")
        self.assertEqual(
            self.dialog.choose_many("Title", "Text", items, ["em2"]), ["em1", "em2"]
        )
        self.assertEqual(
            self.arguments()[4:], ["em1", "First", "off", "em2", "Second", "on"]
        )
        self.answer("")
        self.assertEqual(self.dialog.choose_many("Title", "Text", items, []), [])

    def test_empty_form_fields_are_kept(self):
        fields = {"A": "", "B": "", "C": ""}
        self.answer("\n two \n\n")
        self.assertEqual(self.dialog.fill_in("Title", "Text", fields), ["", "two", ""])

    def test_back_and_escape(self):
        for exit_code in (1, 5):
            with self.subTest(exit_code=exit_code):
                self.answer(exit_code=exit_code)
                self.assertIsNone(self.dialog.choose("Title", "Text", {"a": "A"}))
                self.assertIsNone(self.dialog.choose_many("Title", "Text", {}, []))
                self.assertIsNone(self.dialog.fill_in("Title", "Text", {"A": ""}))
                self.assertFalse(self.dialog.confirm("Title", "Text"))

    def test_failures(self):
        self.answer("no terminal", exit_code=255)
        with self.assertRaisesRegex(DialogError, "no terminal"):
            self.dialog.message("Title", "Text")
        self.run_command.side_effect = FileNotFoundError
        with self.assertRaisesRegex(DialogError, "not installed"):
            self.dialog.message("Title", "Text")


if __name__ == "__main__":
    unittest.main()
