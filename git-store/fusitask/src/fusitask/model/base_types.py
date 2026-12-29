"""Value types from version 2 that preserve their exact Markdown spelling."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from enum import Enum
from io import StringIO
from pathlib import Path
import re

from .. import git


_DATE_SYNTAX = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
DATE_PATTERN = re.compile(_DATE_SYNTAX)
DATETIME_PATTERN = re.compile(
    rf"{_DATE_SYNTAX}T(?:(?:[01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]|23:59:60)(?:\.[0-9]+)?Z"
)
DURATION_PATTERN = re.compile(
    r"P(?=[0DTHMS]*[1-9])(?=[0-9]{1,12}D|T[0-9]{1,12}[HMS])(?:[0-9]{1,12}D)?"
    r"(?:T(?=[0-9]{1,12}[HMS])(?:[0-9]{1,12}H)?(?:[0-9]{1,12}M)?(?:[0-9]{1,12}S)?)?"
)
_PROJECT_SHORT_NAME_PATTERN = re.compile(r"[A-Z][A-Z0-9]*")


class DocumentText:
    """File text indexed by position, with one-based source line numbers."""

    path: str
    filename: str
    _lines: list[tuple[int, str]]
    changed_lines: set[int]

    def __init__(
        self, path: str, filename: str, lines: list[tuple[int, str]],
        changed_lines: set[int] = set(),
    ) -> None:
        """Keep the directory `path`, the `filename`, the numbered `lines` with their endings, and `changed_lines`."""
        self.path = path
        self.filename = filename
        self._lines = lines
        self.changed_lines = changed_lines

    @staticmethod
    def from_file(path: str | Path,
                  changed_lines: Callable[[Path], set[int] | None] = git.changed_lines) -> DocumentText:
        """Read the file at `path` with its line endings and mark the lines changed since `HEAD`.

        `changed_lines(path)` gives their numbers, or None to mark every line, as for an untracked, ignored, or newly
        added file.

        Raises:
            OSError - the file cannot be read
            GitError - git fails, including for a file outside a Git repository
        """
        file_path = Path(path)
        with file_path.open("r", encoding="utf-8", newline="") as file:
            lines = list(enumerate(file, start=1))
        document = DocumentText(str(file_path.parent), file_path.name, lines, set())

        changed = changed_lines(file_path)
        document.changed_lines = {number for number, _ in document} if changed is None else changed
        return document

    @staticmethod
    def from_text(text: str, path: str = "", filename: str = "") -> DocumentText:
        """Return `text` as a document at `path` and `filename`, every line marked changed."""
        lines = list(enumerate(StringIO(text, newline=""), start=1))
        return DocumentText(path, filename, lines, {number for number, _ in lines})

    def __iter__(self) -> Iterator[tuple[int, str]]:
        """Iterate over the line numbers and lines."""
        return iter(self._lines)

    def lines_count(self) -> int:
        """Return the number of lines."""
        return len(self._lines)

    def get_text(self, start_idx: int = 0, end_idx: int = -1) -> str:
        """Reconstruct the selected text, including its original line endings."""
        return "".join(line for _, line in self.get_lines(start_idx, end_idx))

    def get_lines(self, start_idx: int, end_idx: int) -> list[tuple[int, str]]:
        """Use zero-based indexes and an exclusive end, with -1 meaning through EOF."""
        stop = None if end_idx == -1 else end_idx
        return self._lines[start_idx:stop]

    def slice(self, start_idx: int, end_idx: int) -> DocumentText:
        """Copy the selected lines with their source line numbers."""
        lines = self.get_lines(start_idx, end_idx)
        line_numbers = {number for number, _ in lines}
        changed_lines = self.changed_lines & line_numbers
        return DocumentText(self.path, self.filename, lines, changed_lines)

    def merge(self, other: DocumentText) -> None:
        """Append another document's lines and change markers with their source numbers."""
        self._lines.extend(other._lines)
        self.changed_lines.update(other.changed_lines)

    def append(self, text:str):
        """Append `text`, trailing whitespace replaced by a newline, after the last line and marked changed."""
        start = max((number for number, _ in self._lines), default=0) + 1
        lines = list(enumerate(StringIO(text.rstrip() + "\n", newline=""), start=start))
        self._lines.extend(lines)
        self.changed_lines.update(number for number, _ in lines)


