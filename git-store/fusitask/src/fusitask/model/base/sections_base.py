"""Base section and heading parsing for the version 2 model."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from ..base_types import DocumentText, EntityText
from ..fields import Field
from ..headings import HeadingGroups, heading_lines


@dataclass
class _Heading:
    """A heading in the text: its line index, level, written name, the structure key it fills, and section end."""

    index: int
    level: int
    header: str
    selector: str
    end: int = 0


def flatten_names(declaration: Mapping[str, object]) -> list[str]:
    """Return every section name in `declaration`, at any depth, with the names of its `HeadingGroups`."""
    names = list(declaration)
    for child in declaration.values():
        if isinstance(child, dict):
            names.extend(flatten_names(child))
        elif isinstance(child, HeadingGroups):
            names.extend(child.names)
    return names


def _find_heading_flat(
    input_str: DocumentText, structure: Mapping[str, object], from_level: int
) -> dict[str, list[_Heading]]:
    """Return the headings of `input_str` grouped by the `structure` key they fill, all at `from_level`.

    Headings named anywhere in the structure but not at this level stay inside the previous section. The first
    heading named nowhere fills `*`; at level 1 without one, an empty `Untitled` root does. Other headings named
    nowhere keep their own names. Missing declared sections are appended at the end, in declared order. Each heading
    ends where the next one starts.
    """
    document_headings: list[_Heading] = []
    for index, match in heading_lines(input_str, structure):
        name = (match[2] or "").strip()
        document_headings.append(_Heading(index, from_level, name, name))

    known_names = flatten_names(structure)
    unmatched_headings = [heading for heading in document_headings if heading.header not in known_names]
    known_sections: list[_Heading] = []
    unprocessed = set(structure.keys())
    if "*" in structure and unmatched_headings:
        first = unmatched_headings.pop(0)
        known_sections.append(_Heading(first.index, from_level, first.header, "*"))
        unprocessed.remove("*")
    elif from_level == 1 and "*" in structure:
        # A document without a title still has a root containing its prose and sections.
        known_sections.append(_Heading(-1, from_level, "Untitled", "*"))
        unprocessed.remove("*")

    for heading in document_headings:
        if heading.header != "*" and heading.header in structure:
            known_sections.append(heading)
            unprocessed.discard(heading.header)

    result = unmatched_headings
    result.extend(known_sections)
    result.sort(key=lambda heading: heading.index)

    # Missing sections follow the declared order.
    for name in structure:
        if name in unprocessed:
            result.append(_Heading(input_str.lines_count(), from_level, name, name))

    for index, heading in enumerate(result):
        heading.end = result[index + 1].index if index + 1 < len(result) else input_str.lines_count()

    grouped: dict[str, list[_Heading]] = {}
    for heading in result:
        grouped.setdefault(heading.selector, []).append(heading)
    return grouped


def extract_unknown_sections(
    input_str: DocumentText, structure: Mapping[str, object], from_level: int = 1,
) -> tuple[dict[str, Section], DocumentText]:
    """Cut out the headings that `structure` names nowhere, with their text, except the first when `*` is declared.

    Return the cut sections by name, merging repeated names, and the remaining text. Both keep source line numbers
    and change markers.
    """
    known_names = flatten_names(structure)
    headings: list[_Heading] = []
    for index, match in heading_lines(input_str, structure):
        name = (match[2] or "").strip()
        headings.append(_Heading(index, from_level, name, name))

    unknown_sections: dict[str, Section] = {}
    remaining = DocumentText.from_text("", input_str.path, input_str.filename)
    wildcard = "*" in structure
    start = 0
    for index, heading in enumerate(headings):
        if heading.header in known_names:
            continue
        if wildcard:
            wildcard = False
            continue

        end = headings[index + 1].index if index + 1 < len(headings) else input_str.lines_count()
        body = input_str.slice(heading.index + 1, end)
        if heading.header in unknown_sections:
            unknown_sections[heading.header].body.merge(body)
        else:
            unknown_sections[heading.header] = Section(
                heading.header, body, body, {}, from_level, [], heading=input_str.slice(heading.index, heading.index + 1),
            )
        remaining.merge(input_str.slice(start, heading.index))
        start = end

    remaining.merge(input_str.slice(start, input_str.lines_count()))
    return unknown_sections, remaining


def create_sections(
    input_str: DocumentText, structure: Mapping[str, object], from_level: int) -> dict[str, Section]:
    """Return the sections `structure` declares in `input_str` by name, built recursively at `from_level` and deeper.

    Merge repeated headings in source order, create empty sections for missing ones, and keep a heading named
    nowhere as a leaf. A `HeadingGroups` section gets a child for each heading in its text, then for each missing
    name. Mark every row under a renamed or added heading as changed, except under the title.
    """
    sections: dict[str, Section] = {}
    headings = _find_heading_flat(input_str, structure, from_level)
    for name, group in headings.items():
        child_structure = structure.get(name, "*")
        section_body = DocumentText.from_text("", input_str.path, input_str.filename)
        for heading in group:
            body = input_str.slice(heading.index + 1, heading.end)
            # Rows under a renamed or added heading are new, though Git marks only the heading line. Their old
            # versions come from history. A changed card title keeps its rows.
            if name != "*" and input_str.slice(heading.index, heading.index + 1).changed_lines:
                body.changed_lines = {number for number, _ in body}
            section_body.merge(body)
        section_text = section_body
        child_sections = {}
        if isinstance(child_structure, HeadingGroups):
            written = [(match[2] or "").strip() for _, match in heading_lines(section_body)]
            child_structure = dict.fromkeys([*written, *child_structure.names], "*")
        if isinstance(child_structure, dict):
            child_sections = create_sections(
                section_body,
                child_structure,
                from_level + 1,
            )
            first_heading = next(heading_lines(section_body, child_structure), None)
            if first_heading is not None:
                section_text = section_body.slice(0, first_heading[0])

        child_names = list(child_structure) if isinstance(child_structure, dict) else []
        has_source_heading = 0 <= group[0].index < input_str.lines_count()
        sections[name] = Section(
            group[0].header, section_body, section_text, child_sections, from_level, child_names,
            has_source_heading=has_source_heading,
            heading=input_str.slice(group[0].index, group[0].index + 1) if has_source_heading else None,
        )
    return sections


class Section:
    """A heading and its text: `body` has every line under it, `text` the lines before the first child heading.

    `sections` holds the children by name and `structure` their output order.
    """

    parsed_fields: list[Field] | None = None
    parsed_links: Sequence[EntityText] | None = None
    header: str
    heading: DocumentText | None
    sections: dict[str, Section]
    structure: list[str]
    body: DocumentText
    text: DocumentText
    level: int
    normalized:str

    def has_changes(self):
        """Return whether any line of `body` changed since `HEAD`."""
        return len(self.body.changed_lines) > 0

    def __init__(
        self, header: str, input_str: DocumentText, section_text: DocumentText, sections: dict[str, Section],
        level: int, structure: list[str], *, has_source_heading: bool = True, heading: DocumentText | None = None,
    ) -> None:
        """Keep the section's parts. `has_source_heading` is False for a section the text lacks.

        `heading` is the source heading line, None without one.
        """
        self.has_source_heading = has_source_heading
        self.heading = heading
        self.header = header
        self.body = input_str
        self.text = section_text
        self.sections = sections
        self.structure = structure
        self.level = level

    def normalize(self):
        """Render the heading at `level`, the own text, and the children in `structure` order into `normalized`."""
        self.normalized = ('#' * self.level) + ' ' + self.header + '\n'
        self.normalized += self.text.get_text()
        for name in self.structure:
            self.sections[name].normalize()
            self.normalized += self.sections[name].normalized

    def write_text(self, text:str):
        """Replace the section's own text with `text`, marked as changed, keeping its path and filename."""
        self.text = DocumentText.from_text(text, self.text.path, self.text.filename)
