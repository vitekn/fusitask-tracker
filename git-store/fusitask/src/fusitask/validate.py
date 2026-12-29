"""Check that every card in a tracker parses and that the cards it names exist."""

from collections.abc import Callable, Iterable, Sequence
from functools import partial
from pathlib import Path
from typing import cast

from .card_changes import CARD_GLOBS, IndexedCard
from .git import GitError, repository_root
from .model.base.entities_base import check_id_matches_path
from .model.base_types import DocumentText, SprintStateValue
from .model.entities import EpicEntity, ProjectEntity, SprintEntity, SprintListEntity, TaskEntity, get_target
from .model.entity_ids import EntityId, SprintId, create_id_from_path
from .model.errors import ParseError
from .model.links import EntityLink
from .model.object_storage import ObjectStorage


def _missing_card(root: Path, identifier: EntityId, source: DocumentText) -> list[str]:
    """Return a message at `source` when the card of `identifier` is missing under `root`, otherwise nothing."""
    path = identifier.path / identifier.filename
    return [] if (root / path).is_file() else [str(ParseError(source, f"an existing card {path.as_posix()}")).strip()]


def validate_cards(tracking_root: Path, paths: Iterable[Path] | None = None) -> tuple[int, list[str]]:
    """Read every card, or those at the tracker-relative `paths`; return the number read and one message per problem.

    The `CONFIG` files and each project's sprint settings must load; a broken `CONFIG` file is one message, not
    repeated for the cards that fail to load because of it. Each card must parse, pass its `check()`, and a sprint
    `_check_task_rows()`; its FIELD_ID must match its filename, and each link and assignee in it must name an
    existing card. A link's path must lead to the card of its ID. Each sprint in a project's sprint list has the
    list's state. Comment IDs are unique across tasks and epics.
    Each epic has at most one parent, and the epic tree has no cycle. Each project's epic tree nests its own epics
    under their parents, as `_project_tree_problems()` checks. A card whose path differs only in case from an
    earlier one is reported and not read. Outside a Git repository, read no card and return that one problem.

    With `paths`, also read the sprint lists of each sprint's project, and check comment IDs and the epic tree among
    the cards read only. Skip the project epic trees, which need every epic card.
    """
    storage = ObjectStorage(tracking_root)
    root = storage.tracking_root
    try:
        repository_root(root)
    except GitError as error:
        return 0, [str(error)]
    diagnostics: list[str] = []
    # IDs ignore case, so the storage returns the first of two such cards for both.
    cards: dict[str, Path] = {}
    for path in sorted(path.relative_to(root) for pattern in CARD_GLOBS for path in root.glob(pattern)):
        first = cards.setdefault(path.as_posix().casefold(), path)
        if first != path:
            diagnostics.append(f"{path.as_posix()}: the name differs only in case from {first.as_posix()}; "
                               "rename or remove one of them")
    selected = set(cards.values())
    if paths is not None:
        selected &= set(paths)
        codes = set()
        for path in selected:
            try:
                identifier = create_id_from_path(path)
            except ValueError:
                # Reading the card reports its name.
                continue
            if isinstance(identifier, SprintId):
                codes.add(identifier.project_code)
        lists = {Path("projects", code, "sprints") for code in codes}
        selected |= {path for path in cards.values() if path.parent in lists}
    configuration_error = None
    try:
        storage.configuration
    except (ValueError, OSError) as error:
        configuration_error = str(error)
        diagnostics.append(str(error).strip())
    comment_files: dict[str, Path] = {}
    # The bare child rows that list each epic, with the epic that holds the row.
    parent_rows: dict[EntityId, list[tuple[EntityId, EntityLink]]] = {}
    epics: set[EntityId] = set()
    projects: list[ProjectEntity] = []
    for path in (path for path in cards.values() if path in selected):
        try:
            entity = storage.get_object(create_id_from_path(path))
        except (ValueError, OSError) as error:
            if str(error) != configuration_error:
                diagnostics.append(str(error).strip() if isinstance(error, ParseError) else f"{path}: {error}")
            continue
        checks: list[Callable[[], None]] = [partial(check_id_matches_path, entity), entity.check]
        if isinstance(entity, SprintEntity):
            checks.append(partial(_check_task_rows, entity))
        for check in checks:
            try:
                check()
            except ParseError as error:
                diagnostics.append(str(error).strip())
        for items in IndexedCard(entity).values():
            # The index reserves "links" for a section's ordered links.
            for link in cast(Sequence[EntityLink], items.get("links", ())):
                diagnostics += _missing_card(root, link.label, link.original)
                expected = (link.label.path / link.label.filename).as_posix()
                written = link.written_path()
                # Writing a row derives its path from the ID, so a different path was committed by hand.
                if written is not None and written != expected:
                    diagnostics.append(str(ParseError(link.original, f"a link path to {expected}")).strip())
        if isinstance(entity, SprintListEntity):
            diagnostics += _sprint_state_problems(entity)
        if isinstance(entity, ProjectEntity):
            projects.append(entity)
            if configuration_error is None:
                try:
                    storage.project_sprint_order(entity.id.project_code)
                except (ValueError, OSError) as error:
                    diagnostics.append(str(error).strip())
        if isinstance(entity, (TaskEntity, EpicEntity, ProjectEntity)) and entity.field_assignee.assignee is not None:
            diagnostics += _missing_card(root, entity.field_assignee.assignee, entity.field_assignee.original)
        if isinstance(entity, EpicEntity):
            epics.add(entity.id)
            for link in entity.document.epic_section.parsed_links:
                if link.how is None:
                    parent_rows.setdefault(link.label, []).append((entity.id, link))
        if isinstance(entity, (TaskEntity, EpicEntity)):
            for comment in entity.document.comment_section.parsed_comments:
                first = comment_files.setdefault(comment.comment_id.lower(), entity.document.file_path)
                if first != entity.document.file_path:
                    diagnostics.append(str(ParseError(comment.heading, f"a comment ID not already used in {first}")).strip())
    tree = [] if paths is not None else _project_tree_problems(projects, parent_rows, epics)
    return len(selected), [*diagnostics, *_epic_tree_problems(parent_rows), *tree]


