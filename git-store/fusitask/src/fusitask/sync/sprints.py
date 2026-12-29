"""Keep sprints, their project lists, and the tasks in them in agreement."""

from __future__ import annotations

from collections.abc import Sequence
from itertools import chain

from ..model.base_types import DocumentText, SprintStateValue
from ..model.entities import SprintEntity, SprintListEntity, TaskEntity, get_entity, get_removed_target, get_target
from ..model.entity_ids import SPRINT_LIST_FILENAMES, SprintListId
from ..model.errors import ParseError
from ..model.fields import Field, TaskStatusField
from ..model.links import InSprintTaskLink, SprintLink
from ..model.workflow import default_status
from .assignee import sync_task_assignee


# The heading of each list under "## Sprints" of a task and the sprint state it holds.
_SPRINT_HEADINGS = {"Backlog": SprintStateValue.OPEN, "Active": SprintStateValue.RUNNING,
                    "Completed": SprintStateValue.CLOSED}


def sync_task_status(task: TaskEntity, old: Field | None, new: Field | None, has_history: bool) -> None:
    """Apply a changed status row of `task`. An empty or absent row means the default status.

    Raises:
        ParseError - a value or transition the workflow rejects, or a disagreeing sprint row
    """
    default = default_status(task.workflow)
    previous = (old.field_value.normalized if old is not None else "") or default
    row = new if new is not None else old
    assert row is not None
    _change_status(task, previous if has_history else None,
                   (new.field_value.normalized if new is not None else "") or default, row.original)


def _change_status(task: TaskEntity, old: str | None, new: str, row: DocumentText) -> None:
    """Set the status of `task` to `new` and move its row to that group in each running sprint.

    `old` is the status `new` replaces, checked against the workflow transitions; None skips the check.

    Raises:
        ParseError - at `row`, a value or transition the workflow rejects; at a sprint row edited into another
            group
    """
    try:
        task.workflow.check_value(new)
        if old is not None:
            task.workflow.check_transition(old, new)
    except ValueError as error:
        raise ParseError(row, str(error)) from error
    task.field_status = TaskStatusField.from_status(new, task.workflow)
    for link in task.active_sprints:
        get_target(link).move_task_to_status(task.id, new)


def sync_task_sprints(task: TaskEntity, old: Sequence[SprintLink] | None, new: Sequence[SprintLink] | None,
                      heading: str) -> None:
    """Apply backlinks added to or removed from the list `heading` under `## Sprints` of `task` to the sprint cards.

    Raises:
        ParseError - a backlink in the wrong list, a membership change in a closed sprint, or a missing card
    """
    if heading not in _SPRINT_HEADINGS:
        return
    before = {link.label: link for link in old or ()}
    after = {link.label: link for link in new or ()}
    document = task.document
    # A sprint state change moves the backlink between the lists, which is not a membership edit.
    listed = {link.label for section in (document.active_sprint_section, document.backlog_sprint_section,
                                         document.completed_sprint_section) for link in section.parsed_links}
    for sprint_id in [*after, *before]:
        if sprint_id in after and sprint_id in before:
            continue
        added = after.get(sprint_id)
        if added is None and sprint_id in listed:
            continue
        sprint = get_target(added) if added is not None else get_removed_target(task.store, before[sprint_id])
        if sprint is None:
            continue
        state = SprintStateValue(sprint.field_state.state.normalized)
        if added is None:
            if state is SprintStateValue.CLOSED:
                raise ParseError(sprint.field_state.original, f"a sprint reopened before removing {task.id.id}")
            sprint.remove_task(task.id)
        elif state is not _SPRINT_HEADINGS[heading]:
            expected = next(name for name, value in _SPRINT_HEADINGS.items() if value is state)
            raise ParseError(added.original, f"the backlink under ### {expected}, the list for {state.value} sprints")
        elif state is SprintStateValue.RUNNING:
            sprint.move_task_to_status(task.id, task.field_status.status.normalized)
            _leave_backlog_sprints(task)
        elif not sprint.has_task(task.id):
            expected = ("a row under a status heading in the backlog sprint card, where you choose its position"
                        if state is SprintStateValue.OPEN else "a sprint reopened before adding a task")
            raise ParseError(added.original, expected)


def _leave_backlog_sprints(task: TaskEntity) -> None:
    """Remove the rows and backlinks of `task` from every backlog sprint, as it has joined an active sprint."""
    for link in task.backlog_sprints:
        get_target(link).remove_task(task.id)
    task.backlog_sprints = []


