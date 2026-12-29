"""Entities loaded from version 2 documents."""

from collections.abc import Callable, Mapping
from typing import Any

from ..base.entities_base import EntityStore, Entity
from ..entity_ids import EntityId, EpicId, ProjectId, SprintId, SprintListId, TaskId, UserId
from .epic_entity import EpicEntity
from .lookup import get_entity, get_removed_target, get_target
from .project_entity import ProjectEntity
from .sprint_entity import SprintEntity
from .sprint_list import ActiveSprintListEntity, BacklogSprintListEntity, CompletedSprintListEntity, SprintListEntity
from .task_entity import TaskEntity
from .user_entity import UserEntity

# What creates the entity of each ID type from its ID and the store. `lookup.py` names the same classes as types.
ENTITY_TYPE_BY_ID: Mapping[type[EntityId], Callable[[Any, EntityStore], Entity]] = {
    TaskId: TaskEntity,
    EpicId: EpicEntity,
    SprintId: SprintEntity,
    SprintListId: SprintListEntity.from_id,
    ProjectId: ProjectEntity,
    UserId: UserEntity,
}

__all__ = [
    "ENTITY_TYPE_BY_ID",
    "ActiveSprintListEntity",
    "BacklogSprintListEntity",
    "CompletedSprintListEntity",
    "EntityStore",
    "Entity",
    "EpicEntity",
    "ProjectEntity",
    "SprintEntity",
    "SprintListEntity",
    "TaskEntity",
    "UserEntity",
    "get_entity",
    "get_removed_target",
    "get_target",
]
