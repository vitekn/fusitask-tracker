"""Errors raised when parsing version 2 documents."""

from __future__ import annotations

from itertools import islice
from pathlib import Path
from sys import _getframe
from traceback import walk_stack
from types import FrameType

from .base_types import DocumentText


def _function_name(frame: FrameType) -> str:
    """Return the qualified name of the function running in `frame`, without its enclosing functions."""
    code = frame.f_code
    qualified_name = getattr(code, "co_qualname", None)
    if qualified_name is not None:
        return qualified_name.rsplit(".<locals>.", 1)[-1]

    # Python 3.10 stores the qualified name on the function, not its code object.
    name = code.co_name
    if code.co_argcount:
        receiver = frame.f_locals.get(code.co_varnames[0])
        receiver_type = receiver if isinstance(receiver, type) else type(receiver)
        for owner in receiver_type.__mro__:
            method = vars(owner).get(name)
            if isinstance(method, classmethod):
                method = method.__func__
            if getattr(method, "__code__", None) is code:
                return f"{owner.__name__}.{name}"

    for owner in frame.f_globals.values():
        if isinstance(owner, type):
            method = vars(owner).get(name)
            if isinstance(method, staticmethod) and method.__func__.__code__ is code:
                return f"{owner.__name__}.{name}"
    return name


class ParseError(ValueError):
    """A pattern mismatch in a document or a slice of one. An instruction replaces the expected pattern's line.

    `source` is the mismatched text, and `stack` names up to eight calls that led to the error, the outermost first.
    """

    source: DocumentText
    expected: str
    instruction: str | None
    stack: str

    def __init__(self, input_str: DocumentText, expected_pattern: str = "", *, instruction: str | None = None) -> None:
        """Build the message: the file, line range, and text of `input_str`, and what was expected.

        `instruction` replaces the line `mismatches the pattern: <expected_pattern>`. Keep the arguments and the call
        stack as attributes.
        """
        self.source = input_str
        self.expected = expected_pattern
        self.instruction = instruction
        lines = input_str.get_lines(0, -1)
        line_range = f"{lines[0][0]} - {lines[-1][0]}" if lines else "none"
        text = "".join(line for _, line in lines)
        separator = "" if text.endswith(("\r", "\n")) else "\n"
        call_names = [_function_name(frame) for frame, _ in islice(walk_stack(_getframe(1)), 8)]
        self.stack = " -> ".join(reversed(call_names))
        super().__init__(
            f"\nfile: {Path(input_str.path) / input_str.filename}\n"
            f"line(s): {line_range}\n"
            f"{text}{separator}"
            f"{instruction or f'mismatches the pattern: {expected_pattern}'}"
        )
