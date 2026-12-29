"""Sections and heading parsing for the version 2 document model."""

from ..base.sections_base import Section, create_sections, extract_unknown_sections, flatten_names
from ..headings import TEXT_WITH_HEADINGS, HeadingGroups
from .comment_section import Comment, CommentSection
from .epic_tree_section import EpicTreeSection
from .field_section import FieldSection
from .link_list_section import LinkListSection

__all__ = [
    "TEXT_WITH_HEADINGS",
    "Comment",
    "HeadingGroups",
    "CommentSection",
    "EpicTreeSection",
    "FieldSection",
    "LinkListSection",
    "Section",
    "create_sections",
    "extract_unknown_sections",
    "flatten_names",
]
