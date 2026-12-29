"""Active, backlog, and completed sprint list documents."""

from __future__ import annotations

from pathlib import Path

from ..base.entities_base import EntityStore
from ..entity_ids import ProjectId, SprintListId
from ..links import SprintLink
from ..sections import LinkListSection
from ..base.document import Document


class SprintList(Document):
    """A project's sprint list file: one sprint link per row under the title."""

    list_filename: str
    sprint_section: LinkListSection[SprintLink]

    def __init__(self, id: SprintListId | ProjectId, store: EntityStore) -> None:
        """Read the `list_filename` list of `id`, a sprint list ID or the owning project's ID, and parse its rows.

        Raises:
            ValueError - an ID of another list, or a bad path
            FileNotFoundError - no list file
            ParseError - a malformed row or a heading under the title
        """
        if isinstance(id, ProjectId):
            list_id = SprintListId.from_project(id, Path(self.list_filename).stem)
        else:
            list_id = id

        if list_id.filename != self.list_filename:
            raise ValueError(f"{type(self).__name__} requires {self.list_filename}, got {list_id.filename}")
        super().__init__(store.resolve_file_path(list_id), store.changed_lines, {"*": "*"})
        self.sprint_section = LinkListSection(self.body["*"], store, SprintLink)


class ActiveSprintList(SprintList):
    """A project's active sprint list document."""

    list_filename = "active.md"


class BacklogSprintList(SprintList):
    """A project's backlog sprint list document."""

    list_filename = "backlog.md"


class CompletedSprintList(SprintList):
    """A project's completed sprint list document."""

    list_filename = "completed.md"
