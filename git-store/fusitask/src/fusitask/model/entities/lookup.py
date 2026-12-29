"""Typed access to the entities that IDs and links name."""

from __future__ import annotations

from typing import overload

from ..base.entities_base import EntityStore, Entity
from ..entity_ids import EntityId, EpicId, ProjectId, SprintId, SprintListId, TaskId, UserId
from ..links import EntityLink, EpicLink, SprintLink, TaskLink
from .epic_entity import EpicEntity
from .project_entity import ProjectEntity
from .sprint_entity import SprintEntity
from .sprint_list import SprintListEntity
from .task_entity import TaskEntity
from .user_entity import UserEntity


# `ENTITY_TYPE_BY_ID` registers the entity class that these overloads name for each ID type.
@overload
def get_entity(store: EntityStore, id: TaskId) -> TaskEntity: ...
@overload
def get_entity(store: EntityStore, id: EpicId) -> EpicEntity: ...
@overload
def get_entity(store: EntityStore, id: SprintId) -> SprintEntity: ...
@overload
def get_entity(store: EntityStore, id: SprintListId) -> SprintListEntity: ...
@overload
def get_entity(store: EntityStore, id: ProjectId) -> ProjectEntity: ...
@overload
def get_entity(store: EntityStore, id: UserId) -> UserEntity: ...
def get_entity(store: EntityStore, id: EntityId) -> Entity:
    """Return the entity for `id`, loaded through `store`.

    Raises:
        ValueError - bad path
        FileNotFoundError - no card file
        ParseError - card does not parse
    """
    return store.get_object(id)


@overload
def get_target(link: TaskLink) -> TaskEntity: ...
@overload
def get_target(link: EpicLink) -> EpicEntity: ...
@overload
def get_target(link: SprintLink) -> SprintEntity: ...
def get_target(link: EntityLink) -> Entity:
    """Return the entity `link` names, loaded through the link's store.

    Raises:
        ParseError - at the row, the card is missing
    """
    return link.get_target()


@overload
def get_removed_target(store: EntityStore, link: TaskLink) -> TaskEntity | None: ...
@overload
def get_removed_target(store: EntityStore, link: EpicLink) -> EpicEntity | None: ...
@overload
def get_removed_target(store: EntityStore, link: SprintLink) -> SprintEntity | None: ...
def get_removed_target(store: EntityStore, link: EntityLink) -> Entity | None:
    """Return the working entity that the committed row `link`, now removed, names, or None when its card is missing.

    `store` is the working store.
    """
    try:
        # The committed row belongs to the historical store, so load through the working one.
        return store.get_object(link.label)
    except FileNotFoundError:
        return None
