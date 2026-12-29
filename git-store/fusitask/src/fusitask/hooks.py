"""Git client hooks: apply and stage tracker card changes on commit, and supply a default commit message."""

from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import sys

from .card_changes import CARD_GLOBS, DATA_DIRECTORIES, changed_card_paths, sync_card_changes
from .code_migration import CODE_VERSION, migrate_code_version
from .drafts import place_all_drafts
from .git import GitError, list_paths, repository_root, run_git, script_command, without_hook_environment
from .model.entity_ids import create_id_from_path
from .validate import validate_cards


_SYMLINK_MODE = "120000"
_SUBMODULE_MODE = "160000"
# With commit.verbose, Git adds the diff to the message file below this line and drops both from the message.
_SCISSORS = "------------------------ >8 ------------------------"
# The "git publish" that install-hooks.py saved in the Git config before it ran fusitask.py.
_OLD_PUBLISH_ALIAS = ('!f() { git add -A && git commit -m "update from $(git config user.name) at '
                      '$(date -u +%Y-%m-%dT%H:%M:%SZ)" && if git remote get-url origin >/dev/null 2>&1; '
                      'then git push origin HEAD; fi; }; f')


def tracking_root(git_root: Path, option: str | None = None) -> Path:
    """Return the tracking root `option` names relative to `git_root`, or else the configured `fusitask.trackingRoot`.

    Raises:
        ValueError - neither is set, or the path is not a directory, outside the worktree, or owned by another
            repository such as a submodule
        GitError - git fails, such as for a path inside `.git`
    """
    configured = option
    if configured is None:
        try:
            configured = run_git(git_root, "config", "--local", "--get", "fusitask.trackingRoot").strip()
        except GitError:
            configured = ""
    if not configured:
        raise ValueError("fusitask.trackingRoot is not set. Install the hooks with install-hooks.py --tracking-root <path>")
    root = (git_root / configured).resolve()
    if not root.is_dir():
        raise ValueError(f"The tracking root {configured} is not a directory under {git_root}")
    if not root.is_relative_to(git_root):
        raise ValueError(f"The tracking root {configured} is outside the worktree {git_root}")
    owner = repository_root(root)
    if owner != git_root:
        inner = Path(os.path.relpath(root, owner)).as_posix()
        raise ValueError(f"The tracking root {configured} belongs to the repository at {owner}, such as a submodule. "
                         f"Run install-hooks.py inside {owner} with --tracking-root {inner}")
    return root


def publish_alias() -> str:
    """Return the `alias.publish` value that runs `fusitask.py --publish` of this package with this Python."""
    return f"!{script_command(Path(__file__).resolve().parents[3] / 'fusitask.py', '--publish')}"


def _update_publish_alias(git_root: Path) -> None:
    """Replace the old `git publish` command in the local Git config of `git_root`, if it is there, and print that.

    Print a warning when Git cannot read or save the setting.
    """
    try:
        current = run_git(git_root, "config", "--local", "--default", "", "--get", "alias.publish")
        if current.removesuffix("\n") == _OLD_PUBLISH_ALIAS:
            run_git(git_root, "config", "--local", "alias.publish", publish_alias())
            print("fusitask: updated git publish", file=sys.stderr)
    except GitError as error:
        print(f"fusitask: git publish may be an old version. Run install-hooks.py --publish to update it: {error.stderr}",
              file=sys.stderr)


def _blocked_paths(git_root: Path, data: list[Path]) -> list[str]:
    """Return a message for each unmerged path, symlink, or submodule in the data directories."""
    pathspecs = [directory.relative_to(git_root).as_posix() for directory in data]
    messages = [f"{path}: unmerged path" for path in sorted(set(
        record.split("\t", 1)[1] for record in list_paths(git_root, "ls-files", "--unmerged", "--", *pathspecs)
    ))]
    for record in list_paths(git_root, "ls-files", "--stage", "--", *pathspecs):
        info, path = record.split("\t", 1)
        mode = info.split()[0]
        if mode == _SYMLINK_MODE:
            messages.append(f"{path}: symlink")
        elif mode == _SUBMODULE_MODE:
            messages.append(f"{path}: submodule")
    for directory in data:
        for current, directories, files in os.walk(directory):
            base = Path(current)
            for name in [*directories, *files]:
                entry = base / name
                if entry.is_symlink():
                    messages.append(f"{entry.relative_to(git_root).as_posix()}: symlink")
                elif name == ".git":
                    messages.append(f"{base.relative_to(git_root).as_posix()}: submodule")
            # Do not descend into a symlinked directory or a nested repository.
            directories[:] = [name for name in directories if name != ".git" and not (base / name).is_symlink()]
    return sorted(set(messages))


def _read_cards(root: Path) -> dict[Path, bytes]:
    """Return the content of each card file under the tracking root `root`, by its tracker-relative path.

    Raises:
        OSError - a card cannot be read
    """
    return {path.relative_to(root): path.read_bytes() for pattern in CARD_GLOBS for path in root.glob(pattern)}


