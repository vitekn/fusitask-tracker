"""Task card."""

from __future__ import annotations

from functools import partial

from ..base.entities_base import EntityStore
from ..entity_ids import EntityId
from ..links import EpicLink, SprintLink, TaskRelation, TaskRelationshipLink
from ..sections import TEXT_WITH_HEADINGS, CommentSection, LinkListSection
from .field_card import FieldCard


class TaskCard(FieldCard):
    """A task document."""
    section_structure = {
        "*": {
            "Fields": "*",
            "Description": "*",
            "Epics": "*",
            "Depends on": "*",
            "Sprints": {
                "Active": "*",
                "Completed": "*",
                "Backlog": "*",
            },
            "Comments": TEXT_WITH_HEADINGS,
        },
    }

    epic_section: LinkListSection[EpicLink]
    depends_on_section: LinkListSection[TaskRelationshipLink]
    active_sprint_section: LinkListSection[SprintLink]
    completed_sprint_section: LinkListSection[SprintLink]
    backlog_sprint_section: LinkListSection[SprintLink]
    comment_section: CommentSection

    def __init__(self, id: EntityId, store: EntityStore) -> None:
        """Read the task card of `id` and parse its fields, epics, dependencies, sprints, and comments.

        Raises:
            ValueError - bad path
            FileNotFoundError - no card file
            ParseError - a malformed row or link
        """
        super().__init__(store.resolve_file_path(id), store.changed_lines, self.section_structure)
        sections = self.body["*"].sections
        self.epic_section = LinkListSection(sections["Epics"], store, EpicLink)
        # A bare row means "is blocked by".
        self.depends_on_section = LinkListSection(
            sections["Depends on"], store,
            partial(TaskRelationshipLink, default_how=TaskRelation.block[TaskRelation.passive]),
        )
        sprints = sections["Sprints"].sections
        self.active_sprint_section = LinkListSection(sprints["Active"], store, SprintLink)
        self.completed_sprint_section = LinkListSection(sprints["Completed"], store, SprintLink)
        self.backlog_sprint_section = LinkListSection(sprints["Backlog"], store, SprintLink)
        self.comment_section = CommentSection(sections["Comments"])
