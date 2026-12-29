"""Write the other end of changed task and epic links."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from functools import partial
from typing import TypeVar

from ..model.base.entities_base import link_source_rows, logger
from ..model.entities import EpicEntity, ProjectEntity, TaskEntity, get_entity, get_removed_target, get_target
from ..model.entity_ids import EntityId, EpicId, TaskId
from ..model.errors import ParseError
from ..model.links import (
    EntityLink, EpicLink, EpicRelationshipLink, EpicTreeLink, TaskLink, TaskRelation, TaskRelationshipLink,
)
from ..model.links.epic_relationship_link import PARENT_ROLE
from .cards import place_in_project


LinkT = TypeVar("LinkT", TaskRelationshipLink, EpicRelationshipLink)
RoleT = TypeVar("RoleT")


def sync_task_epics(task: TaskEntity, old: Sequence[EpicLink] | None, new: Sequence[EpicLink] | None) -> None:
    """Add `task` to each epic added to its `## Epics` and remove it from each removed one.

    Raises:
        ParseError - an added epic's card is missing
    """
    before = {link.label: link for link in old or ()}
    after = {link.label: link for link in new or ()}
    epics = [get_target(after[epic_id]) if epic_id in after else get_removed_target(task.store, before[epic_id])
             for epic_id in [*after, *before] if (epic_id in after) != (epic_id in before)]
    for epic in epics:
        if epic is None:
            continue
        if epic.id in after:
            epic.add_task(task.id)
        else:
            epic.remove_task(task.id)


def sync_epic_tasks(epic: EpicEntity, old: Sequence[TaskLink] | None, new: Sequence[TaskLink] | None) -> None:
    """Add `epic` to each task added to its `## Tasks` and remove it from each removed one.

    Raises:
        ParseError - an added task's card is missing
    """
    before = {link.label: link for link in old or ()}
    after = {link.label: link for link in new or ()}
    tasks = [get_target(after[task_id]) if task_id in after else get_removed_target(epic.store, before[task_id])
             for task_id in [*after, *before] if (task_id in after) != (task_id in before)]
    for task in tasks:
        if task is None:
            continue
        if task.id not in after:
            task.remove_epic(epic.id)
        else:
            task.add_epic(epic.id)


def sync_linked_tasks(task: TaskEntity, old: Sequence[TaskRelationshipLink] | None,
                      new: Sequence[TaskRelationshipLink] | None) -> None:
    """Write the reciprocal row in each task whose link under `## Depends on` of `task` was added, removed, or given
    another role.

    Raises:
        ParseError - a link to itself other than a prerequisite, an edited reciprocal row that disagrees, a missing
            reciprocal row, or a missing card
    """
    updates = []
    for link, old_link, new_link in _changed_links(old, new):
        if link.label == task.id:
            if new_link is not None and new_link.how not in TaskRelation.block:
                raise ParseError(new_link.original, "a link to a different task")
            continue
        target = get_target(link) if new_link is not None else get_removed_target(task.store, link)
        if target is None:
            continue
        rows = _reciprocal_rows(
            task.id, old_link, new_link, target.document.depends_on_section.parsed_links, target.depends_on,
            lambda row: TaskRelation.inverse_role(row.how), partial(TaskRelationshipLink.from_task_id, task.id, target),
        )
        if rows is not None:
            updates.append((target, rows))
    for target, rows in updates:
        target.depends_on = rows


def sync_linked_epics(epic: EpicEntity, old: Sequence[EpicRelationshipLink] | None,
                      new: Sequence[EpicRelationshipLink] | None) -> None:
    """Log the changed `## Linked epics` relationships of `epic` and write the reciprocal row in each linked epic.

    A new child or parent is checked for a second parent and a cycle. Each epic whose parent changed moves in its
    project's epic tree.

    Raises:
        ParseError - a link to itself, an edited reciprocal row that disagrees, a missing reciprocal row, a second
            parent, a cycle, a missing card, or a project row nested under another parent by the same change
    """
    old_links = {(link.label.id, link.how or "child") for link in old or ()}
    new_links = {(link.label.id, link.how or "child") for link in new or ()}
    if old_links != new_links:
        logger.info("epic_links_changed entity=%s removed=%r added=%r",
                    epic.id.id, sorted(old_links - new_links), sorted(new_links - old_links))
    updates = []
    children = []
    for link, old_link, new_link in _changed_links(old, new):
        if link.label == epic.id:
            if new_link is not None:
                raise ParseError(new_link.original, "a link to a different epic")
            continue
        target = get_target(link) if new_link is not None else get_removed_target(epic.store, link)
        if target is None:
            continue
        rows = _reciprocal_rows(
            epic.id, old_link, new_link, target.document.epic_section.parsed_links, target.linked_epics,
            EpicRelationshipLink.inverse_role, partial(EpicRelationshipLink.from_epic_id, epic.id, target),
        )
        if rows is None:
            continue
        # A bare row lists a child, and a "has parent" row names the parent.
        if new_link is not None and new_link.how is None:
            _check_new_parent(epic, target, new_link)
        elif new_link is not None and new_link.how == PARENT_ROLE:
            _check_new_parent(target, epic, new_link)
        updates.append((target, rows))
        # A child whose own parent row was edited moves when its card is compared, which knows its old parent.
        edited = any(row.label == epic.id and row.has_changes() for row in target.document.epic_section.parsed_links)
        if not edited and any(side is not None and side.how is None for side in (old_link, new_link)):
            children.append(target)
    for target, rows in updates:
        target.linked_epics = rows
    for child in children:
        place_in_project(child, epic.id)
    old_parents, new_parents = ([link.label for link in links or () if link.how == PARENT_ROLE] for links in (old, new))
    if old_parents != new_parents:
        place_in_project(epic, old_parents[-1] if old_parents else None)


def sync_project_epics(project: ProjectEntity, old: Sequence[EpicTreeLink] | None,
                       new: Sequence[EpicTreeLink] | None) -> None:
    """Give each epic of `project` whose row moved under another epic, or to the top level, that parent or none.

    Write both ends under `## Linked epics`. An epic at the top level keeps a parent the project does not list.

    Raises:
        ParseError - at the row, a card that names a parent other than the old or the new one, another link between
            the epic and its new parent, a cycle, or a missing card
    """
    old_parents = {link.label: link.parent for link in old or ()}
    rows = {link.label: link for link in new or ()}
    changes = []
    for epic_id, row in rows.items():
        old_parent = old_parents.get(epic_id)
        if epic_id.project_code != project.id.project_code or row.parent == old_parent:
            continue
        epic = get_target(row)
        named = next((link for link in epic.linked_epics if link.how == PARENT_ROLE), None)
        current = named.label if named is not None else None
        if current == row.parent or (row.parent is None and current not in rows):
            continue
        if current is not None and current != old_parent:
            raise ParseError(row.original, f"a row nested under {current.id}, its parent in the card of {epic_id.id}")
        changes.append((row, epic, named))

    # Remove every old link before adding the new ones, so a parent and its child can swap places.
    for row, epic, named in changes:
        parent = get_removed_target(project.store, named) if named is not None else None
        if parent is not None:
            parent.linked_epics = [link for link in parent.linked_epics
                                   if link.label != epic.id or link.how is not None]
        links = epic.linked_epics
        index = links.index(named) if named is not None else len(links)
        added = [EpicRelationshipLink.from_epic_id(row.parent, epic, PARENT_ROLE)] if row.parent is not None else []
        epic.linked_epics = [*links[:index], *added, *links[index + 1:]]
    for row, epic, _ in changes:
        if row.parent is None:
            continue
        parent = get_target(rows[row.parent])
        if any(link.label == parent.id and link.how != PARENT_ROLE for link in epic.linked_epics) or any(
                link.label == epic.id and link.how is not None for link in parent.linked_epics):
            raise ParseError(row.original, f"a parent without another link to {epic.id.id} under ## Linked epics")
        _check_new_parent(parent, epic, row)
        if all(link.label != epic.id for link in parent.linked_epics):
            parent.linked_epics = [*parent.linked_epics, EpicRelationshipLink.from_epic_id(epic.id, parent)]


def _changed_links(old: Sequence[LinkT] | None,
                   new: Sequence[LinkT] | None) -> Iterator[tuple[LinkT, LinkT | None, LinkT | None]]:
    """Yield the links to each target whose `link_source_rows()` differ between `old` and `new`, targets in `new` first.

    Yield the new link, or the old one when it was removed, then the old and the new link, None for an absent one.
    """
    before: dict[EntityId, LinkT] = {link.label: link for link in old or ()}
    after: dict[EntityId, LinkT] = {link.label: link for link in new or ()}
    links = {**before, **after}
    for target_id in dict.fromkeys([*after, *before]):
        old_link = before.get(target_id)
        new_link = after.get(target_id)
        if old_link is None or new_link is None or link_source_rows([old_link]) != link_source_rows([new_link]):
            yield links[target_id], old_link, new_link


def _reciprocal_rows(source_id: EntityId, old_link: LinkT | None, new_link: LinkT | None, written: list[LinkT],
                     rows: list[LinkT], inverse_role: Callable[[LinkT], RoleT],
                     make_backlink: Callable[[RoleT], LinkT]) -> list[LinkT] | None:
    """Return the target's `rows` after the link to it from `source_id` changed from `old_link` to `new_link`.

    The target's row for `source_id` gets the role `inverse_role(new_link)`: `make_backlink(role)` replaces a row with
    another role or is appended. Without `new_link` the row is removed. Return None when the link kept its role.
    `written` holds the rows as they are in the target's file.

    Raises:
        ParseError - an edited row in `written` that disagrees, or none there for a link that was only edited
    """
    kind = "task" if isinstance(source_id, TaskId) else "epic"
    role = inverse_role(new_link) if new_link is not None else None
    # Check the on-disk row so an update made by this comparison is not treated as a user edit.
    reciprocal = next((link for link in written if link.label == source_id), None)
    # An edited reciprocal row with the inverse role agrees, e.g. after an earlier comparison wrote it.
    if reciprocal is not None and reciprocal.has_changes() and (new_link is None or reciprocal.how != role):
        raise ParseError(reciprocal.original, f"a change on only one side of the {kind} link to {source_id.id}")
    if new_link is None:
        return [link for link in rows if link.label != source_id]
    if old_link is not None:
        if reciprocal is None:
            raise ParseError(new_link.original, f"an existing reciprocal {kind} link in {new_link.label.id}")
        if old_link.how == new_link.how:
            return None
    existing = next((link for link in rows if link.label == source_id), None)
    if existing is not None and existing.how == role:
        return rows
    backlink = make_backlink(inverse_role(new_link))
    if existing is None:
        return rows + [backlink]
    return [backlink if link is existing else link for link in rows]


def _parent_ids(epic: EpicEntity) -> list[EpicId]:
    """Return the parents that the epic's "has parent" rows name, as handlers have set them."""
    return [link.label for link in epic.linked_epics if link.how == PARENT_ROLE]


def _check_new_parent(parent: EpicEntity, child: EpicEntity, row: EntityLink) -> None:
    """Report at the row that adds the parent when the child keeps another parent or the link closes a cycle.

    A competing parent is one whose linked epics still list the child, so moving a child between parents in one
    change passes whichever parent is compared first.
    """
    store = parent.store
    for other_id in _parent_ids(child):
        if other_id == parent.id:
            continue
        try:
            other = get_entity(store, other_id)
        except FileNotFoundError:
            continue
        if any(link.label == child.id and link.how is None for link in other.linked_epics):
            raise ParseError(row.original, f"one parent for {child.id.id}, which {other_id.id} still lists as its child")
    visited: set[EpicId] = set()
    pending = [parent.id]
    while pending:
        epic_id = pending.pop()
        if epic_id == child.id:
            raise ParseError(row.original, f"an epic tree without a cycle, but {child.id.id} is above {parent.id.id}")
        if epic_id in visited:
            continue
        visited.add(epic_id)
        try:
            pending.extend(_parent_ids(get_entity(store, epic_id)))
        except FileNotFoundError:
            continue
