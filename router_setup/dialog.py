"""Show dialog boxes in the terminal with bsddialog.

bsddialog is part of FreeBSD and also draws the screens of the FreeBSD installer.
It handles one box at a time: we start it, the user answers, and it prints the
answer. See the bsddialog(1) manual.
"""

import subprocess
from collections.abc import Collection, Mapping

BACKTITLE = "FreeBSD Router Setup"

# The exit codes that bsddialog uses to say which button was pressed.
OK = 0
CANCEL = 1
ESCAPE = 5

# A height and width of 0 let bsddialog pick a size that fits the text.
AUTO_SIZE = ("0", "0")
# A menu, list or form also has a height for its inner box.
AUTO_LIST_SIZE = (*AUTO_SIZE, "0")
FULL_SCREEN = ("-1", "-1")

# The widest text a form field accepts. This fits any IPv6 address and prefix.
FIELD_WIDTH = 45


class DialogError(Exception):
    """A dialog box could not be shown."""


class Dialog:
    """Asks the user questions.

    Every question returns None if the user wants to go back.
    """

    def message(self, title: str, text: str) -> None:
        """Show some text with an OK button."""
        self._run(title, ["--msgbox"], [text, *AUTO_SIZE])

    def view_file(self, title: str, path: str) -> None:
        """Show a text file that the user can scroll through."""
        self._run(title, ["--ok-label", "Close", "--textbox"], [path, *FULL_SCREEN])

    def confirm(self, title: str, text: str) -> bool:
        """Ask a yes-or-no question, with No selected at first."""
        answer = self._run(title, ["--default-no", "--yesno"], [text, *AUTO_SIZE])
        return answer is not None

    def choose(
        self, title: str, text: str, items: Mapping[str, str], default: str = ""
    ) -> str | None:
        """Let the user pick one item and return its name.

        The items map each name to its description.
        """
        words = [word for item in items.items() for word in item]
        options = ["--default-item", default] if default in items else []
        return self._run(title, [*options, "--menu"], [text, *AUTO_LIST_SIZE, *words])

    def choose_many(
        self, title: str, text: str, items: Mapping[str, str], selected: Collection[str]
    ) -> list[str] | None:
        """Let the user tick any number of items and return their names."""
        words = []
        for name, description in items.items():
            words += [name, description, "on" if name in selected else "off"]

        # --separate-output prints each name on its own line.
        answer = self._run(
            title,
            ["--separate-output", "--checklist"],
            [text, *AUTO_LIST_SIZE, *words],
        )
        return None if answer is None else answer.split()

    def fill_in(
        self, title: str, text: str, fields: Mapping[str, str]
    ) -> list[str] | None:
        """Let the user fill in a form and return the values in the same order.

        The fields map each label to the value it starts with.
        """
        value_column = str(max(len(label) for label in fields) + 3)
        words = []
        for row, (label, value) in enumerate(fields.items(), start=1):
            # Each field is: label, its row and column, value, its row and column,
            # the visible width and the maximum length.
            words += [label, str(row), "1", value, str(row), value_column]
            words += [str(FIELD_WIDTH), str(FIELD_WIDTH)]

        answer = self._run(
            title, ["--separate-output", "--form"], [text, *AUTO_LIST_SIZE, *words]
        )
        if answer is None:
            return None
        return [value.strip() for value in answer.split("\n")]

    def clear(self) -> None:
        """Remove the last dialog box from the screen."""
        subprocess.run(["bsddialog", "--clear-screen"], check=False)

    def _run(self, title: str, options: list[str], arguments: list[str]) -> str | None:
        """Show one dialog box and return the answer, or None for Back or Esc."""
        command = ["bsddialog", "--backtitle", BACKTITLE, "--title", title]
        if "--yesno" not in options and "--msgbox" not in options:
            command += ["--ok-label", "Next", "--cancel-label", "Back"]
        # "--" ends the options, so text that starts with a hyphen is still text.
        command += [*options, "--", *arguments]

        try:
            # The box itself is drawn on the normal output. The answer comes from
            # the error output, which is the only one we capture.
            result = subprocess.run(command, stderr=subprocess.PIPE, text=True)
        except FileNotFoundError as error:
            raise DialogError("bsddialog is not installed.") from error

        if result.returncode == OK:
            return result.stderr.removesuffix("\n")
        if result.returncode in (CANCEL, ESCAPE):
            return None
        raise DialogError(f"bsddialog failed: {result.stderr.strip()}")
