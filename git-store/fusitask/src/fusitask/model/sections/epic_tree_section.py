"""Nested epic list of a project."""

from __future__ import annotations

import re

from ..base.entities_base import EntityStore
from ..base.sections_base import Section
from ..base_types import DocumentText
from ..entity_ids import EpicId
from ..errors import ParseError
from ..links import EpicTreeLink
from ..list_items import list_items


_LINE_START = re.compile(r"[ \t]*(?:(?:[-+*]|[0-9]{1,9}[.)])[ \t]+)?")


def _shift(line: str, columns: int) -> str:
    """Return `line` indented by `columns` more, or less when negative, with the tabs before its text as spaces."""
    if not line.strip():
        return line
    start = _LINE_START.match(line)
    assert start is not None
    expanded = start[0].expandtabs(4)
    marker = expanded.lstrip(" ")
    return " " * max(0, len(expanded) - len(marker) + columns) + marker + line[start.end():]


class EpicTreeSection:
    """The `## Epics` section of a project: one list item per epic, nested under its parent, among free text."""

    section: Section
    parsed_links: list[EpicTreeLink]

    def __init__(self, section: Section, store: EntityStore) -> None:
        """Parse the list items in `section`'s own text that name an epic and register their links on `section`."""
        self.section = section
        self.store = store
        lines = section.text.get_lines(0, -1)
        if lines and not lines[-1][1].endswith(("\n", "\r")):
            # The last line of the file can lack its ending, and rows are added after it.
            lines[-1] = (lines[-1][0], lines[-1][1] + "\n")
            section.text = DocumentText(section.text.path, section.text.filename, lines, section.text.changed_lines)
        self._parse()

    def _parse(self) -> None:
        """Read the epic rows in written order, nested as Markdown renders them.

        A row's parent is the nearest enclosing item that names an epic on its first line, and its column is where
        the text of the enclosing item starts. Other items are skipped.
        """
        self.parsed_links = []
        self.section.parsed_links = self.parsed_links
        # The epic that encloses the next item and the column its text starts at, one entry per open item.
        parents: list[tuple[EpicId | None, int]] = [(None, 0)]
        for start, end, depth in list_items(self.section.text):
            del parents[depth + 1:]
            first = self.section.text.slice(start, start + 1)
            item_start = _LINE_START.match(first.get_text())
            assert item_start is not None
            text_column = len(item_start[0].expandtabs(4))
            parent, column = parents[-1]
            try:
                link = EpicTreeLink(first, self.store, parent, column, start, end)
            except ParseError:
                parents.append((parent, text_column))
                continue
            self.parsed_links.append(link)
            parents.append((link.label, text_column))

    def append(self, epic_id: EpicId) -> None:
        """Add a top-level row for `epic_id` after the section's text. `normalize()` completes it."""
        self.section.text.append(f"- {epic_id.id}")
        self._parse()

    def find(self, epic_id: EpicId | None) -> EpicTreeLink | None:
        """Return the first row of `epic_id`, or None without one."""
        return next((link for link in self.parsed_links if link.label == epic_id), None)

    def place(self, epic_id: EpicId, parent_id: EpicId | None) -> None:
        """Move the row of `epic_id`, with everything nested in it, to the end of the rows nested under `parent_id`.

        Without a parent, or with one that has no row, move it to the top level at the end of the section. Change
        nothing when the row is already nested there or the epic has no row. A parent nested in the moved row goes to
        the top level first.
        """
        row, parent = self.find(epic_id), self.find(parent_id)
        if row is None or row.parent == (parent.label if parent is not None else None):
            return
        if parent is not None and row.start < parent.start < row.end:
            self._move(parent, None)
            self.place(epic_id, parent_id)
        else:
            self._move(row, parent)

    def _move(self, row: EpicTreeLink, parent: EpicTreeLink | None) -> None:
        """Move the lines of `row` after those of `parent`, or after the section's text, and parse the text again.

        `parent` is not nested in `row`. Blank lines that end the row stay in place.
        """
        text = self.section.text
        lines = text.get_lines(0, -1)

        def content_end(end: int) -> int:
            """Return `end` moved back over the blank lines before it."""
            while not lines[end - 1][1].strip():
                end -= 1
            return end

        end = content_end(row.end)
        target = content_end(parent.end if parent is not None else len(lines))
        column = len(parent.prefix.expandtabs(4)) if parent is not None else 0
        # A numbered item cannot always start a list inside its parent, so a moved one gets a bullet.
        bullet = row.prefix.strip() if row.prefix.strip() in "-+*" else "-"
        shift = column + 2 - len(row.prefix.expandtabs(4))
        number, first = lines[row.start]
        moved = [(number, f"{' ' * column}{bullet} {first[len(row.prefix):]}"),
                 *((number, _shift(line, shift)) for number, line in lines[row.start + 1:end])]
        del lines[row.start:end]
        if target > row.start:
            target -= len(moved)
        lines[target:target] = moved
        changed = text.changed_lines | {number for number, _ in moved}
        self.section.text = DocumentText(text.path, text.filename, lines, changed)
        self._parse()

    def check(self) -> None:
        """Check that each epic has one row, indented by its column.

        Raises:
            ParseError - at the second row of an epic, or at a row indented otherwise
        """
        listed = set()
        for link in self.parsed_links:
            if link.label in listed:
                raise ParseError(link.original, f"one row for {link.label.id}, which an earlier row already lists")
            listed.add(link.label)
            prefix = link.prefix.expandtabs(4)
            if len(prefix) - len(prefix.lstrip(" ")) != link.column:
                raise ParseError(link.original, f"{link.column} spaces before the row, as Markdown nests it; indent "
                                                "the lines above it to the rows around them, or move them below the "
                                                "nested rows")

    def normalize(self) -> None:
        """Normalize each epic row in the section's text and keep the other lines as written.

        Raises:
            ParseError - an epic's card is missing
        """
        lines = [line for _, line in self.section.text]
        for link in self.parsed_links:
            link.normalize()
            lines[link.start] = f"{link.normalized}\n"
        self.section.write_text("".join(lines))
