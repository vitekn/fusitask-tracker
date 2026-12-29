"""Choose the function that applies a card's change to other cards."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import TypeVar

from ..model.base.entities_base import get_field_name
from ..model.base_types import EntityText
from ..model.entities import Entity, EpicEntity, ProjectEntity, SprintEntity, SprintListEntity, TaskEntity
from ..model.fields import AssigneeField, Field, TaskStatusField
from .assignee import sync_epic_assignee, sync_task_assignee
from .cards import (
    add_epic_to_project, add_task_to_project, add_to_sprint_list, sync_epic_title, sync_sprint_title, sync_task_title,
)
from .links import sync_epic_tasks, sync_linked_epics, sync_linked_tasks, sync_project_epics, sync_task_epics
from .sprints import sync_listed_sprints, sync_sprint_tasks, sync_task_sprints, sync_task_status


T = TypeVar("T")

_FIELD_HANDLERS: Mapping[type[Entity], Mapping[str, Callable[..., None]]] = {
    TaskEntity: {TaskStatusField.model_name: sync_task_status, AssigneeField.model_name: sync_task_assignee},
    EpicEntity: {AssigneeField.model_name: sync_epic_assignee},
}
# A key ending in "/*" matches every heading under that section, and its function also takes the heading.
_LINK_HANDLERS: Mapping[type[Entity], Mapping[str, Callable[..., None]]] = {
    TaskEntity: {"Epics": sync_task_epics, "Depends on": sync_linked_tasks, "Sprints/*": sync_task_sprints},
    EpicEntity: {"Tasks": sync_epic_tasks, "Linked epics": sync_linked_epics},
    ProjectEntity: {"Epics": sync_project_epics},
    SprintEntity: {"Tasks/*": sync_sprint_tasks},
    SprintListEntity: {"*": sync_listed_sprints},
}
_TITLE_HANDLERS: Mapping[type[Entity], Callable[..., None]] = {
    TaskEntity: sync_task_title, EpicEntity: sync_epic_title, SprintEntity: sync_sprint_title,
}
_NEW_CARD_HANDLERS: Mapping[type[Entity], Callable[..., None]] = {
    TaskEntity: add_task_to_project, EpicEntity: add_epic_to_project, SprintEntity: add_to_sprint_list,
}


def _for_entity(handlers: Mapping[type[Entity], T], entity: Entity) -> T | None:
    """Return the value that `handlers` holds for the class of `entity` or its base class, or None."""
    return next((value for entity_type, value in handlers.items() if isinstance(entity, entity_type)), None)


def sync_field(entity: Entity, old: Field | None, new: Field | None, has_history: bool) -> None:
    """Pass a changed `## Fields` row of `entity` to the function registered for its class and field name, if any.

    `old` or `new` is None for an absent row. `has_history` tells whether the card has a committed version.
    """
    handler = (_for_entity(_FIELD_HANDLERS, entity) or {}).get(get_field_name(old, new))
    if handler is not None:
        handler(entity, old, new, has_history)


def sync_links(entity: Entity, old: Sequence[EntityText] | None, new: Sequence[EntityText] | None,
               section_path: str) -> None:
    """Pass a changed link section of `entity` to the function registered for its class and `section_path`, if any.

    `old` or `new` is None for an absent section.
    """
    handlers = _for_entity(_LINK_HANDLERS, entity) or {}
    section, _, heading = section_path.partition("/")
    if section_path in handlers:
        handlers[section_path](entity, old, new)
    elif heading and f"{section}/*" in handlers:
        handlers[f"{section}/*"](entity, old, new, heading)


def sync_title(entity: Entity) -> None:
    """Pass `entity`, whose title changed, to the function registered for its class, if any."""
    handler = _for_entity(_TITLE_HANDLERS, entity)
    if handler is not None:
        handler(entity)


def sync_new_card(entity: Entity) -> None:
    """Pass `entity`, a card without a committed version, to the function registered for its class, if any."""
    handler = _for_entity(_NEW_CARD_HANDLERS, entity)
    if handler is not None:
        handler(entity)
