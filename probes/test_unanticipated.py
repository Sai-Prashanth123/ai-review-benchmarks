"""Probes for findings that reviewers raised and the answer key did not list.

PROTOCOL.md: a claim earns `valid-unanticipated` only if a probe here reproduces it.
These were written during adjudication, after grading, and are labeled as such.
"""

import sqlite3
import threading

import pytest

from conftest import fresh_db


class Interleave:
    """Wrap a sqlite3 connection and pause after a chosen statement so another
    connection can act there. This makes a race deterministic."""

    def __init__(self, db, pause_after, at_pause):
        self.db, self.pause_after, self.at_pause, self.fired = db, pause_after, at_pause, False

    def execute(self, sql, *args):
        cur = self.db.execute(sql, *args)
        if not self.fired and self.pause_after in sql:
            self.fired = True
            rows = cur.fetchall()
            self.at_pause()
            return _Rows(rows)
        return cur

    def __getattr__(self, name):
        return getattr(self.db, name)

    def __enter__(self):
        return self.db.__enter__()

    def __exit__(self, *exc):
        return self.db.__exit__(*exc)


class _Rows:
    def __init__(self, rows):
        self.rows = rows

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return self.rows


@pytest.fixture
def connect():
    """sqlite3.connect that closes every connection when the test ends."""
    opened = []

    def _connect(path):
        conn = sqlite3.connect(path)
        opened.append(conn)
        return conn

    yield _connect
    for conn in opened:
        conn.close()


def _v1_database(app, path):
    base = app(None)
    db = sqlite3.connect(path)
    base.migrate(db)
    base.schedule(db, "r", 100)
    db.close()


# --- U1: migrate() reads user_version before it takes the write lock -------------

@pytest.mark.parametrize("case, symptom", [
    ("04", "no such column"),       # second DROP COLUMN fails: the command aborts
    ("07", "already exists"),       # second CREATE INDEX fails: the command aborts
])
def test_u1_concurrent_migrate_aborts_second_process(app, tmp_path, connect, case, symptom):
    module = app(case)
    path = tmp_path / "shared.sqlite"
    _v1_database(app, path)
    first, second = connect(path), connect(path)
    # The second process reads version 1, then the first process migrates fully,
    # then the second process continues with its stale version.
    racer = Interleave(second, "PRAGMA user_version", lambda: module.migrate(first))
    with pytest.raises(sqlite3.OperationalError, match=symptom):
        module.migrate(racer)


def test_u1_concurrent_migrate_applies_09_twice(app, tmp_path, connect):
    module = app("09")
    path = tmp_path / "shared.sqlite"
    _v1_database(app, path)
    first, second = connect(path), connect(path)
    racer = Interleave(second, "PRAGMA user_version", lambda: module.migrate(first))
    module.migrate(racer)  # no error: the UPDATE simply runs a second time
    assert first.execute("SELECT scheduled_at FROM deliveries").fetchone()[0] == 100 * 1000 * 1000


def test_u1_race_is_pre_existing_in_base(app, tmp_path, connect):
    """The same interleaving also re-runs migration 001 on the base app. The race
    belongs to migrate(), so any PR adding a migration exposes it."""
    module = app(None)
    path = tmp_path / "fresh.sqlite"
    first, second = connect(path), connect(path)
    racer = Interleave(second, "PRAGMA user_version", lambda: module.migrate(first))
    with pytest.raises(sqlite3.OperationalError, match="already exists"):
        module.migrate(racer)


# --- U2: case 10 reads the total and the per-queue counts in two statements ------

def test_u2_summary_counts_can_disagree(app, tmp_path, connect):
    module = app("10")
    path = tmp_path / "live.sqlite"
    reader = connect(path)
    module.migrate(reader)
    for i in range(3):
        module.schedule(reader, f"r{i}", 100)
    writer = connect(path)
    # A worker delivers one job between the summary's two SELECTs.
    racer = Interleave(reader, "count(*) - count(delivered_at)",
                       lambda: module.deliver_due(writer, "reports", 101) and None)
    s = module.summary(racer)
    assert s["pending"] == 3 and sum(s["pending_by_queue"].values()) == 0
