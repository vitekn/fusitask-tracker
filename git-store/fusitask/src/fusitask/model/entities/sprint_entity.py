"""Sprint entity, schedule, and grouped task links."""

from __future__ import annotations
from collections.abc import Callable

from ..._utc import format_utc_timestamp, split_utc_timestamp
from ..base_types import DocumentText, Duration, SprintStateValue
from ..date_forms import resolve_changed_row, resolve_date, resolve_period
from ..documents import SprintCard
from ..entity_ids import EntityId, SprintId, TaskId
from ..errors import ParseError
from ..field_definition import FieldDefinition
from ..fields import (
    AssigneeField,
    Field,
    IdField,
    SprintClosedAtField,
    SprintDurationField,
    SprintEndTimeField,
    SprintIdField,
    SprintStartTimeField,
    SprintStateField,
    field_row,
)
from ..links import InSprintTaskLink
from ..workflow import task_workflow
from ..base.entities_base import EntityStore, Entity, on_id_row_changed, read_id_row


class SprintEntity(Entity):
    """A sprint: its ID, state, and schedule rows, and its task rows by status group.

    `groups` holds the card's status groups in written order, then the missing workflow values.
    """

    id: SprintId
    document: SprintCard
    workflow: FieldDefinition
    field_id: SprintIdField
    field_state: SprintStateField
    field_start_time: SprintStartTimeField
    field_end_time: SprintEndTimeField
    field_closed_at: SprintClosedAtField
    field_duration: SprintDurationField
    groups: dict[str, list[InSprintTaskLink]]

    def __init__(self, id: EntityId, store: EntityStore) -> None:
        """Read the sprint card of `id`. A missing state is `OPEN`.

        Changed start and end rows accept date forms and a changed duration row period forms, resolved from the
        store's reference time. A missing ID row, or a `-0000` placeholder, comes from the filename; a draft
        without one must have the row.

        Raises:
            ValueError - bad path
            FileNotFoundError - no card file
            ParseError - a malformed row, link, or date or period form
        """
        self.workflow = task_workflow(store)
        card = SprintCard(id, store, self.workflow.values)
        super().__init__(id, card, store)
        fields = card.get_fields().present_fields()
        self.field_id = read_id_row(fields, card.get_fields().section.text, id, SprintIdField,
                                    "SPRINT-[SHORT_PROJECT_NAME]-0001")
        if SprintStateField.model_name in fields:
            self.field_state = SprintStateField(fields[SprintStateField.model_name])
        else:
            self.field_state = SprintStateField.from_state(SprintStateValue.OPEN)

        def schedule_row(name: str, resolve: Callable[[str], str] | None = None) -> Field | DocumentText:
            """Return the row, with a date or period form on a changed row replaced by its canonical value."""
            if name not in fields:
                return DocumentText.from_text(field_row(name, ""))
            return fields[name] if resolve is None else resolve_changed_row(fields[name], resolve)

        def resolve_time(value: str) -> str:
            """Return the canonical UTC date-time a date form names, from the store's reference time."""
            return resolve_date(value, store.reference_time, with_time=True)

        self.field_start_time = SprintStartTimeField(schedule_row(SprintStartTimeField.model_name, resolve_time))
        self.field_end_time = SprintEndTimeField(schedule_row(SprintEndTimeField.model_name, resolve_time))
        self.field_closed_at = SprintClosedAtField(schedule_row(SprintClosedAtField.model_name))
        start = self.field_start_time.start_time
        self.field_duration = SprintDurationField(schedule_row(
            SprintDurationField.model_name, lambda value: resolve_period(value, start.normalized if start else None),
        ))
        # Regrouping edits these lists in place; the parsed source lists stay as read for comparison.
        self.groups = {name: list(section.parsed_links) for name, section in card.task_groups.items()}

    def _find_task_link(self, id: TaskId) -> tuple[list[InSprintTaskLink], InSprintTaskLink] | None:
        """Return the group list holding the row of `id` and the row, or None."""
        for tasks in self.groups.values():
            for item in tasks:
                if item.label == id:
                    return (tasks, item)
        return None

    def has_task(self, task_id: TaskId) -> bool:
        """Return whether a row names `task_id`."""
        return self._find_task_link(task_id) is not None

    def remove_task(self, task_id: TaskId) -> None:
        """Remove the task's row, keeping the order of the other rows."""
        list_link = self._find_task_link(task_id)
        if list_link is not None:
            (tasks, link) = list_link
            tasks.remove(link)

    def move_task_to_status(self, task_id: TaskId, status: str) -> None:
        """In a running sprint, put the row of `task_id` under the `status` group, adding it if missing.

        Raises:
            ParseError - the row was edited into another group
        """
        if self.field_state.state.normalized != SprintStateValue.RUNNING.value:
            return
        target = self.groups[status]
        list_link = self._find_task_link(task_id)
        if list_link is None:
            target.append(InSprintTaskLink.from_task_id(task_id, self))
        else:
            (tasks, link) = list_link
            # An edited row already in its new group agrees with the task, e.g. after an earlier comparison moved it.
            if tasks is target:
                return
            if link.has_changes():
                raise ParseError(link.original, f"conflicts with the change in task {task_id.id}")
            tasks.remove(link)
            # Write the moved row in canonical form so a later comparison finds nothing left to rewrite.
            target.append(InSprintTaskLink.from_task_id(task_id, self, link.field_assignee))

    def retitle_task(self, task_id: TaskId) -> None:
        """Rewrite the task's row with its current title, keeping the row's place and assignee marker."""
        list_link = self._find_task_link(task_id)
        if list_link is not None:
            (tasks, link) = list_link
            tasks[tasks.index(link)] = InSprintTaskLink.from_task_id(task_id, self, link.field_assignee)

    def change_task_assignee(self, task_id: TaskId, assignee: AssigneeField, previous: str) -> None:
        """Set the assignee marker of the row of `task_id` to `assignee`. `previous` is the task's former assignee.

        Raises:
            ParseError - the row was edited to another assignee
        """
        list_link = self._find_task_link(task_id)
        if list_link is not None:
            (_, link) = list_link
            current = link.field_assignee.field_value.normalized
            if current == assignee.field_value.normalized:
                return
            if current != previous and link.has_changes():
                raise ParseError(link.original, f"conflicts with the assignee change in task {task_id.id}")
            link.field_assignee = assignee

    def check_state_change(self, state: SprintStateValue) -> None:
        """Check that the sprint can move to `state`.

        Raises:
            ParseError - a closed sprint, or one with a closure time, moved to the backlog
        """
        # A hand-edited FIELD_STATE hides that the sprint was closed, but its closure time remains.
        if state is SprintStateValue.OPEN and (self.field_state.state.normalized == SprintStateValue.CLOSED.value
                                               or self.field_closed_at.closed_at is not None):
            raise ParseError(self.field_state.original, "a completed sprint reopened through the active list")

    def change_state(self, state: SprintStateValue) -> None:
        """Set the state to `state`, which `check_state_change()` accepts.

        Activation fills the schedule and closure records it, keeping an existing closure time of a closed sprint.

        Raises:
            ParseError - an invalid schedule
        """
        previous = SprintStateValue(self.field_state.state.normalized)
        if state is SprintStateValue.RUNNING:
            self._activate()
        elif state is SprintStateValue.CLOSED and (state is not previous or self.field_closed_at.closed_at is None):
            self._close()
        self.field_state = SprintStateField.from_state(state)

    def _activate(self) -> None:
        """Fill a missing start with the reference time and a missing length with `P14D`; clear the closure time."""
        end = self.field_end_time.end_time
        duration = self.field_duration.duration
        if (duration is not None and duration.as_seconds() == 0
                and self.field_state.state.normalized == SprintStateValue.CLOSED.value):
            self.field_end_time = SprintEndTimeField.from_value("")
            end = duration = None
        if self.field_start_time.start_time is None and (end is None or duration is None):
            now = self.store.reference_time.isoformat().replace("+00:00", "Z")
            self.field_start_time = SprintStartTimeField.from_value(now)
        if end is None and duration is None:
            self.field_duration = SprintDurationField.from_value("P14D")
        self.field_start_time, self.field_end_time, self.field_duration = self._resolved_schedule()
        if self.field_closed_at.closed_at is not None:
            self.field_closed_at = SprintClosedAtField.from_value("")

    def _close(self) -> None:
        """Set the closure time and the end to the reference time, and derive the duration from the start."""
        start = self.field_start_time.start_time
        now = self.store.reference_time.isoformat().replace("+00:00", "Z")
        now_seconds, _ = split_utc_timestamp(now)
        start_seconds, fraction = split_utc_timestamp(start.normalized) if start is not None else (now_seconds, "")
        # A whole-second duration requires the end to have the same fractional part as the start.
        end_seconds = now_seconds - bool(fraction.rstrip(".0"))
        if start is None or start_seconds > end_seconds:
            self.field_start_time = SprintStartTimeField.from_value(now)
            start_seconds = end_seconds = now_seconds
            fraction = ""

        end = format_utc_timestamp(end_seconds, fraction)
        duration = Duration.format_seconds(end_seconds - start_seconds)
        self.field_closed_at = SprintClosedAtField.from_value(now)
        self.field_end_time = SprintEndTimeField.from_value(end)
        self.field_duration = SprintDurationField.from_value(duration)

    def _resolved_schedule(self) -> tuple[SprintStartTimeField, SprintEndTimeField, SprintDurationField]:
        """Return the start, end, and duration rows, the missing one filled from the other two.

        A backlog or closed sprint may leave all three empty.

        Raises:
            ParseError - at `## Fields`, fewer than two values, a non-positive duration, or values that
                disagree
        """
        start_field, end_field, duration_field = self.field_start_time, self.field_end_time, self.field_duration
        start = start_field.start_time
        end = end_field.end_time
        duration = duration_field.duration
        state = self.field_state.state.normalized
        if (
            start is None and end is None and duration is None
            and state != SprintStateValue.RUNNING.value
        ):
            return start_field, end_field, duration_field
        source = self.document.get_fields().section.text
        minimum_duration = 0 if state == SprintStateValue.CLOSED.value else 1
        try:
            if duration is not None and duration.as_seconds() < minimum_duration:
                raise ValueError("FIELD_DURATION must be positive for a backlog or active sprint")
            if start is not None and end is not None:
                start_seconds, start_fraction = split_utc_timestamp(start.normalized)
                end_seconds, end_fraction = split_utc_timestamp(end.normalized)
                seconds = end_seconds - start_seconds
                if seconds < minimum_duration or start_fraction.rstrip(".0") != end_fraction.rstrip(".0"):
                    raise ValueError("FIELD_END_TIME must equal FIELD_START_TIME plus a valid whole-second duration")
                if duration is None:
                    value = Duration.format_seconds(seconds)
                    duration_field = SprintDurationField.from_value(value)
                elif duration.as_seconds() != seconds:
                    raise ValueError("FIELD_END_TIME must equal FIELD_START_TIME plus FIELD_DURATION")
            elif start is not None and duration is not None:
                seconds, fraction = split_utc_timestamp(start.normalized)
                value = format_utc_timestamp(seconds + duration.as_seconds(), fraction)
                end_field = SprintEndTimeField.from_value(value)
            elif end is not None and duration is not None:
                seconds, fraction = split_utc_timestamp(end.normalized)
                value = format_utc_timestamp(seconds - duration.as_seconds(), fraction)
                start_field = SprintStartTimeField.from_value(value)
            else:
                raise ValueError("at least two of FIELD_START_TIME, FIELD_END_TIME and FIELD_DURATION")
        except (ValueError, OverflowError) as error:
            raise ParseError(source, str(error)) from error
        return start_field, end_field, duration_field

    def check(self) -> None:
        """Check the schedule, the closure time, and, unless the sprint is closed, that each status group is a workflow value.

        Raises:
            ParseError - at `## Fields`, a schedule `_resolved_schedule()` rejects; at its row, an impossible closure
                time; at its heading, a group that is not a workflow value
        """
        self._resolved_schedule()
        closed_at = self.field_closed_at.closed_at
        if closed_at is not None:
            try:
                split_utc_timestamp(closed_at.normalized)
            except ValueError as error:
                raise ParseError(self.field_closed_at.original, str(error)) from error
        if self.field_state.state.normalized == SprintStateValue.CLOSED.value:
            return
        for name, section in self.document.task_groups.items():
            if name not in self.workflow.values and section.section.heading is not None:
                raise ParseError(section.section.heading,
                                 f"a status group named after a workflow value: {', '.join(self.workflow.values)}")

    def normalize(self) -> None:
        """Fill the schedule, rebuild the task groups and the `## Fields` rows, and render the card.

        A running sprint writes its groups in its project's `project_sprint_order()`, then the other groups. A
        backlog sprint writes them in `groups` order. A completed sprint writes only the groups its card has.

        Raises:
            ParseError - at `## Fields`, a schedule `_resolved_schedule()` rejects
            ValueError - a running sprint's broken project `config.md`
            OSError - that `config.md` cannot be read
        """
        self.field_start_time, self.field_end_time, self.field_duration = self._resolved_schedule()
        for name, tasks in self.groups.items():
            task_section = self.document.task_groups[name]
            task_section.clear()
            for task in tasks:
                task_section.append(task)
        state = SprintStateValue(self.field_state.state.normalized)
        if state is SprintStateValue.RUNNING:
            order = list(dict.fromkeys([*self.store.project_sprint_order(self.id.project_code), *self.groups]))
        elif state is SprintStateValue.CLOSED:
            # A group with rows stays even without a heading, so no row is dropped.
            order = [name for name, tasks in self.groups.items()
                     if tasks or self.document.task_groups[name].section.heading is not None]
        else:
            order = list(self.groups)
        self.document.tasks_section.structure = order

        self.document.get_fields().set_fields([
            self.field_id,
            self.field_state,
            self.field_start_time,
            self.field_duration,
            self.field_end_time,
            self.field_closed_at,
        ])
        self.document.normalize()

    def write(self) -> None:
        """Check, render, and write the sprint's card.

        Raises:
            ParseError - a problem `check()` or `normalize()` reports
            ValueError - a running sprint's broken project `config.md`
            OSError - that `config.md` cannot be read
        """
        self.check()
        self.normalize()
        self.document.write()

    field_handlers = {IdField.model_name: on_id_row_changed}