def _check_task_rows(sprint: SprintEntity) -> None:
    """Check that each row of a running `sprint` sits under its task's status; skip rows whose task cannot be read.

    Raises:
        ParseError - at a row, a task in another group
    """
    if sprint.field_state.state.normalized != SprintStateValue.RUNNING.value:
        return
    for name, links in sprint.groups.items():
        for link in links:
            try:
                status = get_target(link).field_status.status.normalized
            except (ValueError, OSError):
                continue
            if status != name:
                raise ParseError(link.original, f"the row under ### {status}, the status of {link.label.id}")


def _sprint_state_problems(sprint_list: SprintListEntity) -> list[str]:
    """Report each sprint in `sprint_list` whose state is not the list's, at its FIELD_STATE row.

    Report a card without that row at `## Fields`. Skip a sprint whose card cannot be read.
    """
    diagnostics = []
    state = sprint_list.sprint_state.value
    path = (sprint_list.id.path / sprint_list.id.filename).as_posix()
    for link in sprint_list.sprints:
        try:
            sprint = get_target(link)
        except (ValueError, OSError):
            continue
        if sprint.field_state.state.normalized != state:
            row = sprint.field_state.original
            source = row if row.filename else sprint.document.get_fields().section.text
            expected = f"{state}, the state of {path}; to change the state, move the sprint's row to another list"
            diagnostics.append(str(ParseError(source, expected)).strip())
    return diagnostics


def _epic_tree_problems(
    parent_rows: dict[EntityId, list[tuple[EntityId, EntityLink]]],
) -> list[str]:
    """Report each extra parent of an epic and each cycle once, at a bare child row."""
    diagnostics = []
    for child, rows in parent_rows.items():
        for _, link in rows[1:]:
            expected = f"one parent for {child.id}, already a child of {rows[0][0].id}"
            diagnostics.append(str(ParseError(link.original, expected)).strip())
    parents = {child: rows[0][0] for child, rows in parent_rows.items()}
    for start in parents:
        path = [start]
        while path[-1] in parents and parents[path[-1]] not in path:
            path.append(parents[path[-1]])
        # Report a cycle from its smallest ID only, so each cycle appears once.
        if path[-1] in parents and parents[path[-1]] == start and start.id == min(epic.id for epic in path):
            # Write it from parent to child, ending where it started.
            cycle = " -> ".join(epic.id for epic in [start, *reversed(path)])
            row = parent_rows[start][0][1].original
            diagnostics.append(str(ParseError(row, f"an epic tree without the cycle {cycle}")).strip())
    return diagnostics


def _project_tree_problems(
    projects: list[ProjectEntity], parent_rows: dict[EntityId, list[tuple[EntityId, EntityLink]]], epics: set[EntityId],
) -> list[str]:
    """Report each row of a project's own epic not nested under its expected parent, at the row.

    The expected parent is the epic's first parent in `parent_rows` when the project lists it, otherwise none. Skip
    rows of other projects' epics, and rows that name, or are nested under, an epic outside `epics`.
    """
    diagnostics = []
    for project in projects:
        rows = project.epics.parsed_links
        listed = {row.label for row in rows}
        for row in rows:
            if (row.label.project_code != project.id.project_code or row.label not in epics
                    or (row.parent is not None and row.parent not in epics)):
                continue
            parent = parent_rows[row.label][0][0] if row.label in parent_rows else None
            expected = parent if parent in listed else None
            if row.parent != expected:
                place = (f"a row nested under {expected.id}, the parent of {row.label.id}" if expected is not None
                         else f"a top-level row, as the project lists no parent of {row.label.id}")
                diagnostics.append(str(ParseError(row.original, place)).strip())
    return diagnostics
