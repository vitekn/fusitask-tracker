"""Links to project sprint lists."""

from __future__ import annotations

from ..base.entities_base import EntityStore
from ..base_types import DocumentText
from ..entity_ids import ProjectId, SprintListId
from ..base.links_base import EntityLink, relative_link_path, render_link


class SprintListLink(EntityLink):
    """A project's reference to one of its sprint lists, written `- [SPRINTLIST-CODE-KIND](path)`."""

    label: SprintListId

    def __init__(self, project_id: ProjectId, kind: str, source_dir: str, store: EntityStore) -> None:
        """Link the `kind` sprint list of `project_id` from the project card in `source_dir`."""
        identifier = SprintListId.from_project(project_id, kind)
        source = DocumentText.from_text(identifier.id, source_dir, project_id.filename)
        super().__init__(source, identifier, store)

    def normalize(self) -> None:
        """Render the canonical row."""
        relative_path = relative_link_path(self.label, self.container_relative_path)
        link = render_link(self.label, relative_path)
        self.normalized = f"- {link}"
