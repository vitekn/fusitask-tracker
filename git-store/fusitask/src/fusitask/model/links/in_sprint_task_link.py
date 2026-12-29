"""Sprint task links with an assignee marker."""

from __future__ import annotations

from pathlib import Path
import re

from ..base.entities_base import EntityStore, Entity
from ..base_types import DocumentText
from ..entity_ids import TaskId
from ..errors import ParseError
from ..fields import AssigneeField, field_row
from .task_link import TaskLink


_BRACKETED_ASSIGNEE = re.compile(r"[ \t]+Assignee:[ \t]*\[([^\[\]\r\n]*)\]", re.IGNORECASE)


_BARE_ASSIGNEE = re.compile(r"[ \t]+Assignee:([^\[\]\r\n]*)\Z", re.IGNORECASE)


class InSprintTaskLink(TaskLink):
    """A sprint task row, written `- [TASK-ID](path) Title Assignee:[User_ID]`, with `Assignee:[]` when unassigned."""

    field_assignee: AssigneeField

    # Normalized format: "- [TASK_ID](path) Task title Assignee:[USER_ID]"
    # Use Assignee:[] when the task is unassigned.
    def __init__(self, input_str: DocumentText, store: EntityStore) -> None:
        """Parse the row `input_str`: the task ID and the assignee marker, bracketed or bare.

        A row without a marker takes the task's current assignee.

        Raises:
            ParseError - several lines, no task ID, a missing task card, or an invalid user ID
        """
        task = self._init_task_link(input_str, store)
        if input_str.lines_count() != 1:
            raise ParseError(input_str, "a sprint task row on one line")
        line = task.string.rstrip()
        assignee = _BRACKETED_ASSIGNEE.search(line, task.end()) or _BARE_ASSIGNEE.search(line, task.end())
        if assignee is not None:
            user_id = re.sub(r"\s+", "_", assignee[1].strip())
        else:
            # Only a written marker is an assignment edit, so a row without one keeps the task's assignee.
            try:
                user_id = store.task_assignee(self.label).field_value.normalized
            except FileNotFoundError as error:
                raise ParseError(input_str, f"an existing task {self.label.id}") from error
        line_number, _ = next(iter(input_str))
        field = DocumentText(
            input_str.path, input_str.filename,
            [(line_number, field_row(AssigneeField.model_name, user_id))], input_str.changed_lines,
        )
        try:
            self.field_assignee = AssigneeField(field)
        except ValueError as error:
            raise ParseError(input_str, str(error)) from error

    @staticmethod
    def get_sprint_row_text(id: TaskId, container_path: str | Path, title: str, assignee: str) -> str:
        """Return the canonical row for `id` with `title` and `assignee`, the path relative to `container_path`."""
        text = TaskLink.get_normalized_text(id, container_path, title)
        return f"{text} Assignee:[{assignee}]"

    @staticmethod
    def from_task_id(task_id: TaskId, for_entity: Entity, assignee: AssigneeField | None = None) -> InSprintTaskLink:
        """Render a canonical row with the given assignee marker, or the task's assignee by default."""
        store = for_entity.store
        document = for_entity.document
        task = store.get_object(task_id)
        marker = assignee if assignee is not None else store.task_assignee(task_id)
        text = InSprintTaskLink.get_sprint_row_text(
            task_id, for_entity.id.path, task.document.title, marker.field_value.normalized,
        )
        return InSprintTaskLink(DocumentText.from_text(text, document.path, document.filename), store)

    def normalize(self) -> None:
        """Render an edited row, or one with an edited assignee, with the task's current title.

        Other rows stay as written.

        Raises:
            ParseError - the task card is missing
        """
        if self.has_changes() or self.field_assignee.has_changes():
            task = self.get_target()
            self.title = task.document.title
            self.normalized = InSprintTaskLink.get_sprint_row_text(self.label, self.container_relative_path, self.title, self.field_assignee.field_value.normalized)
