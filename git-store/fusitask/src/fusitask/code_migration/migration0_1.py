"""Version 0 to 1: field rows become a table, and the fields of a comment become its author line.

This step is released history. It reads the files as text, without the model, and is not edited when the format changes.
"""

from __future__ import annotations

from pathlib import Path
import re

_CARDS = ("all_tasks/*.md", "all_epics/*.md", "all_sprints/*.md", "all_users/*.md", "projects/*/readme.md")
_HEADING = re.compile(r"(#+)(?:[ \t]+(.*))?")
_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")
_COMMENT = re.compile(r"COMMENT-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.IGNORECASE)


def migrate(tracking_root: Path) -> None:
    """Convert the field rows and comment fields of each live card under `tracking_root`, keeping all other text.

    Raises:
        ValueError - a field line without a colon, or a comment without its author and creation time
        OSError - a card cannot be read or written
    """
    for pattern in _CARDS:
        for path in sorted(tracking_root.glob(pattern)):
            with path.open(encoding="utf-8", newline="") as file:
                lines = file.readlines()
            try:
                converted = _convert(lines)
            except ValueError as error:
                raise ValueError(f"{path.relative_to(tracking_root).as_posix()}: {error}") from error
            if converted != lines:
                with path.open("w", encoding="utf-8", newline="") as file:
                    file.writelines(converted)


def _convert(lines: list[str]) -> list[str]:
    """Return the card `lines` with the first `## Fields` section as a table and each comment's fields as a line.

    Raises:
        ValueError - a field line without a colon, or a comment without its author and creation time
    """
    ending = "\r\n" if lines and lines[0].endswith("\r\n") else "\n"
    headings = _headings(lines)
    ends = [index for index, _, _ in headings[1:]] + [len(lines)]
    result = lines[:headings[0][0]] if headings else lines[:]
    fields_seen = in_comments = False
    for (start, level, name), end in zip(headings, ends):
        result.append(lines[start])
        body = lines[start + 1:end]
        if level <= 2:
            in_comments = level == 2 and name == "Comments"
        if level == 2 and name == "Fields" and not fields_seen:
            fields_seen = True
            body = _fields_table(body, ending)
        elif in_comments and level == 3 and _COMMENT.fullmatch(name):
            body = _author_line(body, ending)
        result += body
    return result


def _headings(lines: list[str]) -> list[tuple[int, int, str]]:
    """Return the index, level, and name of each heading in `lines` outside code fences."""
    headings = []
    fence = ""
    for index, line in enumerate(lines):
        text = line.rstrip("\r\n")
        marker = _FENCE.fullmatch(text)
        if marker is None:
            if not fence and (match := _HEADING.fullmatch(text)):
                headings.append((index, len(match[1]), (match[2] or "").strip()))
        elif not fence:
            if marker[1][0] == "~" or "`" not in marker[2]:
                fence = marker[1]
        elif marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not marker[2].strip():
            fence = ""
    return headings


def _split_row(line: str) -> tuple[str, str]:
    """Return the uppercase name and the value of a version 0 field `line`, each without its braces or brackets.

    Raises:
        ValueError - no colon
    """
    name, colon, value = line.partition(":")
    if not colon:
        raise ValueError(f"not a field row: {line.strip()}")
    parts = []
    for part in (name.strip(), value.strip()):
        wrapped = part[:1] + part[-1:] in ("{}", "[]")
        parts.append(part[1:-1].strip() if wrapped else part)
    return parts[0].upper(), parts[1]


def _fields_table(body: list[str], ending: str) -> list[str]:
    """Return the field rows in `body` as a table between blank lines. Keep an empty `body` or one holding a table.

    Raises:
        ValueError - a field line without a colon
    """
    written = [line for line in body if line.strip()]
    if not written or written[0].lstrip().startswith("|"):
        return body
    rows = ["| Name | Value |", "| --- | --- |"]
    for name, value in map(_split_row, written):
        cell = value.replace("|", "\\|")
        rows.append(f"| {name} | {cell} |" if cell else f"| {name} | |")
    return [line + ending for line in ("", *rows, "")]


def _author_line(body: list[str], ending: str) -> list[str]:
    """Return a comment's `body` with its field rows as one author line between blank lines. Keep an existing one.

    Raises:
        ValueError - a field line without a colon, or no author or creation time
    """
    start = next((index for index, line in enumerate(body) if line.strip()), len(body))
    if start < len(body) and body[start].startswith("_**"):
        return body
    end = next((index for index in range(start, len(body)) if not body[index].strip()), len(body))
    fields = dict(map(_split_row, body[start:end]))
    if fields.keys() != {"FIELD_AUTHOR", "FIELD_CREATED_AT"}:
        raise ValueError("a comment needs one FIELD_AUTHOR and one FIELD_CREATED_AT row")
    author = fields["FIELD_AUTHOR"].replace("_", " ")
    line = f"_**{author}** / {fields['FIELD_CREATED_AT']}_"
    # The blank line after the rows is already in the rest of the body.
    return [ending, line + ending, *body[end:]]
