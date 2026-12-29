"""Epic entity and its relationships."""

from __future__ import annotations

from ..documents import EpicCard
from ..entity_ids import EntityId, EpicId, TaskId
from ..custom_fields import CustomFields
from ..fields import AssigneeField, EpicIdField, IdField
from ..links import EpicRelationshipLink, TaskLink
from ..base.entities_base import EntityStore, Entity, on_id_row_changed, read_id_row


class EpicEntity(Entity):
    """An epic: its ID and assignee rows, linked epics, and tasks."""

    id: EpicId
    document: EpicCard
    custom_fields: CustomFields
    field_id: EpicIdField
    field_assignee: AssigneeField
    linked_epics: list[EpicRelationshipLink]
    tasks: list[TaskLink]

    def __init__(self, id: EntityId, store: EntityStore) -> None:
        """Read the epic card of `id`.

        A missing ID row, or a `-0000` placeholder, comes from the filename; a draft without one must have the row.
        A missing assignee is empty. Draft comments are filled from the store's `account` and `reference_time`.

        Raises:
            ValueError - bad path, or a broken configuration
            FileNotFoundError - no card file
            ParseError - a malformed row or link, a custom field row the schema rejects, or a draft comment without
                an account
        """
        card = EpicCard(id, store)
        if card.comment_section.drafts:
            card.comment_section.fill_drafts(store.account, store.reference_time)
        fields = card.get_fields().present_fields()
        self.field_id = read_id_row(fields, card.get_fields().section.text, id, EpicIdField,
                                    "EPIC-[SHORT_PROJECT_NAME]-0001")
        super().__init__(id if isinstance(id, EpicId) else self.field_id.entity_id, card, store)

        if AssigneeField.model_name in fields:
            self.field_assignee = AssigneeField(fields[AssigneeField.model_name])
        else:
            self.field_assignee = AssigneeField.from_id(None)
        self.linked_epics = card.epic_section.parsed_links
        self.tasks = card.task_section.parsed_links
        self.custom_fields = CustomFields(
            card.get_fields().parsed_fields,
            {EpicIdField.model_name, AssigneeField.model_name},
            store.configuration.schemas["epic"], store.reference_time,
        )

    def add_task(self, task_id: TaskId) -> None:
        """Append a link to `task_id` under `## Tasks` unless one is there."""
        if all(link.label != task_id for link in self.tasks):
            self.tasks = [*self.tasks, TaskLink.from_task_id(task_id, self)]

    def remove_task(self, task_id: TaskId) -> None:
        """Remove the links to `task_id` from `## Tasks`."""
        self.tasks = [link for link in self.tasks if link.label != task_id]

    def normalize(self) -> None:
        """Rebuild the link sections and the `## Fields` rows, ID and assignee first, and render the card."""
        epic_section = self.document.epic_section
        epic_section.clear()
        for epic in self.linked_epics:
            epic_section.append(epic)

        task_section = self.document.task_section
        task_section.clear()
        for task in self.tasks:
            task_section.append(task)

        self.document.get_fields().set_fields([self.field_id, self.field_assignee, *self.custom_fields.rows()])
        self.document.normalize()

    def check(self) -> None:
        """Check that each required custom field has a value.

        Raises:
            ParseError - at `## Fields`, a required field without a value
        """
        self.custom_fields.check_required(self.document.get_fields().section.text)

    def write(self) -> None:
        """Check, render, and write the epic's card.

        Raises:
            ParseError - a problem `check()` reports
        """
        self.check()
        self.normalize()
        self.document.write()

    field_handlers = {IdField.model_name: on_id_row_changed}
