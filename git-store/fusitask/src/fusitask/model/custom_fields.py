"""The `## Fields` rows an entity does not model, checked against a field schema."""

from __future__ import annotations

from collections.abc import Collection, Iterable
from datetime import datetime

from .base_types import DocumentText
from .date_forms import resolve_changed_row, resolve_date
from .errors import ParseError
from .field_definition import FieldSchema
from .fields import Field, field_row


class CustomFields:
    """The rows of a `## Fields` section that its entity does not model, by name in written order."""

    schema: FieldSchema
    fields: dict[str, Field]

    def __init__(self, fields: Iterable[Field], modeled: Collection[str], schema: FieldSchema,
                 reference_time: datetime) -> None:
        """Keep the `fields` rows whose names are not in `modeled`, and the `schema` fields not in `modeled`.

        Each kept row needs a schema field, and a value of its type. A changed `date` or `datetime` row takes the
        canonical value of its date form, resolved from `reference_time`.

        Raises:
            ParseError - at a row, a field the schema lacks, a value of another type, or a date form that does not
                resolve
        """
        self.schema = {name: definition for name, definition in schema.items() if name not in modeled}
        self.fields = {}
        for field in fields:
            name = field.field_name.normalized
            if name in modeled:
                continue
            definition = self.schema.get(name)
            if definition is None:
                raise ParseError(field.original, f"a field the CONFIG schema declares, not {name}")
            if definition.field_type in ("date", "datetime"):
                with_time = definition.field_type == "datetime"
                field = resolve_changed_row(field, lambda value: resolve_date(value, reference_time, with_time=with_time))
            if field.field_value.normalized:
                field.parse_value(definition.check_value, field.field_value.normalized)
            self.fields[name] = field

    def rows(self) -> list[Field]:
        """Return the rows in order, for `FieldSection.set_fields`."""
        return list(self.fields.values())

    def apply_defaults(self) -> None:
        """Add a row for each schema field that has a `default` and no value."""
        for name, definition in self.schema.items():
            field = self.fields.get(name)
            if definition.default is not None and (field is None or not field.field_value.normalized):
                default = definition.default
                value = str(default).lower() if isinstance(default, bool) else str(default)
                self.fields[name] = Field(DocumentText.from_text(field_row(name, value)))

    def check_required(self, section: DocumentText) -> None:
        """Check that each required schema field has a value.

        Raises:
            ParseError - at `section`, a required field without a value
        """
        for name, definition in self.schema.items():
            field = self.fields.get(name)
            if definition.required and (field is None or not field.field_value.normalized):
                raise ParseError(section, f"a value for the required field {name}")

    def on_field_changed(self, old: Field | None, new: Field | None, has_history: bool) -> None:
        """On a committed card, check the change from `old` to `new` against the schema field's transitions.

        A row without a schema field or without a value on either side passes. The constructor checked the value.

        Raises:
            ParseError - at `new`, a transition the schema field rejects
        """
        definition = self.schema.get(new.field_name.normalized) if new is not None else None
        if new is None or definition is None or not new.field_value.normalized or not has_history:
            return
        previous = old.field_value.normalized if old is not None else ""
        if previous:
            new.parse_value(lambda current: definition.check_transition(previous, current), new.field_value.normalized)
