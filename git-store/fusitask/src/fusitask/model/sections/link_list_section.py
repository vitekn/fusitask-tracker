"""Section containing entity links."""

from __future__ import annotations

from collections.abc import Callable
import logging
from typing import Generic, TypeVar

from ..base.entities_base import EntityStore
from ..base_types import DocumentText
from ..links import EntityLink
from ..base.sections_base import Section


logger = logging.getLogger("fusitask.model.sections")
LinkT = TypeVar("LinkT", bound=EntityLink)


class LinkListSection(Generic[LinkT]):
    """A section of a card with one link per non-blank row."""

    section: Section
    parsed_links: list[LinkT]

    def __init__(self, section: Section, store: EntityStore,
                 parse_row: Callable[[DocumentText, EntityStore], LinkT]) -> None:
        """Parse each non-blank row of `section`'s own text with `parse_row(row, store)`.

        Register the links on `section`.

        Raises:
            ParseError - a row `parse_row` rejects
        """
        self.parsed_links = []
        section.parsed_links = self.parsed_links
        self.section = section
        for index, (_, text) in enumerate(section.text):
            if text.strip():
                link = parse_row(section.text.slice(index, index + 1), store)
                self.parsed_links.append(link)
                if link.has_changes():
                    logger.debug(
                        "Changed link in %s/%s at lines %s: %s",
                        link.original.path, link.original.filename, link.original.changed_lines, link.normalized,
                    )

    def clear(self) -> None:
        """Empty the section's own text."""
        self.section.text = self.section.text.slice(0, 0)

    def append(self, link: LinkT) -> None:
        """Normalize `link` and append its row to the section's text."""
        link.normalize()
        self.section.text.append(link.normalized)
