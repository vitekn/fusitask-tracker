"""User entity and its assigned epic and task links."""

from __future__ import annotations

from ..documents import UserCard
from ..entity_ids import UserId
from ..errors import ParseError
from ..fields import UserIdField
from ..links import EpicLink, TaskLink
from ..base.entities_base import EntityStore, Entity


class UserEntity(Entity):
    """A user profile: its ID row and the epics and tasks assigned to the user."""

    id: UserId
    document: UserCard
    field_id: UserIdField
    epics: list[EpicLink]
    tasks: list[TaskLink]

    def __init__(self, id: UserId, store: EntityStore) -> None:
        """Read the profile of `id`. A missing ID row comes from the filename.

        Raises:
            ValueError - bad path
            FileNotFoundError - no profile file
            ParseError - a malformed row or link
        """
        card = UserCard(id, store)
        super().__init__(id, card, store)
        id_field = card.get_fields().present_fields().get(UserIdField.model_name)
        self.field_id = UserIdField.from_id(id) if id_field is None else UserIdField(id_field)
        self.epics = card.epic_section.parsed_links
        self.tasks = card.task_section.parsed_links

    def check(self) -> None:
        """Check that the ID row matches the profile's filename.

        Raises:
            ParseError - at the ID row, another profile
        """
        if self.field_id.entity_id.filename != self.id.filename:
            raise ParseError(self.field_id.original, f"{UserIdField.model_name} matching {self.id.filename}")

    def write(self) -> None:
        """Check, rebuild the link lists and the `## Fields` rows, and write the profile.

        Raises:
            ParseError - a problem `check()` reports
        """
        self.check()
        epic_section = self.document.epic_section
        epic_section.clear()
        for epic in self.epics:
            epic_section.append(epic)

        task_section = self.document.task_section
        task_section.clear()
        for task in self.tasks:
            task_section.append(task)

        self.document.get_fields().set_fields([self.field_id])

        self.document.normalize()
        self.document.write()
