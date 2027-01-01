"""Reset the local demo SQLite database cleanly before an investor call (Step 7).

Preserves recorded evaluation matrices (e.g., data/ap_logging_matrix.json).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from harness.events import SQLiteEventLog  # noqa: E402


def main() -> None:
    raw = os.environ.get("HARNESS_DB_PATH", "data/harness.db")
    db_path = Path(raw)
    if not db_path.is_absolute():
        db_path = ROOT / db_path

    removed = []
    for candidate in (db_path, Path(f"{db_path}-wal"), Path(f"{db_path}-shm")):
        if candidate.exists():
            candidate.unlink()
            removed.append(candidate.name)

    db_path.parent.mkdir(parents=True, exist_ok=True)
    SQLiteEventLog(str(db_path))

    matrix = ROOT / "data" / "ap_logging_matrix.json"
    print(f"Reset complete: {db_path}")
    print(f"Removed files: {', '.join(removed) if removed else 'none (fresh DB created)'}")
    print(f"Matrix preserved: {matrix.exists()} ({matrix})")


if __name__ == "__main__":
    main()
