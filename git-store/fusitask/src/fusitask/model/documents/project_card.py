"""Project card."""

from __future__ import annotations

from ..base.entities_base import EntityStore
from ..entity_ids import EntityId
from ..sections import EpicTreeSection
from .field_card import FieldCard


class ProjectCard(FieldCard):
    """A project document."""
    section_structure = {
        "*": {
            "Fields": "*",
            "Description": "*",
            "Epics": "*",
            "Tasks": "*",
        },
    }

    epic_section: EpicTreeSection

    def __init__(self, id: EntityId, store: EntityStore) -> None:
        """Read the project card of `id` and parse its fields and epic tree. `## Tasks` stays text.

        Raises:
            ValueError - bad path
            FileNotFoundError - no card file
            ParseError - a malformed field row
        """
        super().__init__(store.resolve_file_path(id), store.changed_lines, self.section_structure)
        self.epic_section = EpicTreeSection(self.body["*"].sections["Epics"], store)
