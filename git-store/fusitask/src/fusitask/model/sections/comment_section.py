"""Comment records in the Comments section of a task or epic."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import re
from uuid import UUID, uuid4

from ..._utc import split_utc_timestamp
from ..base_types import DateTime, DocumentText
from ..entity_ids import AccountId
from ..errors import ParseError
from ..headings import heading_lines
from ..base.sections_base import Section


_PREFIX = "COMMENT-"
# The heading text of a draft record, which `fill_drafts` completes.
_DRAFT = "COMMENT"
# A Markdown comment line that cards carry above their records, for contributors to copy as a draft heading.
COMMENT_TEMPLATE = "<!-- ### COMMENT -->"
_RECORD_LEVEL = 3
# The account ID, with its underscores shown as spaces, and the creation time.
_AUTHOR_LINE = re.compile(r"_\*\*([^*\s](?:[^*]*[^*\s])?)\*\* / (\S+)_")


def _author_line(author: str, created_at: str) -> str:
    """Return the line of a comment that shows its `author`, with underscores as spaces, and `created_at`."""
    return f"_**{author.replace('_', ' ')}** / {created_at}_"


@dataclass(frozen=True)
class Comment:
    """One comment record: its ID, heading line, author, creation time, and body text."""

    comment_id: str
    heading: DocumentText
    author: AccountId
    created_at: DateTime
    body: DocumentText


def _comment_id(heading: DocumentText, level: int, name: str) -> str:
    """Return `name`, the heading text of a comment record at `level`.

    Raises:
        ParseError - not a level-3 `COMMENT-<UUID>` heading
    """
    value = name.removeprefix(_PREFIX)
    try:
        valid = level == _RECORD_LEVEL and name.startswith(_PREFIX) and str(UUID(value)) == value.lower()
    except ValueError:
        valid = False
    if not valid:
        raise ParseError(heading, f"{'#' * _RECORD_LEVEL} {_PREFIX}<UUID>")
    return name


def _read_comment(record: DocumentText, comment_id: str) -> Comment:
    """Read the comment `record`: the author line between blank lines, then the body.

    Raises:
        ParseError - no author line, text right below it, or an invalid creation time
    """
    lines = record.get_lines(0, -1)
    start = next((index for index in range(1, len(lines)) if lines[index][1].strip()), len(lines) - 1)
    match = _AUTHOR_LINE.fullmatch(lines[start][1].strip())
    if match is None or start + 1 < len(lines) and lines[start + 1][1].strip():
        raise ParseError(record.slice(0, start + 2), f"{_author_line('<author>', '<YYYY-MM-DDTHH:MM:SSZ>')} "
                                                     "on its own line below the heading, then a blank line")
    number = lines[start][0]
    author, created_at = (DocumentText(record.path, record.filename, [(number, value)], record.changed_lines & {number})
                          for value in (match[1].replace(" ", "_"), match[2]))
    try:
        # DateTime checks only the form, not the calendar.
        split_utc_timestamp(DateTime(created_at).normalized)
        return Comment(comment_id, record.slice(0, 1), AccountId(author), DateTime(created_at),
                       record.slice(start + 1, len(lines)))
    except ValueError as error:
        raise ParseError(record.slice(start, start + 1), str(error)) from error


class CommentSection:
    """The `## Comments` section of a task or epic: records under level-3 headings, oldest first.

    Each record's text stays as written. A draft record has the heading `### COMMENT`, and its text after the heading
    is the body. The COMMENT_TEMPLATE line can precede the records.
    """

    section: Section
    parsed_comments: list[Comment]
    drafts: list[DocumentText]

    def __init__(self, section: Section) -> None:
        """Parse the comment records and drafts in `section`'s own text.

        Raises:
            ParseError - text before the first record, a bad heading or author line, or a repeated comment ID
        """
        self.section = section
        self._parse()

    def _parse(self) -> None:
        """Read the records of `section.text` into `parsed_comments` and the heading of each draft into `drafts`.

        Ignore blank lines and COMMENT_TEMPLATE lines before the first record. Without drafts, rewrite records out of
        order oldest first by creation time, keeping the written order of equal times, with one blank line between
        records and none after the last. Moved lines keep their source line numbers.

        Raises:
            ParseError - other text before the first record, a bad heading or author line, or a repeated comment ID
        """
        text = self.section.text
        # Each record starts at a level-three heading. Deeper headings belong to a comment body.
        records = [(index, match) for index, match in heading_lines(text) if len(match[1]) <= _RECORD_LEVEL]
        first = records[0][0] if records else text.lines_count()
        if any(line.strip() not in ("", COMMENT_TEMPLATE) for _, line in text.get_lines(0, first)):
            raise ParseError(text.slice(0, first), f"a {'#' * _RECORD_LEVEL} {_PREFIX}<UUID> heading before comment content")

        self.parsed_comments = []
        self.drafts = []
        records_lines: list[list[tuple[int, str]]] = []
        ends = [index for index, _ in records[1:]] + [text.lines_count()]
        for (start, match), end in zip(records, ends):
            heading = text.slice(start, start + 1)
            name = (match[2] or "").strip()
            if len(match[1]) == _RECORD_LEVEL and name == _DRAFT:
                self.drafts.append(heading)
                continue
            comment_id = _comment_id(heading, len(match[1]), name)
            # The ID is a canonical UUID apart from case.
            if any(comment.comment_id.lower() == comment_id.lower() for comment in self.parsed_comments):
                raise ParseError(heading, "a comment ID not already used in this card")
            self.parsed_comments.append(_read_comment(text.slice(start, end), comment_id))
            lines = text.get_lines(start, end)
            # The trailing blank lines separate records, so a moved record leaves them behind.
            while not lines[-1][1].strip():
                lines.pop()
            number, line = lines[-1]
            lines[-1] = (number, line.rstrip("\r\n") + "\n")
            records_lines.append(lines)

        # A draft has no creation time until `fill_drafts`, which parses the section again.
        keys = [split_utc_timestamp(comment.created_at.normalized) for comment in self.parsed_comments]
        if self.drafts or keys == sorted(keys):
            return
        order = sorted(range(len(keys)), key=keys.__getitem__)
        ordered = text.get_lines(0, first)
        for index in order:
            if index != order[0]:
                ordered.append((ordered[-1][0], "\n"))
            ordered += records_lines[index]
        self._replace_lines(ordered)

    def _replace_lines(self, lines: list[tuple[int, str]]) -> None:
        """Replace the section's own text with the numbered `lines`, marked as changed, and parse it again.

        Raises:
            ParseError - `_parse()` rejects the lines
        """
        text = self.section.text
        self.section.text = DocumentText(text.path, text.filename, lines, {number for number, _ in lines})
        self._parse()

    def fill_drafts(self, author: str | None, created_at: datetime) -> None:
        """Complete each draft, then parse the section again.

        A draft gets a `COMMENT-<uuid4>` heading, then between blank lines the author line with `author` and
        the UTC instant `created_at` to the second. These lines take the draft heading's source line number, and
        the other lines keep theirs.

        Raises:
            ParseError - `author` is None, at the first draft heading, or a completed record does not parse
        """
        if author is None:
            raise ParseError(self.drafts[0], instruction="Set fusitask.account to your account ID to fill this draft: "
                                                         "git config fusitask.account <ID>")
        author_line = _author_line(author, f"{created_at:%Y-%m-%dT%H:%M:%SZ}")
        draft_lines = {draft.get_lines(0, 1)[0][0] for draft in self.drafts}
        lines: list[tuple[int, str]] = []
        for number, line in self.section.text:
            if number in draft_lines:
                heading = f"{'#' * _RECORD_LEVEL} {_PREFIX}{uuid4()}\n"
                lines += [(number, added) for added in (heading, "\n", f"{author_line}\n", "\n")]
            else:
                lines.append((number, line))
        self._replace_lines(lines)

    def renew_ids(self, ids: set[str]) -> None:
        """Give each record whose ID is in `ids` a new `COMMENT-<uuid4>` heading, then parse the section again.

        Every line keeps its source line number.

        Raises:
            ParseError - the section no longer parses
        """
        headings = {comment.heading.get_lines(0, 1)[0] for comment in self.parsed_comments if comment.comment_id in ids}
        heading = f"{'#' * _RECORD_LEVEL} {_PREFIX}"
        self._replace_lines([(number, f"{heading}{uuid4()}\n" if (number, line) in headings else line)
                             for number, line in self.section.text])
