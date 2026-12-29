"""Sprint card."""

from __future__ import annotations

from collections.abc import Sequence

from ..base.entities_base import EntityStore
from ..entity_ids import EntityId
from ..links import InSprintTaskLink
from ..sections import HeadingGroups, LinkListSection, Section
from .field_card import FieldCard


class SprintCard(FieldCard):
    """A sprint document: its fields, description, and the task rows of each status group under `## Tasks`."""

    tasks_section: Section
    task_groups: dict[str, LinkListSection[InSprintTaskLink]]

    def __init__(self, id: EntityId, store: EntityStore, statuses: Sequence[str]) -> None:
        """Read the sprint card of `id` and parse its fields and the task rows of each status group.

        The groups are the `### <status>` headings under `## Tasks`, in written order, then the missing `statuses`.

        Raises:
            ValueError - bad path
            FileNotFoundError - no card file
            ParseError - a malformed row or link
        """
        structure = {"*": {"Fields": "*", "Description": "*", "Tasks": HeadingGroups(tuple(statuses))}}
        super().__init__(store.resolve_file_path(id), store.changed_lines, structure)
        sections = self.body["*"].sections
        self.tasks_section = sections["Tasks"]
        self.task_groups = {name: LinkListSection(section, store, InSprintTaskLink)
                            for name, section in self.tasks_section.sections.items()}
