"""User profile card."""

from __future__ import annotations

from ..base.entities_base import EntityStore
from ..entity_ids import EntityId
from ..links import EpicLink, TaskLink
from ..sections import LinkListSection
from .field_card import FieldCard


class UserCard(FieldCard):
    """A user profile document."""
    section_structure = {
        "*": {
            "Fields": "*",
            "Epics": "*",
            "Tasks": "*",
        },
    }

    epic_section: LinkListSection[EpicLink]
    task_section: LinkListSection[TaskLink]

    def __init__(self, id: EntityId, store: EntityStore) -> None:
        """Read the profile of `id` and parse its fields, epics, and tasks. Other headings stay under the title.

        Raises:
            ValueError - bad path
            FileNotFoundError - no card file
            ParseError - a malformed row or link
        """
        super().__init__(store.resolve_file_path(id), store.changed_lines, self.section_structure, unknown_section_target="*")
        sections = self.body["*"].sections
        self.epic_section = LinkListSection(sections["Epics"], store, EpicLink)
        self.task_section = LinkListSection(sections["Tasks"], store, TaskLink)
