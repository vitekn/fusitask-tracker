"""Typed field definitions: the rules a field value and its changes follow."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
import re
from typing import Literal, get_args

from .._utc import split_utc_timestamp
from .base_types import DateTime, DocumentText

FieldType = Literal["string", "integer", "boolean", "date", "datetime", "enum"]
FieldDefault = str | int | bool
FIELD_TYPES = frozenset(get_args(FieldType))
_INTEGER = re.compile(r"-?(?:0|[1-9][0-9]*)")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_INVALID_FIELD_TEXT_CHAR = re.compile(r"[\r\n\ud800-\udfff]")


@dataclass(frozen=True)
class FieldDefinition:
    """A typed field: its requiredness, creation default, and, for an enum, ordered values and transitions."""

    field_type: FieldType
    required: bool
    default: FieldDefault | None = None
    values: tuple[str, ...] = ()
    transitions: Mapping[str, tuple[str, ...]] | None = None

    def check_value(self, value: str) -> None:
        """Check that the card text `value` has this type and, for an enum, is one of `values`.

        Raises:
            ValueError - another value, listing an enum's `values`
        """
        if not matches_type(value, self.field_type, self.values):
            expected = (f"one of the declared values: {', '.join(self.values)}" if self.field_type == "enum"
                        else f"a {self.field_type} value")
            raise ValueError(f"{value!r} is not {expected}")

    def check_transition(self, old: str, new: str) -> None:
        """Check that `transitions` let `old` become `new`. An unchanged value or no `transitions` passes.

        Raises:
            ValueError - a transition `transitions` does not list, naming both values
        """
        if old != new and self.transitions is not None and new not in self.transitions.get(old, ()):
            raise ValueError(f"a transition the workflow allows, not {old!r} to {new!r}")


FieldSchema = Mapping[str, FieldDefinition]


def matches_type(value: str, kind: FieldType, values: tuple[str, ...]) -> bool:
    """Return whether the card text `value` is a value of type `kind`, one of `values` for an enum."""
    if kind == "string":
        return _INVALID_FIELD_TEXT_CHAR.search(value) is None
    if kind == "integer":
        return _INTEGER.fullmatch(value) is not None
    if kind == "boolean":
        return value in {"true", "false"}
    if kind == "enum":
        return value in values
    try:
        if kind == "datetime":
            DateTime(DocumentText.from_text(value))
            split_utc_timestamp(value)
        elif not _DATE.fullmatch(value):
            return False
        else:
            date.fromisoformat(value)
    except ValueError:
        return False
    return True
