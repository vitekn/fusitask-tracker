"""Update a repository from `origin`, then commit and push every change in it, for `git publish`."""

from datetime import datetime, timezone
import os
from pathlib import Path
import re
import subprocess
import sys

from .git import find_commit, head_commit, list_paths, run_git, script_command
from .renumber import must_commit_first, relist_new_sprints, renumber_cards


# Git's own advice for a failed --exec command leaves out the commit, or amends the commit below, maybe a published one.
_REFUSED = ("fusitask: this unpublished commit does not fit the published cards. Fix the card and run git publish again, "
            "not git rebase --continue. To go back to where you started, run git rebase --abort")
_CONFLICT_MARKER = re.compile(rb"^(?:<{7}|\|{7}|={7}|>{7})(?:[ \r]|$)", re.MULTILINE)


def _run(git_root: Path, *args: str) -> int:
    """Run `git` with `args` in `git_root`, showing its output and opening no editor. Return its exit status."""
    return subprocess.run(["git", *args], cwd=git_root, env={**os.environ, "GIT_EDITOR": ":"}).returncode


def _unmerged_files(git_root: Path) -> dict[str, dict[str, str]]:
    """Return the blob ID of each stage, "1" to "3", of each unmerged file at `git_root`, by path.

    Raises:
        GitError - a Git query fails
    """
    files: dict[str, dict[str, str]] = {}
    for record in list_paths(git_root, "ls-files", "--unmerged"):
        details, path = record.split("\t", 1)
        _, blob, stage = details.split()
        files.setdefault(path, {})[stage] = blob
    return files


def _report_unresolved(git_root: Path, unmerged: dict[str, dict[str, str]], rebasing: bool) -> bool:
    """Print the `unmerged` files that still need the user, and how to continue. Return whether there are any.

    These are the files with conflict markers, and those where markers cannot show the user's choice: a file that one
    side deleted, a binary file, and a missing one. When `rebasing`, also print how to go back.
    """
    marked, unclear = [], []
    for path, stages in unmerged.items():
        file = git_root / path
        content = file.read_bytes() if {"2", "3"} <= stages.keys() and file.is_file() else b"\0"
        if b"\0" in content:
            unclear.append(path)
        elif _CONFLICT_MARKER.search(content):
            marked.append(path)
    if marked:
        print("fusitask: resolve the conflicts in these files:", *marked, sep="\n", file=sys.stderr)
    if unclear:
        print("fusitask: choose what to do with these files. Run git add to keep a file as it is now, or git rm to "
              "delete it:", *unclear, sep="\n", file=sys.stderr)
    if marked or unclear:
        print("fusitask: then run git publish again" + (", or git rebase --abort to go back" if rebasing else ""),
              file=sys.stderr)
    return bool(marked or unclear)


def _commit_again(git_root: Path) -> int:
    """Commit the index with the message, author, and date of `ORIG_HEAD`. Return 0, or the status after advice."""
    status = _run(git_root, "commit", "--quiet", "--allow-empty", "-C", "ORIG_HEAD")
    if status:
        print(_REFUSED, file=sys.stderr)
    return status


def recommit(git_root: Path, upstream: str) -> int:
    """Commit `HEAD` again through the hooks, which compare it with its parent. Keep its message, author, and date.

    First list each sprint that it changes and `upstream` lacks by its state. Leave a commit that `upstream` contains,
    as when Git dropped the rebased one. When a sprint is broken or a hook refuses, keep the changes staged on the
    parent and the commit in `ORIG_HEAD`, and print how to continue. Return 0 or the failed status.

    Raises:
        GitError - a Git query fails
    """
    if not run_git(git_root, "rev-list", "--max-count=1", f"{upstream}..HEAD"):
        return 0
    status = _run(git_root, "reset", "--quiet", "--soft", "HEAD^")
    if status:
        return status
    try:
        relist_new_sprints(git_root, upstream)
    except (ValueError, OSError) as error:
        print(f"fusitask: {str(error).strip()}", _REFUSED, sep="\n", file=sys.stderr)
        return 1
    return _commit_again(git_root)


def _rebase(git_root: Path, *args: str) -> int:
    """Run `git rebase` with `args` at `git_root`. When it stops or the edits it set aside conflict, print how to go on.

    Return 0, or the status of the stop.

    Raises:
        GitError - a Git query fails
    """
    stash = find_commit(git_root, "refs/stash")
    status = _run(git_root, "rebase", *args)
    if status:
        _report_unresolved(git_root, _unmerged_files(git_root), True)
    # Git exits with status 0 when the edits conflict, and keeps them in a new stash entry.
    elif find_commit(git_root, "refs/stash") != stash:
        print("fusitask: your edits conflict with the new commits", file=sys.stderr)
        _report_unresolved(git_root, _unmerged_files(git_root), False)
        return 1
    return status


def _is_replaying(git_root: Path) -> bool:
    """Return whether a rebase that `_update()` started has stopped at `git_root`.

    Raises:
        GitError - a Git query fails
    """
    for name in ("done", "git-rebase-todo"):
        steps = git_root / run_git(git_root, "rev-parse", "--git-path", f"rebase-merge/{name}").removesuffix("\n")
        if steps.is_file() and any(line.startswith("exec ") and " --recommit " in line
                                   for line in steps.read_text(encoding="utf-8", errors="replace").splitlines()):
            return True
    return False


