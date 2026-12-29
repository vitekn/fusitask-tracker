"""Task entity and its relationships."""

from __future__ import annotations

from ..base_types import DocumentText, SprintStateValue
from ..documents import TaskCard
from ..entity_ids import EntityId, EpicId, SprintId, TaskId
from ..custom_fields import CustomFields
from ..field_definition import FieldDefinition
from ..fields import AssigneeField, IdField, TaskIdField, TaskStatusField
from ..links import EpicLink, SprintLink, TaskRelationshipLink
from ..workflow import default_status, task_workflow
from ..base.entities_base import EntityStore, Entity, on_id_row_changed, read_id_row


_SPRINT_LISTS = {
    SprintStateValue.OPEN: "backlog_sprints",
    SprintStateValue.RUNNING: "active_sprints",
    SprintStateValue.CLOSED: "completed_sprints",
}


class TaskEntity(Entity):
    """A task: its ID, status, and assignee rows, epics, dependencies, and sprint backlinks."""

    id: TaskId
    document: TaskCard
    workflow: FieldDefinition
    custom_fields: CustomFields
    field_id: TaskIdField
    field_status: TaskStatusField
    field_assignee: AssigneeField
    epics: list[EpicLink]
    depends_on: list[TaskRelationshipLink]
    active_sprints: list[SprintLink]
    completed_sprints: list[SprintLink]
    backlog_sprints: list[SprintLink]

    def __init__(self, id: EntityId, store: EntityStore) -> None:
        """Read the task card of `id`.

        A missing ID row, or a `-0000` placeholder, comes from the filename; a draft without one must have the row.
        The status follows the task workflow; a missing one is its default. A missing assignee is empty. Draft
        comments are filled from the store's `account` and `reference_time`.

        Raises:
            ValueError - bad path, or a broken configuration
            FileNotFoundError - no card file
            ParseError - a malformed row or link, a custom field row the schema rejects, or a draft comment without
                an account
        """
        card = TaskCard(id, store)
        if card.comment_section.drafts:
            card.comment_section.fill_drafts(store.account, store.reference_time)
        super().__init__(id, card, store)
        fields = card.get_fields().present_fields()
        self.field_id = read_id_row(fields, card.get_fields().section.text, id, TaskIdField,
                                    "TASK-[SHORT_PROJECT_NAME]-0001")
        self.workflow = task_workflow(store)
        if TaskStatusField.model_name in fields:
            self.field_status = TaskStatusField(fields[TaskStatusField.model_name], self.workflow)
        else:
            self.field_status = TaskStatusField.from_status(default_status(self.workflow), self.workflow)
        if AssigneeField.model_name in fields:
            self.field_assignee = AssigneeField(fields[AssigneeField.model_name])
        else:
            self.field_assignee = AssigneeField.from_id(None)
        self.epics = card.epic_section.parsed_links
        self.depends_on = card.depends_on_section.parsed_links
        self.active_sprints = card.active_sprint_section.parsed_links
        self.completed_sprints = card.completed_sprint_section.parsed_links
        self.backlog_sprints = card.backlog_sprint_section.parsed_links
        self.custom_fields = CustomFields(
            card.get_fields().parsed_fields,
            {TaskIdField.model_name, TaskStatusField.model_name, AssigneeField.model_name},
            store.configuration.schemas["task"], store.reference_time,
        )

    def add_epic(self, epic_id: EpicId) -> None:
        """Append a link to `epic_id` under `## Epics` unless one is there."""
        if all(link.label != epic_id for link in self.epics):
            self.epics = [*self.epics, EpicLink.from_epic_id(epic_id, self)]

    def remove_epic(self, epic_id: EpicId) -> None:
        """Remove the links to `epic_id` from `## Epics`."""
        self.epics = [link for link in self.epics if link.label != epic_id]

    def add_sprint(self, sprint_id: SprintId, state: SprintStateValue) -> None:
        """Append a backlink to `sprint_id` to the `## Sprints` list for `state` unless one is there."""
        attribute = _SPRINT_LISTS[state]
        links = getattr(self, attribute)
        if all(link.label != sprint_id for link in links):
            source = DocumentText.from_text(f"- {sprint_id.id}", self.document.path, self.document.filename)
            setattr(self, attribute, [*links, SprintLink(source, self.store)])

    def remove_sprint(self, sprint_id: SprintId, state: SprintStateValue) -> None:
        """Remove the backlinks to `sprint_id` from the `## Sprints` list for `state`."""
        attribute = _SPRINT_LISTS[state]
        setattr(self, attribute, [link for link in getattr(self, attribute) if link.label != sprint_id])

    def normalize(self) -> None:
        """Rebuild the link sections and the `## Fields` rows, ID, assignee, and status first, and render the card."""
        epic_section = self.document.epic_section
        epic_section.clear()
        for epic in self.epics:
            epic_section.append(epic)

        section = self.document.depends_on_section
        section.clear()
        for task in self.depends_on:
            section.append(task)

        for sprint_section, sprints in (
            (self.document.active_sprint_section, self.active_sprints),
            (self.document.completed_sprint_section, self.completed_sprints),
            (self.document.backlog_sprint_section, self.backlog_sprints),
        ):
            sprint_section.clear()
            for sprint in sprints:
                sprint_section.append(sprint)

        self.document.get_fields().set_fields([self.field_id, self.field_assignee, self.field_status,
                                               *self.custom_fields.rows()])
        self.document.normalize()

    def check(self) -> None:
        """Check that each required custom field has a value.

        Raises:
            ParseError - at `## Fields`, a required field without a value
        """
        self.custom_fields.check_required(self.document.get_fields().section.text)

    def write(self) -> None:
        """Check, render, and write the task's card.

        Raises:
            ParseError - a problem `check()` reports
        """
        self.check()
        self.normalize()
        self.document.write()

    field_handlers = {IdField.model_name: on_id_row_changed}
