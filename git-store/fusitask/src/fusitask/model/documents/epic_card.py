"""Epic card."""

from __future__ import annotations

from ..base.entities_base import EntityStore
from ..entity_ids import EntityId
from ..links import EpicRelationshipLink, TaskLink
from ..sections import TEXT_WITH_HEADINGS, CommentSection, LinkListSection
from .field_card import FieldCard


class EpicCard(FieldCard):
    """An epic document."""
    section_structure = {
        "*": {
            "Fields": "*",
            "Description": "*",
            "Linked epics": "*",
            "Tasks": "*",
            "Comments": TEXT_WITH_HEADINGS,
        },
    }

    epic_section: LinkListSection[EpicRelationshipLink]
    task_section: LinkListSection[TaskLink]
    comment_section: CommentSection

    def __init__(self, id: EntityId, store: EntityStore) -> None:
        """Read the epic card of `id` and parse its fields, linked epics, tasks, and comments.

        Raises:
            ValueError - bad path
            FileNotFoundError - no card file
            ParseError - a malformed row or link
        """
        super().__init__(store.resolve_file_path(id), store.changed_lines, self.section_structure)
        self.epic_section = LinkListSection(self.body["*"].sections["Linked epics"], store, EpicRelationshipLink)
        self.task_section = LinkListSection(self.body["*"].sections["Tasks"], store, TaskLink)
        self.comment_section = CommentSection(self.body["*"].sections["Comments"])
