"""Find the headings and fenced code blocks of a Markdown text."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
import re

from .base_types import DocumentText


_HEADING = re.compile(r"(#+)(?:[ \t]+(.*))?")
_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})")
# A section declared with this value keeps every deeper heading as its own text, such as a comment record.
TEXT_WITH_HEADINGS = "**"


@dataclass(frozen=True)
class HeadingGroups:
    """Declares a section whose child headings come from the text, such as a sprint's status groups.

    Its children are the headings one level below it, in written order, then the missing `names`.
    """

    names: tuple[str, ...]


def fenced_blocks(text: DocumentText) -> Iterator[tuple[int, int, str]]:
    """Yield the opening fence index, closing fence index, and stripped info string of each code block in `text`.

    An unclosed block runs to the end, and its closing index is the number of lines.
    """
    fence, opening, info = "", 0, ""
    for index, (_, line) in enumerate(text):
        marker = _FENCE.match(line)
        if marker is None:
            continue
        run, rest = marker[1], line[marker.end():].strip()
        if not fence:
            # A backtick in the info string makes the line inline code, not a fence.
            if run[0] == "~" or "`" not in rest:
                fence, opening, info = run, index, rest
        elif run[0] == fence[0] and len(run) >= len(fence) and not rest:
            # A closing fence repeats the opening character at least as many times, with nothing after it.
            fence = ""
            yield opening, index, info
    if fence:
        yield opening, text.lines_count(), info


def _marked_sections(structure: Mapping[str, object], marked: Callable[[object], bool]) -> set[str]:
    """Return the section names in `structure`, at any depth, whose declaration `marked` accepts."""
    names = set()
    for name, child in structure.items():
        if marked(child):
            names.add(name)
        elif isinstance(child, dict):
            names |= _marked_sections(child, marked)
    return names


def heading_lines(text: DocumentText,
                  structure: Mapping[str, object] | None = None) -> Iterator[tuple[int, re.Match[str]]]:
    """Yield the index and match of each heading in `text` outside its `fenced_blocks()`.

    Skip the deeper headings inside a section that `structure` declares as TEXT_WITH_HEADINGS, and the headings one
    level below a `HeadingGroups` section.
    """
    owners = _marked_sections(structure, lambda child: child == TEXT_WITH_HEADINGS) if structure else set()
    group_owners = _marked_sections(structure, lambda child: isinstance(child, HeadingGroups)) if structure else set()
    owner_level = 0
    group_level = 0
    fenced = {index for opening, closing, _ in fenced_blocks(text) for index in range(opening, closing)}
    for index, (_, line) in enumerate(text):
        match = _HEADING.fullmatch(line.rstrip("\r\n"))
        if match is None or index in fenced:
            continue
        level = len(match[1])
        if owner_level and level > owner_level or group_level and level == group_level + 1:
            continue
        name = (match[2] or "").strip()
        owner_level = level if name in owners else 0
        if name in group_owners:
            group_level = level
        elif level <= group_level:
            group_level = 0
        yield index, match
