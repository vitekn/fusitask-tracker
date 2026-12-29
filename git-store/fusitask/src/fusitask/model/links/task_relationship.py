"""Task links with a relationship role."""

from __future__ import annotations

import re

from ..base.entities_base import EntityStore, Entity
from ..base_types import DocumentText
from ..entity_ids import TaskId
from ..errors import ParseError
from .task_link import TaskLink


BARE_LINK_PREFIX = re.compile(r"[ \t]*(?:[-+*][ \t]+)?\[?[ \t]*")


class TaskRelation:
    """Map each relationship name to its inward and outward labels."""

    passive = 0
    active = 1

    block = ["is blocked by", "blocks"]
    duplicate = ["is duplicated by", "duplicates"]
    clone = ["is cloned by", "clones"]
    related = ["relates to", "relates to"]

    key_words = {
        "prerequisite": block[passive],
        "blocked": block[passive],
        "blocks": block[active],
        "duplicate": duplicate[active],
        "duplicated": duplicate[passive],
        "duplicates": duplicate[active],
        "clone": clone[active],
        "cloned": clone[passive],
        "clones": clone[active],
        "related": related[active],
        "relates": related[active],
    }
    role_names = ", ".join(dict.fromkeys(key_words.values()))

    @staticmethod
    def parse_prefix(input_str: DocumentText, prefix: str, expected: str) -> str:
        """Return the one relationship role the keywords in `prefix` name, such as `is blocked by` for `blocked`.

        Raises:
            ParseError - at `input_str` with `expected`, no role or several
        """
        relations = {
            TaskRelation.key_words[word]
            for word in re.findall(r"\w+", prefix.casefold())
            if word in TaskRelation.key_words
        }
        if len(relations) != 1:
            raise ParseError(input_str, expected)
        return relations.pop()

    @staticmethod
    def inverse_role(role: str) -> str:
        """Return the role the other task's row holds for `role`, such as `blocks` for `is blocked by`.

        Raises:
            ValueError - an unknown role
        """
        for inward, outward in (TaskRelation.block, TaskRelation.duplicate, TaskRelation.clone, TaskRelation.related):
            if role == inward:
                return outward
            if role == outward:
                return inward
        raise ValueError(f"Unknown task relationship {role!r}")


class TaskRelationshipLink(TaskLink):
    """A `## Depends on` row, written `- role [TASK-ID](path) Title`."""

    how: str

    # Normalized format: "- relationship [TASK_ID](path) Task title"
    def __init__(self, input_str: DocumentText, store: EntityStore, *, default_how: str | None = None) -> None:
        """Parse the row `input_str`: its task ID and the role before it, or `default_how` for a bare link.

        Raises:
            ParseError - no task ID, or not exactly one role, listing the roles
        """
        match = self._init_task_link(input_str, store)
        prefix = match.string[:match.start()]
        if default_how is not None and BARE_LINK_PREFIX.fullmatch(prefix):
            self.how = default_how
        else:
            self.how = TaskRelation.parse_prefix(
                input_str, prefix, f"one task relationship before the task ID: {TaskRelation.role_names}")

    @staticmethod
    def from_task_id(task_id: TaskId, for_entity: Entity,
                     how: str = TaskRelation.block[TaskRelation.passive]) -> TaskRelationshipLink:
        """Return the canonical row for `task_id` with the role `how` and the task's title, in `for_entity`'s card.

        Raises:
            FileNotFoundError - no task card
        """
        store = for_entity.store
        task = store.get_object(task_id)
        document = for_entity.document
        text = TaskLink.get_normalized_text(task_id, for_entity.id.path, task.document.title)
        row = f"- {how} {text.removeprefix('- ')}"
        return TaskRelationshipLink(DocumentText.from_text(row, document.path, document.filename), store)

    def normalize(self) -> None:
        """Render an edited row with its role and the task's current title. Others stay as written.

        Raises:
            ParseError - the task card is missing
        """
        if self.has_changes():
            super().normalize()
            self.normalized = f"- {self.how} {self.normalized.removeprefix('- ')}"
