"""Active, backlog, and completed sprint list entities."""

from __future__ import annotations

from ..base_types import SprintStateValue
from ..documents.sprint_list import ActiveSprintList, BacklogSprintList, CompletedSprintList, SprintList
from ..entity_ids import SprintListId
from ..links import SprintLink
from ..base.entities_base import EntityStore, Entity


class SprintListEntity(Entity):
    """A project's sprint list, whose sprints all have the list's state."""

    id: SprintListId
    document: SprintList
    sprints: list[SprintLink]
    sprint_state: SprintStateValue

    def __init__(self, id: SprintListId, card: SprintList, store: EntityStore) -> None:
        """Keep the list `id`, its parsed `card`, and its sprint links."""
        super().__init__(id, card, store)
        self.sprints = card.sprint_section.parsed_links

    @staticmethod
    def from_id(id: SprintListId, store: EntityStore) -> SprintListEntity:
        """Return the active, backlog, or completed list entity for `id`."""
        return _SPRINT_LIST_ENTITIES[id.filename](id, store)

    def write(self) -> None:
        """Rebuild the rows with each sprint's current title and state and write the list."""
        section = self.document.sprint_section
        section.clear()
        for sprint in self.sprints:
            section.append(sprint)
        self.document.normalize()
        self.document.write()


class ActiveSprintListEntity(SprintListEntity):
    """A project's active sprint list, `RUNNING` sprints."""

    sprint_state = SprintStateValue.RUNNING

    def __init__(self, id: SprintListId, store: EntityStore) -> None:
        """Read the active list `id`.

        Raises:
            ValueError - bad path
            FileNotFoundError - no card file
            ParseError - a malformed row or link
        """
        super().__init__(id, ActiveSprintList(id, store), store)


class BacklogSprintListEntity(SprintListEntity):
    """A project's backlog sprint list, `OPEN` sprints."""

    sprint_state = SprintStateValue.OPEN

    def __init__(self, id: SprintListId, store: EntityStore) -> None:
        """Read the backlog list `id`.

        Raises:
            ValueError - bad path
            FileNotFoundError - no card file
            ParseError - a malformed row or link
        """
        super().__init__(id, BacklogSprintList(id, store), store)


class CompletedSprintListEntity(SprintListEntity):
    """A project's completed sprint list, `CLOSED` sprints."""

    sprint_state = SprintStateValue.CLOSED

    def __init__(self, id: SprintListId, store: EntityStore) -> None:
        """Read the completed list `id`.

        Raises:
            ValueError - bad path
            FileNotFoundError - no card file
            ParseError - a malformed row or link
        """
        super().__init__(id, CompletedSprintList(id, store), store)


_SPRINT_LIST_ENTITIES = {
    ActiveSprintList.list_filename: ActiveSprintListEntity,
    BacklogSprintList.list_filename: BacklogSprintListEntity,
    CompletedSprintList.list_filename: CompletedSprintListEntity,
}
