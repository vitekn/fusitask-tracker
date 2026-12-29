#!/usr/bin/env python3
"""Create a project with its three sprint lists and an empty backlog sprint.

Run it inside the checkout that owns the tracker: python3 create-project.py FOO. The tracker is the configured
fusitask.trackingRoot, or --tracking-root relative to the Git root.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "fusitask" / "src"))

from fusitask.code_migration import check_code_version  # noqa: E402
from fusitask.create_project import create_project  # noqa: E402
from fusitask.git import GitError, repository_root  # noqa: E402
from fusitask.hooks import tracking_root  # noqa: E402


def main() -> int:
    """Create the command-line project in the tracker of the current Git checkout and print its card path.

    Return 1 outside a Git checkout, for an existing project or a tracker at another code version, or for a bad code,
    tracking root, or configuration.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("code", help="The project code, such as FOO. It becomes PROJECT-FOO.")
    parser.add_argument("--tracking-root", help="The tracker directory, relative to the Git root. "
                        "Defaults to the configured fusitask.trackingRoot.")
    args = parser.parse_args()
    try:
        git_root = repository_root(Path())
    except GitError as error:
        print(f"Run create-project.py inside the Git checkout that owns the tracker: {error.stderr}", file=sys.stderr)
        return 1
    try:
        root = tracking_root(git_root, args.tracking_root)
        check_code_version(root)
        project = create_project(root, args.code)
    except FileExistsError as error:
        print(f"The project already exists: {error.filename}", file=sys.stderr)
        return 1
    except (ValueError, OSError) as error:
        print(error, file=sys.stderr)
        return 1
    print(project)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
