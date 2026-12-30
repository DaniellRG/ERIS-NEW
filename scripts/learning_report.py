"""Print what the learning log holds: totals, friction rates and daily counts.

    python scripts/learning_report.py [--days N] [--dir PATH]

Read-only: it never writes to the log.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import learning_eval, learning_log  # noqa: E402


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Summarize ERIS's learning log.")
    parser.add_argument("--days", type=int, default=14, help="days to list (default 14)")
    parser.add_argument("--dir", type=Path, default=None,
                        help="log folder (default memory/learning)")
    args = parser.parse_args(argv)
    events = learning_log.read_events(args.dir)
    print(learning_eval.report(events, days=args.days))
    return 0


if __name__ == "__main__":
    sys.exit(main())
