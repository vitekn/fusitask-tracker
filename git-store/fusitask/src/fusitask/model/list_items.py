"""Find the list items of a Markdown text."""

from __future__ import annotations

import re

from .base_types import DocumentText


# These match a line without its indentation, line ending, and trailing spaces, and with its tabs as spaces.
# The groups are the marker, its number, the space after it, and the item's text.
_ITEM = re.compile(r"([-+*]|([0-9]{1,9})[.)])(?:( +)(.*))?")
_FENCE = re.compile(r"(`{3,}|~{3,})(.*)")
_BREAK = re.compile(r"(?:\* *){3,}|(?:- *){3,}|(?:_ *){3,}")
_HEADING = re.compile(r"#{1,6}(?: .*)?")
_UNDERLINE = re.compile(r"=+|-+")
# A line this many columns past the text around it is code. More space than this after a marker starts code too.
_CODE_INDENT = 4


def list_items(text: DocumentText) -> list[tuple[int, int, int]]:
    """Return the first line's index, the index after the last line, and the depth of each list item in `text`.

    The items are in written order and nested as Markdown renders them, with depth 0 at the top level. Leave out items
    in quotes, code blocks, and HTML comments, and an item that starts on the line of another. Other HTML is text.
    """
    items: list[list[int]] = []
    # The column where the text of each open item starts, and the item.
    open_items: list[tuple[int, list[int]]] = []
    fence = ""
    in_comment = in_paragraph = in_quote = in_empty_item = False

    def close_items(count: int, index: int) -> None:
        """End the open items after the first `count` before the line at `index`."""
        for _, item in open_items[count:]:
            item[1] = index
        del open_items[count:]

    for index, (_, source) in enumerate(text):
        expanded = source.rstrip("\r\n").expandtabs(4)
        line = expanded.strip(" ")
        after_empty_item, in_empty_item = in_empty_item, False
        if not line:
            in_paragraph = False
            if after_empty_item:
                close_items(len(open_items) - 1, index + 1)
            continue
        indent = len(expanded) - len(expanded.lstrip(" "))
        # How many open items the line is inside: those whose text starts at or before its indentation.
        depth = sum(column <= indent for column, _ in open_items)
        is_inside = depth == len(open_items)
        is_code = indent - (open_items[depth - 1][0] if depth else 0) >= _CODE_INDENT
        opening = _FENCE.fullmatch(line)
        if is_inside and in_comment:
            in_comment = "-->" not in line
            continue
        if is_inside and fence:
            if opening and opening[1].startswith(fence) and not opening[2] and not is_code:
                fence = ""
            continue
        fence, in_comment = "", False
        if is_code:
            # Below a paragraph, the line continues it instead.
            if not in_paragraph:
                close_items(depth, index)
            continue
        continues = in_paragraph and is_inside and not in_quote
        if continues and _UNDERLINE.fullmatch(line):
            in_paragraph = False
            continue
        item = None if _BREAK.fullmatch(line) else _ITEM.fullmatch(line)
        # An empty item or a number other than 1 cannot interrupt a paragraph.
        if item and not (continues and (not item[4] or item[2] and int(item[2]) != 1)):
            close_items(depth, index)
            space = len(item[3] or "")
            has_text = 0 < space <= _CODE_INDENT
            items.append([index, text.lines_count(), depth])
            open_items.append((indent + len(item[1]) + (space if has_text else 1), items[-1]))
            in_paragraph, in_empty_item = False, not space
            if not has_text:
                continue
            depth += 1
            line = item[4]
            opening = _FENCE.fullmatch(line)
        # A backtick after the opening ones makes the line inline code, not a fence.
        if opening and not (opening[1][0] == "`" and "`" in opening[2]):
            fence = opening[1]
        is_comment = line.startswith("<!--")
        in_comment = is_comment and "-->" not in line
        ends_paragraph = bool(fence or is_comment or _BREAK.fullmatch(line) or _HEADING.fullmatch(line))
        is_quote = line.startswith(">")
        if ends_paragraph or is_quote or not in_paragraph:
            close_items(depth, index)
            in_quote = is_quote
        in_paragraph = not ends_paragraph
    return [(start, end, depth) for start, end, depth in items]
