"""Project entity, its epic tree, and its sprint list links."""

from __future__ import annotations
import re

from ..documents import ProjectCard
from ..entity_ids import EpicId, ProjectId, TaskId
from ..errors import ParseError
from ..custom_fields import CustomFields
from ..fields import AssigneeField, Field, IdField, ProjectIdField, ProjectShortNameField
from ..links import SprintListLink
from ..sections import EpicTreeSection
from ..base.links_base import relative_link_path, render_link
from ..base.entities_base import EntityStore, Entity, on_id_row_changed


class ProjectEntity(Entity):
    """A project: its ID, short name, and assignee rows, epic tree, and links to its three sprint lists."""

    id: ProjectId
    document: ProjectCard
    custom_fields: CustomFields
    field_id: ProjectIdField
    field_short_name: ProjectShortNameField
    field_assignee: AssigneeField
    epics: EpicTreeSection
    active_sprints: SprintListLink
    backlog_sprints: SprintListLink
    completed_sprints: SprintListLink

    def __init__(self, id: ProjectId, store: EntityStore) -> None:
        """Read the project card of `id`. A missing ID row comes from `id`, and a missing assignee is empty.

        Raises:
            ValueError - bad path, or a broken configuration
            FileNotFoundError - no card file
            ParseError - a malformed row, no FIELD_SHORTNAME, or a custom field row the schema rejects
        """
        card = ProjectCard(id, store)
        super().__init__(id, card, store)
        fields = card.get_fields().present_fields()
        if ProjectIdField.model_name in fields:
            self.field_id = ProjectIdField(fields[ProjectIdField.model_name])
        else:
            self.field_id = ProjectIdField.from_id(id)

        if ProjectShortNameField.model_name not in fields:
            raise ParseError(card.get_fields().section.text, f"a {ProjectShortNameField.model_name} row")
        self.field_short_name = ProjectShortNameField(fields[ProjectShortNameField.model_name])
        if AssigneeField.model_name in fields:
            self.field_assignee = AssigneeField(fields[AssigneeField.model_name])
        else:
            self.field_assignee = AssigneeField.from_id(None)
        self.epics = card.epic_section
        self.active_sprints = SprintListLink(id, "active", card.path, store)
        self.backlog_sprints = SprintListLink(id, "backlog", card.path, store)
        self.completed_sprints = SprintListLink(id, "completed", card.path, store)
        self.custom_fields = CustomFields(
            card.get_fields().parsed_fields,
            {ProjectIdField.model_name, ProjectShortNameField.model_name, AssigneeField.model_name},
            store.configuration.schemas["project"], store.reference_time,
        )

    def _on_short_name_changed(self, old: Field | None, new: Field | None, has_history: bool) -> None:
        """On a committed card, restore the short name from history.

        Raises:
            ParseError - a short name set where history has none
        """
        # A new card has no historical short name to restore. An empty row counts as absent on either side.
        if not has_history:
            return
        if old is not None and old.field_value.normalized:
            self.field_short_name = ProjectShortNameField(old)
        elif new is not None and new.field_value.normalized:
            raise ParseError(new.original, "the short name field should always be set in history")

    def add_card(self, card_id: EpicId | TaskId) -> None:
        """List the epic or task `card_id` last under `## Epics` or `## Tasks`, unless a line there already names it."""
        section = self.document.body["*"].sections["Epics" if isinstance(card_id, EpicId) else "Tasks"]
        named = re.compile(rf"(?<![\w-]){re.escape(card_id.id)}(?![\w-])", re.IGNORECASE)
        if any(named.search(text) for _, text in section.text):
            return
        if isinstance(card_id, EpicId):
            self.epics.append(card_id)
        else:
            section.text.append(f"- {render_link(card_id, relative_link_path(card_id, self.id.path))}")

    def check(self) -> None:
        """Check that each required custom field has a value and that each epic has one row.

        Raises:
            ParseError - at `## Fields`, a required field without a value; at the second row of an epic
        """
        self.custom_fields.check_required(self.document.get_fields().section.text)
        self.epics.check()

    def write(self) -> None:
        """Check, rewrite the epic rows and the `## Fields` rows, ID, short name, assignee first, and write the card.

        Raises:
            ParseError - a problem `check()` reports, or a listed epic's card is missing
        """
        self.check()
        self.document.get_fields().set_fields([self.field_id, self.field_short_name, self.field_assignee,
                                               *self.custom_fields.rows()])
        self.epics.normalize()
        self.document.normalize()
        self.document.write()

    field_handlers = {IdField.model_name: on_id_row_changed, ProjectShortNameField.model_name: _on_short_name_changed}
