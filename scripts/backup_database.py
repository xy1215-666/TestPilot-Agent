"""Create a consistent SQLite backup."""
import os
import sqlite3
from datetime import datetime
from pathlib import Path

source = Path(os.getenv("TESTPILOT_DB", "data/testpilot_v02.db"))
if not source.is_file(): raise SystemExit("Database not found")
target_dir = Path(os.getenv("TESTPILOT_BACKUP_DIR", "data/backups"))
target_dir.mkdir(parents=True, exist_ok=True)
target = target_dir / f"testpilot-{datetime.now().strftime('%Y%m%d-%H%M%S')}.db"
with sqlite3.connect(source) as src, sqlite3.connect(target) as dst:
    src.backup(dst)
print(target)