class EntityText:
    """Source text and its normalized spelling. It compares and hashes by the normalized spelling."""

    original: DocumentText
    normalized: str

    def __init__(self, original: DocumentText, normalized: str) -> None:
        """Keep the source `original` and its `normalized` spelling."""
        self.original = original
        self.normalized = normalized

    def __str__(self) -> str:
        """Return the normalized spelling."""
        return self.normalized

    def __eq__(self, other: object) -> bool:
        """Compare the normalized spelling with another `EntityText` or a string."""
        if isinstance(other, EntityText):
            return self.normalized == other.normalized
        if isinstance(other, str):
            return self.normalized == other
        return NotImplemented

    def __hash__(self) -> int:
        """Hash the normalized spelling."""
        return hash(self.normalized)

    def has_changes(self):
        """Return whether any source line changed since `HEAD`."""
        return len(self.original.changed_lines) > 0


class DateTime(EntityText):
    """A UTC date and time written with a trailing Z."""

    def __init__(self, input_str: DocumentText) -> None:
        """Parse `input_str` as a UTC date and time ending in `Z`, with optional fractional seconds.

        Raises:
            ValueError - another form
        """
        text = input_str.get_text()
        if DATETIME_PATTERN.fullmatch(text) is None:
            raise ValueError(f"Invalid datetime {text!r}. Expected UTC date and time ending in Z")
        super().__init__(input_str, text)


class Duration(EntityText):
    """A duration written in whole days, hours, minutes, and seconds."""

    def __init__(self, input_str: DocumentText) -> None:
        """Parse `input_str` as a positive duration in days, hours, minutes, and seconds, such as `P7D`, or `PT0S`.

        Raises:
            ValueError - another form
        """
        text = input_str.get_text()
        if text != "PT0S" and DURATION_PATTERN.fullmatch(text) is None:
            raise ValueError(f"Invalid duration {text!r}. Expected a duration such as P7D or PT0S")
        super().__init__(input_str, text)

    def as_seconds(self) -> int:
        """Return the duration in seconds."""
        unit_seconds = {"D": 86400, "H": 3600, "M": 60, "S": 1}
        return sum(int(count) * unit_seconds[unit] for count, unit in re.findall(r"([0-9]+)([DHMS])", self.normalized))

    @staticmethod
    def format_seconds(seconds: int) -> str:
        """Return the canonical duration for `seconds`, such as `P1DT12H`, or `PT0S` for 0."""
        if seconds == 0:
            return "PT0S"
        days, rest = divmod(seconds, 86400)
        hours, rest = divmod(rest, 3600)
        minutes, seconds = divmod(rest, 60)
        date = f"{days}D" if days else ""
        time = "".join(f"{n}{unit}" for n, unit in ((hours, "H"), (minutes, "M"), (seconds, "S")) if n)
        return "P" + date + ("T" + time if time else "")


class ProjectShortName(EntityText):
    """The short code of a project."""

    def __init__(self, input_str: DocumentText) -> None:
        """Parse `input_str` as a project code: an uppercase letter, then uppercase letters and digits.

        Raises:
            ValueError - another form
        """
        text = input_str.get_text()
        if _PROJECT_SHORT_NAME_PATTERN.fullmatch(text) is None:
            raise ValueError(f"Invalid project short name {text!r}. Expected {_PROJECT_SHORT_NAME_PATTERN.pattern}")
        super().__init__(input_str, text)


class TaskStatus(EntityText):
    """A task status, one of the workflow values."""

    def __init__(self, input_str: DocumentText, check: Callable[[str], None]) -> None:
        """Parse `input_str` as a status that `check` accepts, such as a workflow's `check_value`.

        Raises:
            ValueError - a status `check` rejects
        """
        text = input_str.get_text()
        check(text)
        super().__init__(input_str, text)


class SprintStateValue(str, Enum):
    """The sprint states: `OPEN` for backlog, `RUNNING` for active, and `CLOSED` for completed sprints."""

    OPEN = "OPEN"
    RUNNING = "RUNNING"
    CLOSED = "CLOSED"


class SprintState(EntityText):
    """A sprint state from the model's allowed values."""

    def __init__(self, input_str: DocumentText) -> None:
        """Parse `input_str` as a `SprintStateValue`.

        Raises:
            ValueError - another value
        """
        state = SprintStateValue(input_str.get_text())
        super().__init__(input_str, state.value)
