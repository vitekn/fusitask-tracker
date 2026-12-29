"""Validate this checkout's task-tracking directory."""

from pathlib import Path
import sys


def main() -> int:
    """Check this repository's `task-tracking/` and print each problem and the totals. Return 1 on problems."""
    source_root = Path(__file__).resolve().parent
    repository_root = source_root.parents[3]
    sys.path.insert(0, str(source_root))
    from fusitask.validate import validate_cards

    count, diagnostics = validate_cards(repository_root / "task-tracking")
    for message in diagnostics:
        print(message)
    print(f"{count} cards, {len(diagnostics)} diagnostics")
    return int(bool(diagnostics))


if __name__ == "__main__":
    raise SystemExit(main())