def _configuration_changed(root: Path) -> bool:
    """Return whether a file in `CONFIG/` or a `projects/<CODE>/config.md` under `root` differs from `HEAD`.

    An untracked file differs.

    Raises:
        GitError - git fails
    """
    pathspecs = ("CONFIG", ":(glob)projects/*/config.md")
    return bool(list_paths(root, "diff", "--name-only", "HEAD", "--", *pathspecs)
                or list_paths(root, "ls-files", "--others", "--exclude-standard", "--", *pathspecs))


def _apply_changes(root: Path) -> bool:
    """Place drafts, apply changed cards, and check the tracker at `root`. Return whether the check passed.

    Check the cards that differ from `HEAD` afterwards, or every card without `HEAD` or when `_configuration_changed()`.
    Print each placed draft, each applied card, and each other card this rewrote, then any problem.

    Raises:
        ValueError - a broken configuration, migration, or card
        OSError - a file cannot be read or written
        GitError - git fails
    """
    for source, target in place_all_drafts(root):
        print(f"fusitask: placed {source} as {target}", file=sys.stderr)
    before = _read_cards(root)
    applied = set()
    for identifier, _, _ in sync_card_changes(root):
        applied.add(identifier.id)
        print(f"fusitask: applied {identifier.id}", file=sys.stderr)
    after = _read_cards(root)
    updated = {create_id_from_path(path).id for path in after if after[path] != before.get(path)} - applied
    for updated_id in sorted(updated):
        print(f"fusitask: updated {updated_id}", file=sys.stderr)
    commit, changes = changed_card_paths(root)
    full = commit is None or _configuration_changed(root)
    _, diagnostics = validate_cards(root, None if full else [Path(path) for path, _ in changes])
    if diagnostics:
        print(*diagnostics, sep="\n\n", file=sys.stderr)
        return False
    return True


def pre_commit() -> int:
    """Migrate the tracker or apply its changes, then stage its data directories. Return the exit status.

    First update an old `git publish` command. A tracker that `HEAD` holds at an older code version is only migrated.
    Otherwise place drafts, apply changed cards, and check the tracker. Print what was written, or the problem.
    """
    with without_hook_environment() as inherited:
        try:
            git_root = repository_root(Path())
            env = dict(os.environ)
            if "GIT_INDEX_FILE" in inherited:
                index = git_root / inherited["GIT_INDEX_FILE"]
                env["GIT_INDEX_FILE"] = str(index)
                # "git commit -- <path>" uses "next-index-<PID>.lock", which lacks other staged changes, such as a move.
                if not index.name.startswith("next-index-"):
                    os.environ["GIT_INDEX_FILE"] = str(index)
            _update_publish_alias(git_root)
            root = tracking_root(git_root)
            data = [root / name for name in DATA_DIRECTORIES if (root / name).is_dir()]
            blocked = _blocked_paths(git_root, data)
            if blocked:
                print("fusitask: remove these from the tracker data before committing:", *blocked, sep="\n", file=sys.stderr)
                return 1
            old_version = migrate_code_version(root)
            if old_version is not None:
                print(f"fusitask: migrated the tracker from version {old_version} to {CODE_VERSION}", file=sys.stderr)
            elif not _apply_changes(root):
                return 1
            if data:
                run_git(git_root, "add", "-A", "--", *(directory.relative_to(git_root).as_posix() for directory in data),
                        env=env)
        except (ValueError, OSError) as error:
            print(f"fusitask: {str(error).strip()}", file=sys.stderr)
            return 1
    return 0


def prepare_commit_msg(message_file: str, source: str = "") -> int:
    """Write "<user>-<date>" above Git's text when the user gave no message. Return the exit status.

    Only text before Git's scissors line counts as a message, without its comment lines.
    """
    if source:
        return 0
    path = Path(message_file)
    # The diff can hold bytes in any encoding.
    text = path.read_text(encoding="utf-8", errors="surrogateescape")
    if any(line.strip() and not line.startswith("#") for line in text.partition(_SCISSORS)[0].splitlines()):
        return 0
    try:
        user = run_git(Path(), "config", "user.name").strip()
    except GitError:
        user = ""
    date = datetime.now(timezone.utc).date().isoformat()
    # Git finds its scissors line only with this line ending.
    path.write_text(f"{'_'.join(user.split()) or 'user'}-{date}\n{text}", encoding="utf-8",
                    errors="surrogateescape", newline="\n")
    return 0


# The hooks this package provides, by Git hook name.
HOOKS = {
    "pre-commit": lambda args: pre_commit(),
    "prepare-commit-msg": lambda args: prepare_commit_msg(*args[:2]),
}


def run_hook(name: str, args: list[str]) -> int:
    """Run the package's hook of that Git name with Git's arguments. A name the package does not provide passes."""
    hook = HOOKS.get(name)
    return hook(args) if hook is not None else 0
