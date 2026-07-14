import os
import sqlite3
import subprocess
import sys
from pathlib import Path


def test_alembic_upgrade_on_clean_database(tmp_path):
    root = Path(__file__).resolve().parents[1]
    database = tmp_path / "alembic-clean.db"
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite:///{database.as_posix()}"
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT name FROM heroes").fetchall() == [("Thor",)]
        revision = connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]
        assert revision == "20260714_0002"