def sync_sprint_tasks(sprint: SprintEntity, old: Sequence[InSprintTaskLink] | None,
                      new: Sequence[InSprintTaskLink] | None, status: str) -> None:
    """Apply a changed `### <status>` group under `## Tasks` of `sprint` to its tasks.

    An added row joins the task to the sprint and sets its status to the group's; a running sprint takes it
    out of backlog sprints. A removed row leaves the sprint, or moves the task to the group it now appears
    in. A changed assignee marker reassigns the task. Removed, added, and reassigned rows apply in that order,
    each in row order.

    Raises:
        ParseError - a membership change in a closed sprint, a task in two groups, a status or transition the
            workflow rejects, or a disagreeing task
    """
    groups = {name: section.parsed_links for name, section in sprint.document.task_groups.items()}
    if status not in groups:
        return

    before = {link.label: link for link in old or ()}
    after = {link.label: link for link in new or ()}
    removed = [task_id for task_id in before if task_id not in after]
    added = [task_id for task_id in after if task_id not in before]
    reassigned = [
        task_id for task_id in after if task_id in before
        and before[task_id].field_assignee.field_value.normalized != after[task_id].field_assignee.field_value.normalized
    ]
    if not (removed or added or reassigned):
        return

    state = SprintStateValue(sprint.field_state.state.normalized)
    if state is SprintStateValue.CLOSED:
        if removed or added:
            raise ParseError(sprint.field_state.original, "a sprint reopened before changing its task membership or groups")
        return

    other_groups = {
        link.label: (group, link)
        for group, links in groups.items() if group != status
        for link in links
    }
    conflict = next((task_id for task_id in added if task_id in other_groups), None)
    if conflict is not None:
        raise ParseError(after[conflict].original,
                         f"a sprint task in only one status group (already in {other_groups[conflict][0]})")

    removed_tasks = {task_id: get_removed_target(sprint.store, before[task_id]) for task_id in removed}
    tasks = {task_id: get_target(after[task_id]) for task_id in [*added, *reassigned]}
    for task_id, task in removed_tasks.items():
        if task is None:
            continue
        if task_id in other_groups:
            group, link = other_groups[task_id]
            _change_status(task, task.field_status.status.normalized, group, link.original)
        else:
            # A hand-edited FIELD_STATE leaves the backlink in the previous state's list.
            for listed in SprintStateValue:
                task.remove_sprint(sprint.id, listed)
    for task_id in added:
        task = tasks[task_id]
        task.add_sprint(sprint.id, state)
        if state is SprintStateValue.RUNNING:
            _leave_backlog_sprints(task)
        current = task.field_status.status.normalized
        if current != status:
            _change_status(task, current, status, after[task_id].original)
    for task_id in reassigned:
        _reassign_task(tasks[task_id], before[task_id], after[task_id])


def _reassign_task(task: TaskEntity, old: InSprintTaskLink, new: InSprintTaskLink) -> None:
    """Assign `task` to the user of the sprint row `new`, which replaces the row `old`.

    Raises:
        ParseError - the task's assignee is neither row's, a missing profile, or a disagreeing sprint row
    """
    assignee = task.field_assignee.field_value.normalized
    if assignee not in (old.field_assignee.field_value.normalized, new.field_assignee.field_value.normalized):
        raise ParseError(new.field_assignee.original, f"an assignee change agreeing with task {task.id.id}")
    sync_task_assignee(task, old.field_assignee, new.field_assignee, True)


def sync_listed_sprints(sprint_list: SprintListEntity, old: Sequence[SprintLink] | None,
                        new: Sequence[SprintLink] | None) -> None:
    """Give each sprint added to `sprint_list` the list's state.

    Raises:
        ParseError - a sprint another list of the project holds, or a state change the sprint refuses
    """
    before = {link.label for link in old or ()}
    added = {link.label: link for link in new or () if link.label not in before}
    if not added:
        return

    for filename in SPRINT_LIST_FILENAMES:
        if filename == sprint_list.id.filename:
            continue
        list_id = SprintListId.from_path(sprint_list.id.path / filename)
        try:
            other = get_entity(sprint_list.store, list_id)
        except FileNotFoundError:
            continue
        conflict = next((link.label for link in other.sprints if link.label in added), None)
        if conflict is not None:
            raise ParseError(added[conflict].original, f"a sprint in only one project list (already in {filename})")

    sprints = [get_target(link) for link in added.values()]
    for sprint in sprints:
        _change_sprint_state(sprint, sprint_list.sprint_state)


def _change_sprint_state(sprint: SprintEntity, state: SprintStateValue) -> None:
    """Move `sprint` to `state` and its tasks' backlinks to the matching list, also when it already has `state`.

    Tasks of a running sprint leave backlog sprints.

    Raises:
        ParseError - a state `check_state_change()` refuses, a missing task card, or an invalid schedule
    """
    sprint.check_state_change(state)
    rows = {link.label: link for link in chain(*sprint.groups.values())}
    tasks = [get_target(link) for link in rows.values()]
    sprint.change_state(state)
    for task in tasks:
        for other in SprintStateValue:
            if other is not state:
                task.remove_sprint(sprint.id, other)
        task.add_sprint(sprint.id, state)
        if state is SprintStateValue.RUNNING:
            _leave_backlog_sprints(task)
