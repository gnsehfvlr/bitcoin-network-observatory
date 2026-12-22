"""Online SQLite backup that includes committed WAL transactions."""
from __future__ import annotations

import os
import sqlite3
import time
from pathlib import Path


def main():
    source = Path(os.getenv("BNO_DB_PATH", "data/observatory.sqlite3"))
    if not source.is_file():
        raise FileNotFoundError(source)
    directory = Path(os.getenv("BNO_BACKUP_DIR", "backups"))
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"observatory-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}.sqlite3"
    if target.exists():
        raise FileExistsError(target)
    with (sqlite3.connect(f"file:{source.resolve().as_posix()}?mode=ro", uri=True) as current,
          sqlite3.connect(target) as backup):
        current.backup(backup)
        if backup.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise RuntimeError("Backup failed SQLite quick_check")
    print(f"Verified backup: {target} ({target.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
