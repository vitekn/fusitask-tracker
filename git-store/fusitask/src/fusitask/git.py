"""Run Git for the tracker: commands, path listings, change markers, and checkouts of a commit."""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory


_HOOK_VARIABLES = ("GIT_INDEX_FILE", "GIT_DIR", "GIT_WORK_TREE")
_HUNK = re.compile(r"@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
# An escape in a path that Git quotes, and the characters the letter escapes name.
_ESCAPE = re.compile(r"\\([0-7]{3}|.)")
_ESCAPED = {"a": "\a", "b": "\b", "t": "\t", "n": "\n", "v": "\v", "f": "\f", "r": "\r"}
# The open checkouts of historical_tracking_root(). With the GIT_INDEX_FILE of a commit in progress, Git would compare
# them with that index and write to it, so run_git() leaves each its own.
_checkouts: set[Path] = set()


class GitError(ValueError):
    """A failed Git command: the message names it, its directory, and Git's `stderr`. `returncode` is its exit status."""

    def __init__(self, args: Sequence[str], directory: Path, returncode: int, stderr: str) -> None:
        """Describe the command `args`, without `git`, that failed in `directory`."""
        super().__init__(f"git {' '.join(args)} failed in {directory}: {stderr.strip()}")
        self.returncode = returncode
        self.stderr = stderr.strip()


def _without_commit_index() -> dict[str, str]:
    """Return this process's environment without `GIT_INDEX_FILE`, so that Git uses the worktree's normal index."""
    return {name: value for name, value in os.environ.items() if name != "GIT_INDEX_FILE"}


def run_git(directory: Path, *args: str, env: Mapping[str, str] | None = None, text: str = "") -> str:
    """Run `git` with `args` in `directory`, with the input `text` and the environment `env` or this process's.

    Without `env`, a checkout of `historical_tracking_root()` keeps its own index whatever `GIT_INDEX_FILE` names.
    Return its stdout, with line endings kept and undecodable bytes as surrogates. `text` can hold such output.

    Raises:
        GitError - git fails or cannot be started
    """
    if env is None and any(directory.is_relative_to(checkout) for checkout in _checkouts):
        env = _without_commit_index()
    try:
        result = subprocess.run(["git", "-C", str(directory), *args], env=env,
                                input=text.encode(errors="surrogateescape"), capture_output=True)
    except OSError as error:
        # Card readers take a FileNotFoundError for a missing card. 127 is a shell's status for a missing command.
        raise GitError(args, directory, 127, str(error)) from error
    if result.returncode:
        raise GitError(args, directory, result.returncode, result.stderr.decode(errors="surrogateescape"))
    # os.fsdecode() raises on such bytes on Windows.
    return result.stdout.decode(errors="surrogateescape")


def script_command(script: Path, *args: str) -> str:
    """Return the shell command that runs the Python `script` with `args` and this Python, for Git to run."""
    return " ".join(map(shlex.quote, (Path(sys.executable).as_posix(), script.as_posix(), *args)))


def list_paths(directory: Path, *args: str) -> list[str]:
    """Run the listing command `args` in `directory` with `-z` and return its records, with paths unquoted.

    Raises:
        GitError - git fails
    """
    # Without -z, Git quotes a non-ASCII name, which then matches no file. The option goes before the pathspecs.
    end = args.index("--") if "--" in args else len(args)
    return run_git(directory, *args[:end], "-z", *args[end:]).split("\0")[:-1]


def find_commit(directory: Path, name: str) -> str | None:
    """Return the commit `name` names in the repository of `directory`, or None when it names none.

    Raises:
        GitError - git fails
    """
    try:
        return run_git(directory, "rev-parse", "--verify", "--quiet", f"{name}^{{commit}}").strip()
    except GitError as error:
        if error.returncode == 1:
            return None
        raise


def head_commit(directory: Path) -> str | None:
    """Return the commit `HEAD` names in the repository of `directory`, or None before the first commit.

    Raises:
        GitError - git fails
    """
    return find_commit(directory, "HEAD")


def repository_root(directory: Path) -> Path:
    """Return the resolved top directory of the worktree that holds `directory`.

    Raises:
        GitError - git fails, including outside a worktree
    """
    return Path(run_git(directory, "rev-parse", "--show-toplevel").removesuffix("\n")).resolve()


def changed_files(directory: Path, *paths: str) -> dict[Path, set[int] | None]:
    """Return the numbers of the lines that differ from `HEAD` in each changed file under `directory`.

    The result is None for a file whose every line is new: an untracked or ignored file, or any file before the first
    commit. An unchanged file is left out. `paths`, relative to `directory`, limit the search.

    Raises:
        GitError - git fails, including for a directory outside a Git repository
    """
    committed = head_commit(directory) is not None
    changed: dict[Path, set[int] | None] = {}
    if committed:
        # The options also override user settings that would change the hunks or the "b/" prefix.
        diff = run_git(directory, "--literal-pathspecs", "-c", "core.quotePath=false", "diff", "--no-ext-diff",
                       "--no-textconv", "--no-color", "--no-renames", "--unified=0", "--inter-hunk-context=0",
                       "--relative", "--src-prefix=a/", "--dst-prefix=b/", "HEAD", "--", *paths)
        changed.update((directory / name, lines) for name, lines in _diff_lines(diff).items())
    new = list_paths(directory, "--literal-pathspecs", "ls-files", "--others", *([] if committed else ["--cached"]),
                     "--", *paths)
    changed.update((directory / name, None) for name in new)
    return changed


def _diff_lines(diff: str) -> dict[str, set[int]]:
    """Return the new line numbers of the hunks of each file in `diff`, the output of `git diff --unified=0`."""
    changed: dict[str, set[int]] = {}
    numbers: set[int] = set()
    lines = iter(diff.split("\n"))
    for line in lines:
        if line.startswith("+++ "):
            numbers = changed.setdefault(_diff_path(line[4:]).removeprefix("b/"), set())
        elif match := _HUNK.match(line):
            old_count, start, count = (int(number or 1) for number in match.groups())
            numbers.update(range(start, start + count))
            # Skip the hunk's lines, since an added line can look like a header.
            remaining = old_count + count
            while remaining:
                # "\ No newline at end of file" is not a line of either side.
                if not next(lines).startswith("\\"):
                    remaining -= 1
    return changed


def _diff_path(name: str) -> str:
    """Return the path in a `+++` line from its text `name`, which Git quotes or ends with a tab for some characters."""
    name = name.removesuffix("\t")
    if not name.startswith('"'):
        return name
    return _ESCAPE.sub(lambda match: chr(int(match[1], 8)) if match[1].isdigit() else _ESCAPED.get(match[1], match[1]),
                       name[1:-1])


def changed_lines(path: Path) -> set[int] | None:
    """Return the numbers of the lines in the file `path` that differ from `HEAD`.

    Return None when every line is new: an untracked or ignored file, or any file before the first commit.

    Raises:
        GitError - git fails, including for a file outside a Git repository
    """
    path = path.absolute()
    return changed_files(path.parent, path.name).get(path, set())


def unstage(path: Path) -> None:
    """Remove the file `path` from the index, if it is there, and keep the file, so that Git takes its new name.

    Raises:
        ValueError - the file is staged and the index is locked, as during `git commit -- <path>`
        GitError - git fails
    """
    # update-index needs the lock even when it removes nothing.
    if list_paths(path.parent, "--literal-pathspecs", "ls-files", "--", path.name):
        try:
            run_git(path.parent, "update-index", "--force-remove", "--", path.name)
        except GitError as error:
            if "index.lock" not in error.stderr:
                raise
            raise ValueError(f"Cannot rename the staged {path.name} while Git has locked the index. If you gave git "
                             "commit paths, run it without them.") from error


@contextmanager
def historical_tracking_root(tracking_root: Path, commit: str) -> Iterator[Path]:
    """Check out `commit` in a temporary detached worktree, without running hooks, and yield its tracking root.

    Remove the worktree on exit.

    Raises:
        GitError - git fails
    """
    prefix = run_git(tracking_root, "rev-parse", "--show-prefix").removesuffix("\n")
    with TemporaryDirectory() as directory:
        # ObjectStorage resolves its tracking root, and run_git() compares the two paths.
        checkout = Path(directory).resolve() / "checkout"
        # A comparison checkout must not run the repository's post-checkout hook, or replace the index of a commit.
        run_git(tracking_root, "-c", f"core.hooksPath={directory}/hooks", "worktree", "add", "--quiet", "--detach",
                str(checkout), commit, env=_without_commit_index())
        _checkouts.add(checkout)
        try:
            yield checkout / prefix
        finally:
            _checkouts.remove(checkout)
            run_git(tracking_root, "worktree", "remove", "--force", str(checkout))


def same_text(first: bytes | None, second: bytes | None) -> bool:
    """Compare two file contents, None for no file, ignoring CRLF: a checkout can convert the endings of a file."""
    if first is None or second is None:
        return first is second
    return first.replace(b"\r\n", b"\n") == second.replace(b"\r\n", b"\n")


@contextmanager
def without_hook_environment() -> Iterator[dict[str, str]]:
    """Remove the variables that point Git at the current commit's index and worktree, and restore them on exit.

    Yield the removed variables.
    """
    # Git points GIT_INDEX_FILE at the index this commit uses, possibly relative to the Git root or a temporary index
    # for "commit -a". In a linked worktree it also sets GIT_DIR, and then Git takes its current directory for the top
    # of the worktree unless GIT_WORK_TREE names it. Card reads run Git in other directories, so they must not inherit
    # the three as they are; pre_commit() sets the index again by its absolute path.
    inherited = {name: os.environ.pop(name) for name in _HOOK_VARIABLES if name in os.environ}
    try:
        yield inherited
    finally:
        os.environ.update(inherited)
