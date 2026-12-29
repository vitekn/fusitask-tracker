"""Discover, read, compare and write changed root cards from a Git commit and the working tree."""

from collections.abc import Generator, Iterable, Iterator, Sequence
from contextlib import ExitStack, closing, contextmanager
from pathlib import Path
import shutil
from typing import cast

from .configuration import find_json_block, load_configuration
from .change_observer import CardChangeObserver, ChangeContext, EntityChangeDispatcher, comparison_value
from .git import GitError, head_commit, historical_tracking_root, list_paths, run_git, same_text
from .migration import migrate_workflow, plan_workflow_migration
from .model.base.entities_base import check_id_matches_path
from .model.base_types import EntityText
from .model.entities import Entity, EpicEntity, TaskEntity
from .model.entity_ids import EntityId, create_id_from_path
from .model.errors import ParseError
from .model.fields import Field
from .model.links import EntityLink
from .model.object_storage import ObjectStorage
from .model.sections import Section


CardPair = tuple[EntityId, Entity | None, Entity]
SectionItems = dict[str, Field | Sequence[EntityText]]

CARD_GLOBS = (
    "all_tasks/*.md",
    "all_epics/*.md",
    "all_sprints/*.md",
    "all_users/*.md",
    "projects/*/readme.md",
    "projects/*/sprints/active.md",
    "projects/*/sprints/backlog.md",
    "projects/*/sprints/completed.md",
)
# The tracker's data directories. The hook checks and stages only these, so templates, guides, and source code keep
# their ordinary Git staging.
DATA_DIRECTORIES = ("CONFIG", "all_tasks", "all_epics", "all_sprints", "all_users", "projects", "archive")
_CARD_PATHS = tuple(f":(glob){pattern}" for pattern in CARD_GLOBS)


def uncommitted_files(tracking_root: Path, directory: Path) -> list[Path]:
    """List files directly in a tracker-relative directory that HEAD lacks, staged or untracked, without .gitkeep."""
    pathspec = ["--", directory.as_posix()]
    untracked = list_paths(tracking_root, "--literal-pathspecs", "ls-files", "--others", "--exclude-standard", *pathspec)
    # A staged move of a committed card is a rename, not a draft.
    added = list_paths(tracking_root, "--literal-pathspecs", "diff", "--cached", "--name-only", "--diff-filter=A", "-M",
                       "--relative", *pathspec)
    paths = set(map(Path, untracked + added))
    return sorted(path for path in paths
                  if path.parent == directory and path.name != ".gitkeep" and (tracking_root / path).is_file())


def changed_card_paths(tracking_root: Path) -> tuple[str | None, list[tuple[str, str]]]:
    """Return the commit `HEAD` names, None before the first commit, and the changed card paths with their Git status.

    Compare the working tree with `HEAD`, or the empty tree, without rename detection. An untracked card is `A`, or
    `M` where a staged deletion leaves its path. Sort by path.

    Raises:
        GitError - git fails
    """
    commit = head_commit(tracking_root)
    # Before the first commit, compare with the empty tree, whose ID run_git's empty input gives.
    baseline = commit or run_git(tracking_root, "hash-object", "-t", "tree", "--stdin").strip()

    changes = {}
    records = iter(list_paths(tracking_root, "diff", "--relative", "--name-status", "--no-renames", baseline, "--",
                              *_CARD_PATHS))
    for status in records:
        changes[next(records)] = status

    for path in list_paths(tracking_root, "ls-files", "--others", "--exclude-standard", "--", *_CARD_PATHS):
        # A staged deletion may have a replacement at the same working-tree path.
        changes[path] = "M" if changes.get(path) == "D" else "A"

    return commit, sorted(changes.items())


@contextmanager
def _read_context(side: str, path: str) -> Iterator[None]:
    """Prefix errors raised inside the block with `side` and `path`.

    Keep a `ParseError` with its type and traceback. Re-raise `ValueError`, `KeyError`, and `OSError` as
    `ValueError`.
    """
    try:
        yield
    except ParseError as error:
        # Keep the parser's exception type, source lines and original traceback.
        error.args = (f"{side} {path}: {error}",)
        raise
    except (ValueError, KeyError, OSError) as error:
        raise ValueError(f"{side} {path}: {error}") from error


