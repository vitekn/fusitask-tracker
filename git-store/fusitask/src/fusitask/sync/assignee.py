"""Write a changed assignee to the user profiles and sprint rows that show it."""

from __future__ import annotations

from collections.abc import Callable
from itertools import chain

from ..model.entities import Entity, EpicEntity, TaskEntity, UserEntity, get_entity, get_target
from ..model.entity_ids import EpicId, TaskId
from ..model.errors import ParseError
from ..model.fields import AssigneeField, Field
from ..model.links import EpicLink, TaskLink


def assignee_profile(entity: Entity, field: AssigneeField) -> UserEntity | None:
    """Return the profile of the user `field` assigns, loaded through the store of `entity`, or None when unassigned.

    Raises:
        ParseError - at `field`, no profile with that exact filename
    """
    user = field.assignee
    if user is None:
        return None
    try:
        profile = get_entity(entity.store, user)
    except FileNotFoundError as error:
        raise ParseError(field.original, f"an existing user profile all_users/{user.filename}") from error
    if profile.id.filename != user.filename:
        raise ParseError(field.original, f"an existing user profile all_users/{user.filename}")
    return profile


def _sync_entity_link_in_user_card(
    entity: Entity,
    old: Field | None,
    new: Field | None,
    add_link: Callable[[UserEntity], list[EpicLink] | list[TaskLink]],
) -> AssigneeField:
    """Move the link to `entity` from the profile `old` assigns to the one `new` assigns. Return the new assignee row.

    `add_link(profile)` returns the profile's list with the link added; a profile that already lists it is left
    alone.

    Raises:
        TypeError - `entity` is not an epic or task
        ParseError - an invalid user ID or a missing profile
    """
    match entity.id:
        case EpicId():
            link_list = "epics"
        case TaskId():
            link_list = "tasks"
        case _:
            raise TypeError(f"Unsupported assignee link entity type {type(entity).__name__}")

    before = AssigneeField(old) if old is not None else AssigneeField.from_id(None)
    after = AssigneeField(new) if new is not None else AssigneeField.from_id(None)
    old_user = assignee_profile(entity, before)
    new_user = assignee_profile(entity, after)

    if old_user is not None and old_user is not new_user:
        links = [link for link in getattr(old_user, link_list) if link.label != entity.id]
        setattr(old_user, link_list, links)
    if new_user is not None and all(link.label != entity.id for link in getattr(new_user, link_list)):
        setattr(new_user, link_list, add_link(new_user))
    return after


def sync_epic_assignee(epic: EpicEntity, old: Field | None, new: Field | None, has_history: bool) -> None:
    """Assign `epic` to the user `new` names and move its link from the profile `old` names.

    Raises:
        ParseError - a missing profile
    """
    epic.field_assignee = _sync_entity_link_in_user_card(
        epic, old, new,
        lambda user: [*user.epics, EpicLink.from_epic_id(epic.id, user)],
    )


def sync_task_assignee(task: TaskEntity, old: Field | None, new: Field | None, has_history: bool) -> None:
    """Assign `task` to the user `new` names: move its link between the profiles and update its sprint rows.

    Raises:
        ParseError - a missing profile or a disagreeing sprint row
    """
    task.field_assignee = _sync_entity_link_in_user_card(
        task, old, new,
        lambda user: [*user.tasks, TaskLink.from_task_id(task.id, user)],
    )
    previous = old.field_value.normalized if old is not None else ""
    for sprint_link in chain(task.active_sprints, task.backlog_sprints, task.completed_sprints):
        get_target(sprint_link).change_task_assignee(task.id, task.field_assignee, previous)
