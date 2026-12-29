"""Rows of a project's nested epic list."""

from __future__ import annotations

import re

from ..base.entities_base import EntityStore
from ..base_types import DocumentText
from ..entity_ids import EpicId
from ..errors import ParseError
from .epic_link import EpicLink


_ITEM_PREFIX = re.compile(r"[ \t]*(?:[-+*]|[0-9]{1,9}[.)])[ \t]+")


class EpicTreeLink(EpicLink):
    """A list item in a project's `## Epics`: an epic with its title, the epic it is nested under, and its lines.

    `prefix` is the row's indentation and bullet, and `column` the indentation Markdown nests it at: where the text of
    the enclosing item starts, or 0. `start` and `end` index the section's text: the row's first line, and the line
    after its nested rows.
    """

    prefix: str
    parent: EpicId | None
    column: int
    start: int
    end: int

    # Normalized format: "<indentation and bullet>[EPIC_ID](path) Epic title"
    def __init__(self, input_str: DocumentText, store: EntityStore, parent: EpicId | None, column: int, start: int,
                 end: int) -> None:
        """Parse `input_str`, the first line of a list item, and keep `parent`, `column`, `start`, and `end`.

        Raises:
            ParseError - no epic ID, or no bullet at the start of the line
        """
        match = self._init_epic_link(input_str, store)
        prefix = _ITEM_PREFIX.match(match.string)
        if prefix is None:
            raise ParseError(input_str, "a list item such as - EPIC-FOO-0001")
        self.prefix = prefix[0]
        self.parent = parent
        self.column = column
        self.start = start
        self.end = end

    def normalize(self) -> None:
        """Render the row with its own indentation and bullet, the canonical link, and the epic's current title.

        Raises:
            ParseError - the target card is missing
        """
        super().normalize()
        title = self.get_target().document.title
        self.normalized = f"{self.prefix}{self.normalized.removeprefix('- ')} {title}".rstrip()
