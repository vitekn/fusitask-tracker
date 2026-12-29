"""Base class of the cards with fields."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path

from ..base.document import Document
from ..sections import FieldSection


class FieldCard(Document):
    """A card with a `## Fields` section under its title."""

    field_section: FieldSection

    def __init__(self, file_path: Path, changed_lines: Callable[[Path], set[int] | None],
                 structure: Mapping[str, object], unknown_section_target: str = "*.Description") -> None:
        """Read the card at `file_path` as `Document` does and parse its fields. `structure` declares `Fields`.

        Raises:
            FileNotFoundError - no card file
            ParseError - an unknown heading and no target section, or a malformed field row
        """
        super().__init__(file_path, changed_lines, structure, unknown_section_target)
        self.field_section = FieldSection(self.body["*"].sections["Fields"])

    def get_fields(self) -> FieldSection:
        """Return the `## Fields` section."""
        return self.field_section
