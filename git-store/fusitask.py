"""Apply changed cards, check every card, place drafts, create a project, or publish the current Git checkout.

Run it inside the checkout that owns the tracker: python3 fusitask.py --compare. Without an option, it loads and writes
every card. The tracker is the configured fusitask.trackingRoot, or --tracking-root relative to the Git root.
"""

import argparse
import logging
from pathlib import Path
import sys


sys.path.insert(0, str(Path(__file__).resolve().parent / "fusitask" / "src"))

from fusitask.card_changes import CARD_GLOBS, sync_card_changes
from fusitask.code_migration import CODE_VERSION, check_code_version, migrate_code_version
from fusitask.create_project import create_project
from fusitask.drafts import place_all_drafts
from fusitask.git import GitError, repository_root, without_hook_environment
from fusitask.hooks import tracking_root as configured_tracking_root
from fusitask.model.entity_ids import create_id_from_path
from fusitask.model.errors import ParseError
from fusitask.model.object_storage import ObjectStorage
from fusitask.publish import publish, recommit
from fusitask.validate import validate_cards


def _error_text(error: Exception) -> str:
    """Return the message of `error`, with the call stack of a `ParseError` on a last line."""
    return f"{error}\nstack: {error.stack}" if isinstance(error, ParseError) else str(error)


def main() -> int:
    """Run the chosen mode on the tracker of the current Git checkout, with stdout in UTF-8. Return the exit status.

    `--create-project`, `--place-files`, and `--compare` print what they wrote and return 1 on an error. `--check`
    logs only warnings, prints each problem `validate_cards()` finds in every card and the totals, and returns 1 on a
    problem. `--publish` and `--recommit` return the status of `publish()` and `recommit()`. The other modes log at
    DEBUG. The modes other than these two and `--compare` refuse a tracker at another code version.
    Without a mode, load and write every task, epic, sprint, user, and project card and every project sprint list,
    printing each ID. Report each card that fails, continue, and return 1.
    """
    # Before Python 3.15, a pipe on Windows gets the system code page, and printing a card with other characters fails.
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tracking-root", help="The tracker directory, relative to the Git root. "
                        "Defaults to the configured fusitask.trackingRoot.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--compare", action="store_true",
                      help="Report field and link changes of each changed card, then write it with the cards it updates. "
                      "Only migrate a tracker committed at an older code version.")
    mode.add_argument("--place-files", action="store_true",
                      help="Assign IDs and canonical filenames to epic, task, and sprint drafts, and capitalize new profile filenames.")
    mode.add_argument("--check", action="store_true",
                      help="Check every card, such as after pulling commits made without the hooks.")
    mode.add_argument("--publish", action="store_true",
                      help="Take in the branch's new commits from origin, commit every new and changed file in the "
                      "repository, if any, and push. "
                      "\"git publish\" runs this.")
    mode.add_argument("--recommit", metavar="UPSTREAM",
                      help="Commit HEAD again through the hooks unless UPSTREAM contains it. --publish runs this for "
                      "each commit it rebases.")
    mode.add_argument("--create-project", metavar="SHORT_NAME", help="Create a project with an empty backlog sprint.")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING if args.check else logging.DEBUG,
                        format="%(levelname)s %(name)s %(message)s")
    try:
        git_root = repository_root(Path())
    except GitError as error:
        print(f"Run fusitask.py inside the Git checkout that owns the tracker: {error.stderr}", file=sys.stderr)
        return 1
    if args.publish or args.recommit is not None:
        try:
            # Git sets GIT_DIR for an alias in a linked worktree.
            with without_hook_environment():
                return (publish(git_root, Path(__file__).resolve()) if args.publish
                        else recommit(git_root, args.recommit))
        except ValueError as error:
            print(error, file=sys.stderr)
            return 1
    try:
        tracking_root = configured_tracking_root(git_root, args.tracking_root)
        if not args.compare:
            check_code_version(tracking_root)
    except ValueError as error:
        print(_error_text(error), file=sys.stderr)
        return 1
    if args.check:
        count, diagnostics = validate_cards(tracking_root)
        for message in diagnostics:
            print(message)
        print(f"{count} cards, {len(diagnostics)} diagnostics")
        return int(bool(diagnostics))
    if args.create_project is not None:
        try:
            print(create_project(tracking_root, args.create_project))
        except (ValueError, OSError) as error:
            print(_error_text(error), file=sys.stderr)
            return 1
        return 0
    if args.place_files:
        try:
            for source, target in place_all_drafts(tracking_root):
                print(f"{source} -> {target}")
        except (ValueError, OSError) as error:
            print(_error_text(error), file=sys.stderr)
            return 1
        return 0
    if args.compare:
        try:
            old_version = migrate_code_version(tracking_root)
            if old_version is not None:
                print(f"Migrated the tracker from version {old_version} to {CODE_VERSION}")
                return 0
            for identifier, old, _ in sync_card_changes(tracking_root):
                print(f"{identifier.id}\t{'working' if old is None else 'old, working'}")
        except (ValueError, OSError) as error:
            print(_error_text(error), file=sys.stderr)
            return 1
        return 0

    files = sorted(
        path.relative_to(tracking_root)
        for pattern in CARD_GLOBS
        for path in tracking_root.glob(pattern)
        if path.is_file()
    )
    storage = ObjectStorage(tracking_root)
    failures = 0
    for path in files:
        card = path.as_posix()
        try:
            identifier = create_id_from_path(path)
            card = f"{card} ({identifier.id})"
            print(identifier.id)
            storage.get_object(identifier).write()
        except (ValueError, OSError) as error:
            failures += 1
            print(f"{card}: {_error_text(error)}", file=sys.stderr)

    print(f"Loaded {len(files) - failures}/{len(files)} entities.", file=sys.stderr)
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
