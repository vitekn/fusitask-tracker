"""Links to epics."""

from __future__ import annotations

from pathlib import Path
import re
from ..base.entities_base import EntityStore, Entity
from ..base_types import DocumentText
from ..entity_ids import EpicId, EPIC_ID_PATTERN
from ..errors import ParseError
from ..base.links_base import EntityLink, relative_link_path, render_link


_EPIC_LINK_ID = re.compile(rf"(?<![\w-]){EPIC_ID_PATTERN.pattern}(?![\w-])", re.IGNORECASE | re.ASCII)


class EpicLink(EntityLink):
    """A row linking an epic, written `- [EPIC-ID](path)`."""

    label: EpicId

    # Normalized format: "- [EPIC_ID](path)"
    def __init__(self, input_str: DocumentText, store: EntityStore) -> None:
        """Parse the row `input_str` as a link to the epic ID it contains.

        Raises:
            ParseError - no epic ID
        """
        self._init_epic_link(input_str, store)

    def _init_epic_link(self, input_str: DocumentText, store: EntityStore) -> re.Match[str]:
        """Find the epic ID in `input_str`, initialize the link, and return the ID's match.

        Raises:
            ParseError - no epic ID
        """
        match = _EPIC_LINK_ID.search(input_str.get_text())
        if match is None:
            raise ParseError(input_str, "an epic ID such as EPIC-FOO-0001")
        super().__init__(input_str, EpicId(match[0]), store)
        return match

    @staticmethod
    def get_normalized_text(epic_id: EpicId, container_path: str | Path) -> str:
        """Return the row `- [EPIC-ID](path)` for `epic_id`, the path relative to `container_path`."""
        relative_path = relative_link_path(epic_id, container_path)
        return f"- {render_link(epic_id, relative_path)}"

    @staticmethod
    def from_epic_id(epic_id: EpicId, for_entity: Entity) -> EpicLink:
        """Return the canonical row for `epic_id` in the card of `for_entity`."""
        document = for_entity.document
        text = EpicLink.get_normalized_text(epic_id, for_entity.id.path)
        return EpicLink(DocumentText.from_text(text, document.path, document.filename), for_entity.store)

    def normalize(self) -> None:
        """Render the canonical row."""
        self.normalized = EpicLink.get_normalized_text(self.label, self.container_relative_path)