def read_card_pairs(tracking_root: Path, working_store: ObjectStorage | None = None) -> Generator[CardPair, None, None]:
    """Read each affected root. Exhaust or close the iterator to release its historical checkout.

    Check the working configuration first.

    Raises:
        ValueError - a broken configuration or card, a missing committed card, or a failed Git command, prefixed with
            its side and path
    """
    with _read_context("working", "."):
        commit, changes = changed_card_paths(tracking_root)
    for path, status in changes:
        if status != "A" and not (tracking_root / path).is_file():
            raise ValueError(f"working {path}: committed card is missing from its original path")

    if working_store is None:
        working_store = ObjectStorage(tracking_root)
    with _read_context("working", "CONFIG"):
        working_store.configuration
    old_store = None
    with ExitStack() as stack:
        for path, status in changes:
            with _read_context("working", path):
                try:
                    identifier = create_id_from_path(Path(path))
                except ValueError as error:
                    if status != "A":
                        raise
                    raise ValueError(f"{error}. Place a new card with fusitask.py --place-files first") from error
            old = None
            if commit is not None and status != "A":
                with _read_context("old", path):
                    if old_store is None:
                        old_root = stack.enter_context(historical_tracking_root(tracking_root, commit))
                        old_store = ObjectStorage(old_root)
                    old = old_store.get_object(identifier)
            with _read_context("working", path):
                working = working_store.get_object(identifier)
            yield identifier, old, working


def _section_items(sections: dict[str, Section], parent: str = "") -> Iterator[tuple[str, SectionItems]]:
    """Yield the path and parsed items of each section in `sections` that has a source heading, recursively.

    Fields are keyed by normalized name and a link list by `links`. Paths under the title start at its children.
    """
    for name, section in sections.items():
        if not section.has_source_heading:
            continue
        path = f"{parent}/{name}" if parent else name
        if section.parsed_fields is not None:
            yield path, {field.field_name.normalized: field for field in section.parsed_fields}
        elif section.parsed_links is not None:
            yield path, {"links": section.parsed_links}
        # The wildcard title is the card root; its children start at e.g. "Fields".
        yield from _section_items(section.sections, "" if path == "*" else path)


class IndexedCard(dict[str, SectionItems]):
    """Source sections keyed by path, with their already loaded owner."""

    def __init__(self, entity: Entity) -> None:
        """Index the sections of `entity`'s card and keep `entity`."""
        super().__init__(_section_items(entity.document.body))
        self.entity = entity


CardIndex = dict[EntityId, IndexedCard]


def index_card_items(pairs: Iterable[CardPair]) -> tuple[CardIndex, CardIndex]:
    """Index source fields and ordered link lists from each side of the comparison."""
    old: CardIndex = {}
    working: CardIndex = {}
    for identifier, old_entity, working_entity in pairs:
        if old_entity is not None:
            old[identifier] = IndexedCard(old_entity)
        working[identifier] = IndexedCard(working_entity)
    return old, working


def _reject_deleted_sections(old: dict[str, Section], working: dict[str, Section]) -> None:
    """Raise at the first known section whose committed heading is missing from the working card.

    A status group the working card no longer has, such as a migrated one, is not a known section.
    """
    for name, section in old.items():
        if name not in working:
            continue
        if section.has_source_heading and not working[name].has_source_heading:
            heading = f"{'#' * section.level} {section.header}"
            raise ParseError(working[name].body.slice(0, 0), f"a '{heading}' heading, as in the committed card")
        _reject_deleted_sections(section.sections, working[name].sections)


def _renew_comment_ids(old: Entity | None, working: Entity) -> None:
    """Give each comment record of `working` whose ID `old`, its committed card, lacks a new ID.

    Every record of a new card gets one. Cards without comments pass.

    Raises:
        ParseError - at the working `## Comments` heading, a committed comment ID that `working` lacks
    """
    if not isinstance(working, (TaskEntity, EpicEntity)):
        return
    comments = working.document.comment_section
    ids = {comment.comment_id.lower(): comment.comment_id for comment in comments.parsed_comments}
    for committed in old.document.comment_section.parsed_comments if isinstance(old, (TaskEntity, EpicEntity)) else ():
        if ids.pop(committed.comment_id.lower(), None) is None:
            section = comments.section
            raise ParseError(section.heading or section.body.slice(0, 0),
                             f"the record ### {committed.comment_id}, as in the committed card")
    if ids:
        comments.renew_ids(set(ids.values()))


def compare_card_items(old: CardIndex, working: CardIndex,
                       observer: CardChangeObserver = EntityChangeDispatcher()) -> None:
    """Reject deleted sections and comments, renew new comment IDs, then notify the observer in comparison order.

    The observer gets parsed source items. A committed card's title change is notified last, after its fields and
    links, as is a new card's addition.
    """
    for identifier, new_sections in working.items():
        old_sections: dict[str, SectionItems] = old.get(identifier, {})
        if identifier in old:
            _reject_deleted_sections(old[identifier].entity.document.body, new_sections.entity.document.body)
        _renew_comment_ids(old[identifier].entity if identifier in old else None, new_sections.entity)
        for path in old_sections | new_sections:
            old_items = old_sections.get(path, {})
            new_items = new_sections.get(path, {})
            for name in old_items | new_items:
                before = old_items.get(name)
                after = new_items.get(name)
                if comparison_value(before) == comparison_value(after):
                    continue
                context = ChangeContext(new_sections.entity, path, identifier in old)
                # The index reserves "links" for the entire ordered link section.
                if name == "links":
                    observer.on_links_changed(cast(Sequence[EntityLink] | None, before),
                                              cast(Sequence[EntityLink] | None, after), context)
                else:
                    observer.on_field_changed(cast(Field | None, before), cast(Field | None, after), context)
        if identifier not in old:
            # A committed card's handlers restore an emptied ID or refuse another. A new card uses its filename's ID.
            try:
                check_id_matches_path(new_sections.entity)
            except ParseError as error:
                error.args = (f"{error}\nPlace a new card under another ID with fusitask.py --place-files.",)
                raise
            observer.on_card_added(ChangeContext(new_sections.entity, "*", False))
        else:
            old_title = old[identifier].entity.document.title
            new_title = new_sections.entity.document.title
            if old_title != new_title:
                observer.on_title_changed(old_title, new_title, ChangeContext(new_sections.entity, "*", True))


