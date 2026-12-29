"""Typed field rows from the version 2 document model.

Field extracts a row's members. Typed rows build on the extracted members.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
import re
from typing import ClassVar, TypeVar

from .base_types import (
    DateTime,
    DocumentText,
    Duration,
    EntityText,
    ProjectShortName,
    SprintState,
    SprintStateValue,
    TaskStatus,
)
from .entity_ids import EntityId, EpicId, ProjectId, SprintId, TaskId, UserId
from .errors import ParseError
from .field_definition import FieldDefinition


_FIELD_NAME_PATTERN = re.compile(r"FIELD_[A-Z][A-Z0-9_]*", re.IGNORECASE | re.ASCII)
# A backslash escapes a pipe inside a value, as in any Markdown table.
_FIELD_ROW_MATCHER = re.compile(r"[ \t]*\|(?P<name>[^|\r\n]*)\|(?P<value>(?:\\\||\\(?!\|)|[^|\\\r\n])*)\|[ \t]*")
T = TypeVar("T")
V = TypeVar("V")
TypedFieldT = TypeVar("TypedFieldT", bound="TypedField")
IdFieldT = TypeVar("IdFieldT", bound="IdField")


def field_row(name: str, value: str) -> str:
    """Return the table row `| name | value |` without a line ending, each `|` in `value` escaped."""
    cell = value.replace("|", "\\|")
    return f"| {name} | {cell} |" if cell else f"| {name} | |"


def field_table(rows: Iterable[str]) -> str:
    """Return the text of a `## Fields` section holding `rows`: the table between two blank lines."""
    return "\n" + "".join(f"{row}\n" for row in ("| Name | Value |", "| --- | --- |", *rows)) + "\n"


def _field_cell(input_str: DocumentText, cell: str) -> DocumentText:
    """Return the trimmed `name` or `value` cell of the table row `input_str`, with `\\|` read as `|`.

    The result keeps the row's line number and change markers.

    Raises:
        ParseError - several lines or not a `| NAME | value |` row
    """
    match = _FIELD_ROW_MATCHER.fullmatch(input_str.get_text().removesuffix("\n").removesuffix("\r"))
    if input_str.lines_count() > 1 or match is None:
        raise ParseError(input_str, "| FIELD_NAME | value |")
    line_number, _ = next(iter(input_str))
    return DocumentText(
        input_str.path, input_str.filename, [(line_number, match[cell].strip().replace("\\|", "|"))],
        input_str.changed_lines,
    )


class FieldName(EntityText):
    """The first cell of a field row."""

    # the name should start with FIELD_
    # normalized: FIELD_<NAME> - NAME - capital letters
    # readable: any case letters, no white spaces, only letters and digits

    def __init__(self, input_str: DocumentText) -> None:
        """Parse the name of the row `input_str`: check `FIELD_<NAME>` in any case, and uppercase it.

        Raises:
            ParseError - a malformed row or name
        """
        original = _field_cell(input_str, "name")
        name = original.get_text()
        if _FIELD_NAME_PATTERN.fullmatch(name) is None:
            raise ParseError(original, _FIELD_NAME_PATTERN.pattern)
        super().__init__(original, name.upper())


class FieldValue(EntityText):
    """The second cell of a field row."""

    # normalized = readable = the value can be any string without new line characters

    def __init__(self, input_str: DocumentText) -> None:
        """Parse the value of the row `input_str`. Empty text gives an empty value.

        Raises:
            ParseError - a malformed row
        """
        if input_str.get_text() == "":
            super().__init__(input_str, "")
            return
        original = _field_cell(input_str, "value")
        super().__init__(original, original.get_text())


class Field(EntityText):
    """Parse and normalize a single field row."""

    field_name: FieldName
    field_value: FieldValue

    #normalized - | FIELD_NAME | FIELD_VALUE |
    #readable - the same row with any cell padding and name case
    def __init__(self, input_str: DocumentText | Field) -> None:
        """Parse the row `input_str`, or copy a parsed `Field`. The normalized row is `| NAME | value |`.

        Raises:
            ParseError - a malformed row
        """
        if isinstance(input_str, Field):
            self.field_name = input_str.field_name
            self.field_value = input_str.field_value
            super().__init__(input_str.original, input_str.normalized)
            return

        #FieldName and FieldValue are supposed to get whole line and extract their parts from that
        self.field_name = FieldName(input_str)
        self.field_value = FieldValue(input_str)

        super().__init__(input_str, field_row(self.field_name.normalized, self.field_value.normalized))

    def parse_value(self, parse: Callable[[V], T], value: V) -> T:
        """Return parse(value), reporting a rejected value at this row."""
        try:
            return parse(value)
        except ParseError:
            raise
        except ValueError as error:
            raise ParseError(self.original, str(error)) from error


class TypedField(Field):
    """A field row with the fixed name `model_name`."""

    model_name: ClassVar[str]

    def __init__(self, input_str: DocumentText | Field) -> None:
        """Parse `input_str`, a row or a parsed `Field`, and require the name `model_name`.

        Raises:
            ParseError - a malformed row or another field name
        """
        super().__init__(input_str)
        if self.field_name.normalized != self.model_name:
            raise ParseError(self.original, self.model_name)

    @classmethod
    def from_value(cls: type[TypedFieldT], value: str) -> TypedFieldT:
        """Return the row `| model_name | value |`.

        Raises:
            ParseError - a value the field rejects
        """
        return cls(DocumentText.from_text(field_row(cls.model_name, value)))


class IdField(TypedField):
    """A FIELD_ID row holding an ID of `id_type`, which each subclass sets."""

    model_name = "FIELD_ID"
    # `EntityId` is abstract, so only a subclass can be created.
    id_type: ClassVar[type[EntityId]] = EntityId  # type: ignore[type-abstract]

    entity_id: EntityId

    def __init__(self, input_str: DocumentText | Field) -> None:
        """Parse `input_str` as a FIELD_ID row holding an ID of `id_type`.

        Raises:
            ParseError - another field name or an invalid ID
        """
        super().__init__(input_str)
        self.entity_id = self.parse_value(self.id_type, self.field_value.normalized)

    @classmethod
    def from_id(cls: type[IdFieldT], id: EntityId) -> IdFieldT:
        """Return the FIELD_ID row for `id`.

        Raises:
            ParseError - an ID of another entity type
        """
        return cls.from_value(id.id)


class TaskIdField(IdField):
    """The FIELD_ID row in a task."""

    id_type = TaskId


class EpicIdField(IdField):
    """The FIELD_ID row in an epic."""

    id_type = EpicId


class SprintIdField(IdField):
    """The FIELD_ID row in a sprint."""

    id_type = SprintId


class ProjectIdField(IdField):
    """The FIELD_ID row in a project."""

    id_type = ProjectId


class UserIdField(IdField):
    """A FIELD_ID row carrying a user profile identifier."""

    id_type = UserId

    @classmethod
    def from_id(cls: type[IdFieldT], id: EntityId) -> IdFieldT:
        """Return the FIELD_ID row for `id`, holding its filename stem."""
        return cls.from_value(id.filename.removesuffix(".md"))


class ProjectShortNameField(TypedField):

    """The FIELD_SHORTNAME row of a project."""

    model_name = "FIELD_SHORTNAME"

    project_short_name: ProjectShortName

    def __init__(self, input_str: DocumentText | Field) -> None:
        """Parse `input_str` as a FIELD_SHORTNAME row holding a project code.

        Raises:
            ParseError - another field name or an invalid code
        """
        super().__init__(input_str)
        self.project_short_name = self.parse_value(ProjectShortName, self.field_value.original)


class AssigneeField(TypedField):

    """A FIELD_ASSIGNEE row: a user ID, or None when empty."""

    model_name = "FIELD_ASSIGNEE"

    assignee: UserId | None

    def __init__(self, input_str: DocumentText | Field) -> None:
        """Parse `input_str` as a FIELD_ASSIGNEE row holding a user ID or nothing.

        Raises:
            ParseError - another field name or an invalid user ID
        """
        super().__init__(input_str)
        if len(self.field_value.normalized) > 0:
            self.assignee = self.parse_value(UserId, self.field_value.normalized)
        else:
            self.assignee = None

    @staticmethod
    def from_id(id: UserId | None):
        """Return the FIELD_ASSIGNEE row for `id`, empty for None."""
        text_id = "" if id is None else id.id
        return AssigneeField.from_value(text_id)


class TaskStatusField(TypedField):

    """The FIELD_STATUS row of a task."""

    model_name = "FIELD_STATUS"

    status: TaskStatus

    def __init__(self, input_str: DocumentText | Field, workflow: FieldDefinition) -> None:
        """Parse `input_str` as a FIELD_STATUS row holding one of the values of `workflow`.

        Raises:
            ParseError - another field name or value
        """
        super().__init__(input_str)
        self.status = self.parse_value(lambda value: TaskStatus(value, workflow.check_value), self.field_value.original)

    @staticmethod
    def from_status(status: str, workflow: FieldDefinition) -> TaskStatusField:
        """Return the FIELD_STATUS row for `status`, checked against the values of `workflow`.

        Use it instead of `from_value()`, which passes no workflow.

        Raises:
            ParseError - not a workflow value
        """
        return TaskStatusField(DocumentText.from_text(field_row(TaskStatusField.model_name, status)), workflow)


class SprintStateField(TypedField):

    """The FIELD_STATE row of a sprint."""

    model_name = "FIELD_STATE"

    state: SprintState

    def __init__(self, input_str: DocumentText | Field) -> None:
        """Parse `input_str` as a FIELD_STATE row holding a sprint state.

        Raises:
            ParseError - another field name or value
        """
        super().__init__(input_str)
        self.state = self.parse_value(SprintState, self.field_value.original)

    @staticmethod
    def from_state(state: SprintStateValue) -> SprintStateField:
        """Return the FIELD_STATE row for `state`."""
        return SprintStateField.from_value(state.value)


class SprintStartTimeField(TypedField):

    """The FIELD_START_TIME row of a sprint: a UTC date-time, or None when empty."""

    model_name = "FIELD_START_TIME"

    start_time: DateTime | None

    def __init__(self, input_str: DocumentText | Field) -> None:
        """Parse `input_str` as a FIELD_START_TIME row holding a UTC date-time or nothing.

        Raises:
            ParseError - another field name or an invalid date-time
        """
        super().__init__(input_str)
        value = self.field_value.normalized
        self.start_time = self.parse_value(DateTime, self.field_value.original) if value else None


class SprintEndTimeField(TypedField):

    """The FIELD_END_TIME row of a sprint: a UTC date-time, or None when empty."""

    model_name = "FIELD_END_TIME"

    end_time: DateTime | None

    def __init__(self, input_str: DocumentText | Field) -> None:
        """Parse `input_str` as a FIELD_END_TIME row holding a UTC date-time or nothing.

        Raises:
            ParseError - another field name or an invalid date-time
        """
        super().__init__(input_str)
        value = self.field_value.normalized
        self.end_time = self.parse_value(DateTime, self.field_value.original) if value else None


class SprintClosedAtField(TypedField):

    """The FIELD_CLOSED_AT row of a sprint: a UTC date-time, or None when empty."""

    model_name = "FIELD_CLOSED_AT"

    closed_at: DateTime | None

    def __init__(self, input_str: DocumentText | Field) -> None:
        """Parse `input_str` as a FIELD_CLOSED_AT row holding a UTC date-time or nothing.

        Raises:
            ParseError - another field name or an invalid date-time
        """
        super().__init__(input_str)
        value = self.field_value.normalized
        self.closed_at = self.parse_value(DateTime, self.field_value.original) if value else None


class SprintDurationField(TypedField):

    """The FIELD_DURATION row of a sprint: a duration, or None when empty."""

    model_name = "FIELD_DURATION"

    duration: Duration | None

    def __init__(self, input_str: DocumentText | Field) -> None:
        """Parse `input_str` as a FIELD_DURATION row holding a duration or nothing.

        Raises:
            ParseError - another field name or an invalid duration
        """
        super().__init__(input_str)
        value = self.field_value.normalized
        self.duration = self.parse_value(Duration, self.field_value.original) if value else None
