"""Epic links with an optional relationship role."""

from __future__ import annotations

import re

from ..base.entities_base import EntityStore, Entity
from ..base_types import DocumentText
from ..entity_ids import EpicId
from .epic_link import EpicLink
from .task_relationship import TaskRelation, BARE_LINK_PREFIX


PARENT_ROLE = "has parent"
_PARENT_PREFIX = re.compile(r"[ \t]*(?:[-+*][ \t]+)?has[ \t]+parent[ \t]*\[?[ \t]*", re.IGNORECASE)


class EpicRelationshipLink(EpicLink):
    """A `## Linked epics` row: a bare child link, `has parent`, or a task relationship role, with the epic's title."""

    how: str | None
    title: str

    # Normalized format: "- relationship [EPIC_ID](path) Epic title"
    def __init__(self, input_str: DocumentText, store: EntityStore) -> None:
        """Parse the row `input_str`: its epic ID and the role before it, None for a bare child link.

        Raises:
            ParseError - no epic ID, or not exactly one role, listing the roles
        """
        match = self._init_epic_link(input_str, store)
        prefix = match.string[:match.start()]
        self.how = None
        self.title = ""
        if _PARENT_PREFIX.fullmatch(prefix):
            self.how = PARENT_ROLE
        elif not BARE_LINK_PREFIX.fullmatch(prefix):
            self.how = TaskRelation.parse_prefix(
                input_str, prefix, f"one epic relationship before the epic ID: {PARENT_ROLE}, "
                                   f"{TaskRelation.role_names}, or none for a child")

    def inverse_role(self) -> str | None:
        """Return the target row's role: `has parent` for a child, None for a parent, else the inverse task role."""
        if self.how is None:
            return PARENT_ROLE
        if self.how == PARENT_ROLE:
            return None
        return TaskRelation.inverse_role(self.how)

    @staticmethod
    def from_epic_id(epic_id: EpicId, for_entity: Entity, how: str | None = None) -> EpicRelationshipLink:
        """Return the row for `epic_id` with the role `how`, None for a child, in the card of `for_entity`."""
        text = EpicLink.get_normalized_text(epic_id, for_entity.id.path)
        if how is not None:
            text = f"- {how} {text.removeprefix('- ')}"
        document = for_entity.document
        return EpicRelationshipLink(DocumentText.from_text(text, document.path, document.filename), for_entity.store)

    def normalize(self) -> None:
        """Render the canonical row, with the role and the target's current title unless it is a bare child link.

        Raises:
            ParseError - the target card is missing
        """
        super().normalize()
        if self.how is not None:
            self.title = self.get_target().document.title
            self.normalized = f"- {self.how} {self.normalized.removeprefix('- ')} {self.title}"
