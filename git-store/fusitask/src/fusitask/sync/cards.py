"""List new cards in their project, nest its epics, and show changed titles in the cards that link them."""

from __future__ import annotations

from itertools import chain

from ..model.base.links_base import relative_link_path, render_link
from ..model.base_types import DocumentText, SprintStateValue
from ..model.entities import EpicEntity, ProjectEntity, SprintEntity, TaskEntity, get_entity, get_target
from ..model.entity_ids import EpicId, ProjectId, SprintListId
from ..model.errors import ParseError
from ..model.links import SprintLink, TaskLink, TaskRelationshipLink
from ..model.links.epic_relationship_link import PARENT_ROLE
from .assignee import assignee_profile


_LIST_KINDS = {SprintStateValue.OPEN: "backlog", SprintStateValue.RUNNING: "active", SprintStateValue.CLOSED: "completed"}


def _owning_project(card: EpicEntity | TaskEntity) -> ProjectEntity | None:
    """Return the project that the ID of `card` names, or None without its card."""
    project_id = ProjectId(card.id.project_code)
    return get_entity(card.store, project_id) if card.store.resolve_file_path(project_id).is_file() else None


def add_task_to_project(task: TaskEntity) -> None:
    """List the new `task` in the project its ID names, if that project has a card."""
    project = _owning_project(task)
    if project is not None:
        project.add_card(task.id)


def add_epic_to_project(epic: EpicEntity) -> None:
    """List the new `epic` in the project its ID names, if that project has a card, and nest it and its children.

    Raises:
        ParseError - the same change nests one of these epics under a parent its card does not name
    """
    project = _owning_project(epic)
    if project is not None:
        project.add_card(epic.id)
    if any(link.how == PARENT_ROLE for link in epic.linked_epics):
        place_in_project(epic)
    # A child can belong to another project, so it moves even when this epic's project has no card.
    for link in epic.linked_epics:
        if link.how is None:
            place_in_project(get_target(link))


def place_in_project(epic: EpicEntity, old_parent: EpicId | None = None) -> None:
    """Nest the row of `epic` in its own project under the parent its card names, which replaces `old_parent`.

    Raises:
        ParseError - at the row, nested by the same change under another parent
    """
    project = _owning_project(epic)
    if project is None:
        return
    # A child moved between parents holds both rows until the old parent's card is compared. The new row is last.
    parents = [link.label for link in epic.linked_epics if link.how == PARENT_ROLE]
    parent = parents[-1] if parents else None
    row = project.epics.find(epic.id)
    if row is not None and row.parent is not None and row.parent not in (old_parent, *parents):
        above = project.epics.find(row.parent)
        if row.has_changes() or (above is not None and above.has_changes()):
            expected = f"a row nested under {parent.id}, its parent" if parent is not None else "a top-level row"
            raise ParseError(row.original, f"{expected} in the card of {epic.id.id}")
    project.epics.place(epic.id, parent)


def add_to_sprint_list(sprint: SprintEntity) -> None:
    """List a new `sprint` in its project's list for its state, unless one of the project's lists already has it."""
    project_id = ProjectId(sprint.id.project_code)
    lists = {kind: SprintListId.from_project(project_id, kind) for kind in _LIST_KINDS.values()}
    loaded = [get_entity(sprint.store, list_id) for list_id in lists.values()
              if sprint.store.resolve_file_path(list_id).is_file()]
    if any(link.label == sprint.id for sprint_list in loaded for link in sprint_list.sprints):
        return
    target_id = lists[_LIST_KINDS[SprintStateValue(sprint.field_state.state.normalized)]]
    target = next((sprint_list for sprint_list in loaded if sprint_list.id == target_id), None)
    if target is not None:
        row = f"- {render_link(sprint.id, relative_link_path(sprint.id, target.id.path))}"
        document = target.document
        target.sprints.append(SprintLink(DocumentText.from_text(row, document.path, document.filename), sprint.store))


def relist_sprint(sprint: SprintEntity) -> None:
    """Move the row of `sprint` to its project's list for its state, or add it there."""
    for state, kind in _LIST_KINDS.items():
        list_id = SprintListId.from_project(ProjectId(sprint.id.project_code), kind)
        if state.value != sprint.field_state.state.normalized and sprint.store.resolve_file_path(list_id).is_file():
            sprint_list = get_entity(sprint.store, list_id)
            sprint_list.sprints = [link for link in sprint_list.sprints if link.label != sprint.id]
    add_to_sprint_list(sprint)


def sync_task_title(task: TaskEntity) -> None:
    """Rewrite the rows of `task`, whose title changed, in epics, related tasks, sprints, and the profile."""
    # Task rows are rebuilt only when edited, so replace each row that shows this task's title.
    for epic_link in task.epics:
        epic = get_target(epic_link)
        epic.tasks = [TaskLink.from_task_id(task.id, epic) if row.label == task.id else row for row in epic.tasks]
    for task_link in task.depends_on:
        other = get_target(task_link)
        other.depends_on = [TaskRelationshipLink.from_task_id(task.id, other, row.how) if row.label == task.id else row
                            for row in other.depends_on]
    for sprint_link in chain(task.active_sprints, task.backlog_sprints, task.completed_sprints):
        get_target(sprint_link).retitle_task(task.id)
    profile = assignee_profile(task, task.field_assignee)
    if profile is not None:
        profile.tasks = [TaskLink.from_task_id(task.id, profile) if row.label == task.id else row
                         for row in profile.tasks]


def sync_epic_title(epic: EpicEntity) -> None:
    """Load the epics linked to `epic`, whose title changed, and its project, as their rows show it when written."""
    # These rows are rebuilt on every write, so loading the cards that hold them is enough.
    _owning_project(epic)
    for link in epic.linked_epics:
        get_target(link)


def sync_sprint_title(sprint: SprintEntity) -> None:
    """Load the project list and tasks of `sprint`, whose title changed, as their rows show it when written."""
    # Sprint links are rebuilt on every write, so loading the cards that hold them is enough.
    kind = _LIST_KINDS[SprintStateValue(sprint.field_state.state.normalized)]
    get_entity(sprint.store, SprintListId.from_project(ProjectId(sprint.id.project_code), kind))
    for link in chain(*sprint.groups.values()):
        get_target(link)
