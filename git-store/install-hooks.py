#!/usr/bin/env python3
"""Install the Fusitask Git hooks in the repository that owns a tracker.

Run it from the owning checkout: python3 install-hooks.py --tracking-root <path>. The path is relative to the Git root.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

GIT_STORE = Path(__file__).resolve().parent
SOURCE = GIT_STORE / "fusitask" / "src"
# Hooks enabled by hand point core.hooksPath at this directory. They are the same hooks, so they are not kept.
ENTRY_HOOKS = GIT_STORE / "hooks"
sys.path.insert(0, str(SOURCE))

from fusitask import __version__  # noqa: E402
from fusitask.configuration import load_configuration  # noqa: E402
from fusitask.git import GitError, run_git, script_command  # noqa: E402
from fusitask.hooks import HOOKS, publish_alias, tracking_root  # noqa: E402

DISPATCHER = '''"""Run the previous hook of this name, then the Fusitask hook. Written by install-hooks.py."""

import os
from pathlib import Path
import subprocess
import sys

PREVIOUS = {previous!r}
SOURCE = {source!r}

name, args = sys.argv[1], sys.argv[2:]
if PREVIOUS:
    hook = Path(PREVIOUS) / name
    if hook.is_file() and os.access(hook, os.X_OK):
        # Windows cannot start a script. The sh of Git for Windows does, with the program its shebang line names.
        command = ["sh", "-c", 'exec "$0" "$@"', hook.as_posix()] if os.name == "nt" else [str(hook)]
        status = subprocess.run([*command, *args]).returncode
        if status:
            raise SystemExit(status)
sys.path.insert(0, SOURCE)
from fusitask.hooks import run_hook  # noqa: E402

raise SystemExit(run_hook(name, args))
'''


class InstallError(Exception):
    """A refusal reported to the user. The installer changed nothing."""


def _git(cwd: Path, *args: str) -> str:
    """Run `git` with `args` in `cwd` and return its stripped stdout.

    Raises:
        InstallError - git fails
    """
    try:
        return run_git(cwd, *args).strip()
    except GitError as error:
        raise InstallError(str(error)) from None


def _config(git_root: Path, name: str) -> str | None:
    """Return the value of `name` in the repository-local Git config of `git_root`, or None when unset or empty."""
    try:
        return run_git(git_root, "config", "--local", "--get", name).strip() or None
    except GitError:
        return None


def _hook_names(directory: Path) -> set[str]:
    """Return the names of the executable hooks in a directory, without Git's samples."""
    if not directory.is_dir():
        return set()
    return {path.name for path in directory.iterdir()
            if path.is_file() and os.access(path, os.X_OK) and not path.name.endswith(".sample")}


def _tracking_root(git_root: Path, option: str) -> Path:
    """Return the tracker directory `option`, relative to `git_root`, resolved.

    Raises:
        InstallError - a path `tracking_root()` refuses, or one without a valid `CONFIG` directory
    """
    try:
        root = tracking_root(git_root, option)
    except ValueError as error:
        raise InstallError(str(error)) from None
    try:
        load_configuration(root)
    except (ValueError, OSError) as error:
        raise InstallError(f"The tracking root {option} needs a valid CONFIG directory\n{str(error).strip()}") from None
    return root


def _previous_hooks(git_root: Path, common_dir: Path, hooks_dir: Path) -> Path | None:
    """Return the hooks directory to keep running, or raise InstallError when two candidates compete."""
    current = _config(git_root, "core.hooksPath")
    recorded = _config(git_root, "fusitask.previousHooksPath")
    if current is None:
        default = common_dir / "hooks"
        return default if _hook_names(default) else None
    current_path = (git_root / current).resolve()
    if current_path in (hooks_dir, ENTRY_HOOKS):
        return Path(recorded) if recorded else None
    if recorded and Path(recorded) != current_path:
        raise InstallError(f"core.hooksPath is {current}, but fusitask.previousHooksPath still runs {recorded}. "
                           "Set core.hooksPath back or unset fusitask.previousHooksPath, then run the installer again")
    return current_path


def install(cwd: Path, option: str | None, publish: bool = False) -> tuple[Path, Path]:
    """Install the hooks for the repository owning `cwd`, and `git publish` when `publish` is set.

    Write the dispatcher and one script per hook, keeping earlier hooks running first, and set `core.hooksPath`,
    `fusitask.trackingRoot`, and `fusitask.previousHooksPath`. `option` defaults to the configured tracking root, or
    `.`. Return the tracking root and the hooks directory.

    Raises:
        InstallError - git fails, a bad tracking root, or competing previous hooks
    """
    git_root = Path(_git(cwd, "rev-parse", "--show-toplevel")).resolve()
    if option is None:
        option = _config(git_root, "fusitask.trackingRoot") or "."
    root = _tracking_root(git_root, option)
    common_dir = (git_root / _git(git_root, "rev-parse", "--git-common-dir")).resolve()
    hooks_dir = common_dir / "hooks" / "fusitask"
    previous = _previous_hooks(git_root, common_dir, hooks_dir)

    hooks_dir.mkdir(parents=True, exist_ok=True)
    dispatcher = hooks_dir / "dispatch.py"
    dispatcher.write_text(DISPATCHER.format(previous=str(previous) if previous else None, source=str(SOURCE)),
                          encoding="utf-8")
    names = set(HOOKS) | (_hook_names(previous) if previous else set())
    # On Windows, every file counts as executable, the dispatcher too.
    for stale in _hook_names(hooks_dir) - names - {dispatcher.name}:
        (hooks_dir / stale).unlink()
    command = script_command(dispatcher)
    for name in sorted(names):
        hook = hooks_dir / name
        # With a Windows line ending, sh would add a carriage return to the last argument.
        hook.write_text(f'#!/bin/sh\nexec {command} {name} "$@"\n', encoding="utf-8", newline="\n")
        hook.chmod(0o755)

    _git(git_root, "config", "--local", "core.hooksPath", str(hooks_dir))
    _git(git_root, "config", "--local", "fusitask.trackingRoot", Path(os.path.relpath(root, git_root)).as_posix())
    if previous:
        _git(git_root, "config", "--local", "fusitask.previousHooksPath", str(previous))
    elif _config(git_root, "fusitask.previousHooksPath"):
        _git(git_root, "config", "--local", "--unset", "fusitask.previousHooksPath")
    if publish:
        _git(git_root, "config", "--local", "alias.publish", publish_alias())
    return root, hooks_dir


def main() -> int:
    """Install from the current directory with the command-line options and print the result. Return 1 on a refusal."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tracking-root", help="The tracker directory, relative to the Git root. "
                        "Defaults to the configured fusitask.trackingRoot, or . on a fresh install.")
    parser.add_argument("--publish", action="store_true", help="Also define \"git publish\", which takes in the "
                        "branch's new commits from origin, commits every new and changed file in the repository, if "
                        "any, as \"update from <user.name> at <UTC time>\", and pushes the branch. Without that "
                        "remote, it only commits.")
    args = parser.parse_args()
    try:
        root, hooks_dir = install(Path.cwd(), args.tracking_root, args.publish)
    except InstallError as error:
        print(error, file=sys.stderr)
        return 1
    print(f"Installed Fusitask hooks {__version__} for the tracking root {root} in {hooks_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