def _get_workflow_migration(tracking_root: Path) -> dict[str, str] | None:
    """Return the status map from `HEAD`'s task workflow to the working one.

    Return None without a `HEAD` commit, with an unchanged `CONFIG/repository.md`, or with an unchanged
    `configVersion` and `taskWorkflow` values.

    Raises:
        ValueError - a broken configuration, or a failed Git command, prefixed with its side; at the working
            `## Settings` block, a migration `plan_workflow_migration()` rejects, or a tracker file outside `CONFIG`
            that differs from `HEAD`'s migrated through it; a broken `HEAD` card, prefixed with the old side
    """
    with _read_context("working", "CONFIG"):
        head = head_commit(tracking_root)
        if head is None:
            return None
        try:
            run_git(tracking_root, "diff", "--quiet", "HEAD", "--", "CONFIG/repository.md")
            return None
        except GitError as error:
            # Exit status 1 means the file differs.
            if error.returncode != 1:
                raise
        root = Path(tracking_root).resolve()
        working = load_configuration(root)
        listed = [*list_paths(tracking_root, "diff", "--name-only", "--relative", "HEAD", "--", "."),
                  *list_paths(tracking_root, "ls-files", "--others", "--exclude-standard", "--", ".")]
        paths = [path for path in listed if not path.startswith("CONFIG/")]
    with ExitStack() as stack:
        with _read_context("old", "CONFIG"):
            old = stack.enter_context(historical_tracking_root(tracking_root, head))
            committed = load_configuration(old)
        with _read_context("working", "CONFIG"):
            try:
                mapping = plan_workflow_migration(committed, working)
            except ValueError as error:
                raise _settings_error(root, str(error)) from error
        if mapping is None:
            return None
        # A changed file other than the migration of HEAD under the working CONFIG is another change.
        with _read_context("old", "migration"):
            shutil.copytree(root / "CONFIG", old / "CONFIG", dirs_exist_ok=True)
            migrate_workflow(ObjectStorage(old), mapping)
            others = [path for path in paths if not same_text(_file_bytes(old / path), _file_bytes(root / path))]
        if others:
            with _read_context("working", "CONFIG"):
                raise _settings_error(root, f"commit the taskWorkflow change alone, without {', '.join(others)}")
    return mapping


def _settings_error(root: Path, message: str) -> ParseError:
    """Return a `ParseError` with `message` at the `## Settings` block of `CONFIG/repository.md` under `root`.

    Raises:
        ParseError - no single `## Settings` json block
        OSError - the file cannot be read
    """
    text, opening, closing = find_json_block(root / "CONFIG/repository.md", "Settings")
    return ParseError(text.slice(opening, closing + 1), instruction=f"{message}.")


def _file_bytes(path: Path) -> bytes | None:
    """Return the content of the file `path`, or None without one.

    Raises:
        OSError - the file cannot be read
    """
    return path.read_bytes() if path.is_file() else None


def sync_card_changes(tracking_root: Path) -> Generator[CardPair, None, None]:
    """Migrate the working cards, or compare one root at a time and write it with the cards its handlers loaded.

    A migration runs when the working `configVersion` is above `HEAD`'s or the working workflow adds a status, and
    then nothing is compared or yielded. Each later root rereads the files that earlier roots wrote. Exhaust or close the
    iterator to release its historical checkout.

    Raises:
        ValueError - a broken configuration, migration, or card, or a failed Git command, prefixed with its side
    """
    mapping = _get_workflow_migration(tracking_root)
    if mapping is not None:
        with _read_context("working", "migration"):
            migrate_workflow(ObjectStorage(tracking_root), mapping)
        return
    storage = ObjectStorage(tracking_root)
    with closing(read_card_pairs(tracking_root, storage)) as pairs:
        for pair in pairs:
            old, working = index_card_items([pair])
            compare_card_items(old, working)
            storage.sync()
            yield pair
