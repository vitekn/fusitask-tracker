"""Links to tasks."""

from __future__ import annotations

from pathlib import Path
import re
from ..base.entities_base import EntityStore, Entity
from ..base_types import DocumentText
from ..entity_ids import TaskId, TASK_ID_PATTERN
from ..errors import ParseError
from ..base.links_base import EntityLink, relative_link_path, render_link

_TASK_LINK_ID = re.compile(rf"(?<![\w-]){TASK_ID_PATTERN.pattern}(?![\w-])", re.IGNORECASE | re.ASCII)


class TaskLink(EntityLink):
    """A row linking a task, written `- [TASK-ID](path) Title`."""

    label: TaskId
    title: str

    # Normalized format: "- [TASK_ID](path) Task title"
    def __init__(self, input_str: DocumentText, store: EntityStore) -> None:
        """Parse the row `input_str` as a link to the task ID it contains.

        Raises:
            ParseError - no task ID
        """
        self._init_task_link(input_str, store)

    def _init_task_link(self, input_str: DocumentText, store: EntityStore) -> re.Match[str]:
        """Find the task ID in `input_str`, initialize the link with an empty title, and return the ID's match.

        Raises:
            ParseError - no task ID
        """
        match = _TASK_LINK_ID.search(input_str.get_text())
        if match is None:
            raise ParseError(input_str, "a task ID such as TASK-FOO-0001")
        super().__init__(input_str, TaskId(match[0]), store)
        self.title = ""
        return match

    @staticmethod
    def get_normalized_text(id: TaskId, container_path: str | Path, title: str) -> str:
        """Return the row `- [TASK-ID](path) title` for `id`, the path relative to `container_path`."""
        relative_path = relative_link_path(id, container_path)
        return f"- {render_link(id, relative_path)} {title}"

    @staticmethod
    def from_task_id(task_id: TaskId, for_entity: Entity) -> TaskLink:
        """Return the canonical row for `task_id`, with its current title, in the card of `for_entity`.

        Raises:
            FileNotFoundError - no task card
        """
        store = for_entity.store
        document = for_entity.document
        task = store.get_object(task_id)
        text = TaskLink.get_normalized_text(task_id, for_entity.id.path, task.document.title)
        return TaskLink(DocumentText.from_text(text, document.path, document.filename), store)

    def normalize(self) -> None:
        """Render an edited row with the task's current title. Others stay as written.

        Raises:
            ParseError - the task card is missing
        """
        if self.has_changes():
            task = self.get_target()
            self.title = task.document.title
            self.normalized = TaskLink.get_normalized_text(self.label, self.container_relative_path, self.title)