def _holds_edits(git_root: Path, unmerged: dict[str, dict[str, str]]) -> bool:
    """Return whether the newest stash entry holds the edits that a rebase set aside and then left `unmerged`.

    Raises:
        GitError - a Git query fails
    """
    if (find_commit(git_root, "refs/stash") is None
            or run_git(git_root, "log", "--walk-reflogs", "-1", "--format=%gs", "refs/stash") != "autostash\n"):
        return False
    records = list_paths(git_root, "--literal-pathspecs", "ls-tree", "-r", "refs/stash", "--", *unmerged)
    stashed = {path: details.split()[2] for details, path in (record.split("\t", 1) for record in records)}
    return stashed == {path: stages["3"] for path, stages in unmerged.items() if "3" in stages}


def _resume(git_root: Path) -> int:
    """Finish what an earlier `git publish` at `git_root` stopped at, with the user's fixes in the working tree.

    Commit a refused commit again and continue the rebase, or drop Git's copy of edits that conflicted. Do nothing
    without such a stop. Refuse files that still need the user, and unmerged files of a merge or rebase the user
    started, printing how to continue. Return 0, or the status of the refusal, stop, or failed command.

    Raises:
        GitError - a Git query fails
    """
    unmerged = _unmerged_files(git_root)
    replaying = _is_replaying(git_root)
    if not replaying and not unmerged:
        return 0
    if not replaying and not _holds_edits(git_root, unmerged):
        then = "run git publish again" if run_git(git_root, "branch", "--show-current").strip() else \
            "run git rebase --continue and git publish, or git rebase --abort to go back"
        print(f"fusitask: resolve the conflicts in these files and git add them. Then {then}:", *unmerged, sep="\n",
              file=sys.stderr)
        return 1
    if _report_unresolved(git_root, unmerged, replaying):
        return 1
    status = _run(git_root, "add", "-u")
    if status or not replaying:
        return status or _run(git_root, "stash", "drop")
    # A refused commit is in ORIG_HEAD, with its parent checked out.
    if find_commit(git_root, "ORIG_HEAD^") == head_commit(git_root):
        status = _commit_again(git_root)
    return status or _rebase(git_root, "--continue")


def _commit_edits(git_root: Path) -> int:
    """Commit every new and changed file at `git_root`, if any, through the hooks. Return 0 or the failed status.

    Raises:
        GitError - a Git query fails
    """
    status = _run(git_root, "add", "-A")
    if status or not list_paths(git_root, "diff", "--cached", "--name-only"):
        return status
    user = run_git(git_root, "config", "--default", "", "--get", "user.name").strip()
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return _run(git_root, "commit", "-m", f"update from {user} at {now}")


def _update(git_root: Path, branch: str, script: Path) -> int:
    """Fetch `origin` and move `branch`, checked out at `git_root`, onto its commits there, keeping uncommitted edits.

    Rebase the branch's own commits, each committed again by `script` `--recommit`. Before that, renumber the cards they
    add after the published ones, and commit the edits when `must_commit_first()`. Leave the branch alone when `origin`
    has no such branch or nothing new in it. Stop when a commit or the edits conflict with the new commits or a hook
    refuses a commit, printing how to continue. Return 0, or the status of the stop or failed command.

    Raises:
        ValueError - no usable tracking root, or a failed Git query
    """
    status = _run(git_root, "fetch", "origin")
    upstream = f"refs/remotes/origin/{branch}"
    if status or find_commit(git_root, upstream) is None:
        return status
    if not run_git(git_root, "rev-list", "--max-count=1", f"HEAD..{upstream}"):
        return 0
    if must_commit_first(git_root, upstream):
        status = _commit_edits(git_root)
        if status:
            return status
        renumber_cards(git_root, upstream)
    ahead = run_git(git_root, "rev-list", "--max-count=1", f"{upstream}..HEAD")
    replay = ("--exec", script_command(script, "--recommit", upstream)) if ahead else ()
    return _rebase(git_root, "--autostash", *replay, upstream)


def publish(git_root: Path, script: Path) -> int:
    """Commit every new and changed file of the repository at `git_root`, if any, and push the branch to `origin`.

    First finish what an earlier publish stopped at. Then take in the branch's new commits from `origin`, so the
    commit's hooks apply the edits to the current cards. `script`, the path of `fusitask.py`, commits the branch's own
    commits again on top of them. The push takes these too. Without that remote, only commit. Refuse a detached `HEAD`
    and stop where `_resume()` and `_update()` do, printing how to continue. Return 0, or the status of the first
    refusal, stop, or failed command.

    Raises:
        ValueError - no usable tracking root, or a failed Git query
    """
    status = _resume(git_root)
    if status:
        return status
    branch = run_git(git_root, "branch", "--show-current").strip()
    if not branch:
        print("fusitask: HEAD is not on a branch. During a rebase, git add the files you resolved and run "
              "git rebase --continue. Otherwise, run git switch <branch>. Then run git publish again", file=sys.stderr)
        return 1
    has_origin = "origin" in run_git(git_root, "remote").splitlines()
    status = _update(git_root, branch, script) if has_origin else 0
    if not status:
        status = _commit_edits(git_root)
    if not status and has_origin:
        status = _run(git_root, "push", "origin", "HEAD")
    return status
