"""Section containing field rows."""

from __future__ import annotations

import logging
import re

from ..errors import ParseError
from ..fields import Field, field_table
from ..base.sections_base import Section


logger = logging.getLogger("fusitask.model.sections")
_HEADER = re.compile(r"\s*\|\s*Name\s*\|\s*Value\s*\|\s*", re.IGNORECASE)
_DELIMITER = re.compile(r"\s*\|\s*:?-+:?\s*\|\s*:?-+:?\s*\|\s*")


class FieldSection:

    """The `## Fields` section of a card: a `| Name | Value |` table with one `Field` per row."""

    section: Section
    parsed_fields: list[Field]

    def __init__(self, section: Section) -> None:
        """Parse each table row of `section`'s own text after the header and delimiter as a `Field`.

        Ignore blank lines. Register the fields on `section`.

        Raises:
            ParseError - a missing header or delimiter, or a malformed or repeated row
        """
        self.parsed_fields = []
        section.parsed_fields = self.parsed_fields
        self.section = section
        text = self.section.text
        rows = [text.slice(index, index + 1) for index, (_, line) in enumerate(text) if line.strip()]
        for row, pattern, expected in zip(rows, (_HEADER, _DELIMITER), ("| Name | Value |", "| --- | --- |")):
            if pattern.fullmatch(row.get_text()) is None:
                raise ParseError(row, instruction=f"Start the table under ## Fields with the line {expected}")
        for row in rows[2:]:
            field = Field(row)
            if field.field_name in (parsed.field_name for parsed in self.parsed_fields):
                raise ParseError(field.original, f"one {field.field_name.normalized} row")
            self.parsed_fields.append(field)
            if field.has_changes():
                logger.debug(
                    "Changed field in %s/%s at lines %s: %s",
                    field.original.path, field.original.filename,
                    field.original.changed_lines, field.normalized,
                )

    def present_fields(self) -> dict[str, Field]:
        """Return the parsed rows with a value by normalized name. An empty value counts as absent."""
        return {field.field_name.normalized: field for field in self.parsed_fields if field.field_value.normalized}

    def set_fields(self, fields: list[Field]) -> None:
        """Rewrite the section's table with `fields` in order, then the parsed rows whose names they do not include."""
        modeled = {field.field_name for field in fields}
        kept = [field for field in self.parsed_fields if field.field_name not in modeled]
        self.section.write_text(field_table(field.normalized for field in [*fields, *kept]))
