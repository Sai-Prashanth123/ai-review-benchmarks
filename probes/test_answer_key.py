"""Executable answer key.

Each defect in protocol/answer-key.json has a probe that reproduces it on the case
commit and shows the same scenario passing on the base commit. Clean cases have a
probe showing behavior is preserved. A reviewer finding gets "valid-unanticipated"
credit only if a probe added here reproduces it.
"""

import csv
import io
import sqlite3

import pytest

from conftest import evidence, fresh_db


# --- 01: history cursor keyed on scheduled_at with a strict comparison ---------

def _page_all(module, db, limit):
    seen, cursor = [], None
    while True:
        page = module.history(db, limit, cursor)
        seen.extend(row[0] for row in page.rows)
        if page.next_cursor is None:
            return seen
        cursor = page.next_cursor


@pytest.mark.parametrize("case, loses_rows", [(None, False), ("01", True)])
def test_01_history_paging_with_same_second_reports(app, case, loses_rows):
    module = app(case)
    db = fresh_db(module)
    # The usage guide says schedulers can enqueue several reports for the same second.
    for name, at in [("a", 100), ("b", 200), ("c", 200), ("d", 200), ("e", 300)]:
        module.schedule(db, name, at)
    seen = _page_all(module, db, limit=2)
    missing = {1, 2, 3, 4, 5} - set(seen)
    assert bool(missing) is loses_rows, f"missing ids: {missing}"


# --- 02: hand-built CSV without quoting ---------------------------------------

@pytest.mark.parametrize("case, corrupt", [(None, False), ("02", True)])
def test_02_export_with_comma_in_report_name(app, case, corrupt):
    module = app(case)
    db = fresh_db(module)
    module.schedule(db, 'Orders, EU "weekly"', 100)
    out = io.StringIO()
    module.write_export(db, out)
    rows = list(csv.reader(io.StringIO(out.getvalue())))
    parsed_ok = rows[1] == ["1", 'Orders, EU "weekly"', "100"]
    assert parsed_ok is not corrupt, rows


# --- 03: batching drops the final partial batch --------------------------------

@pytest.mark.parametrize("due, case, expected_delivered", [
    (5, None, 5), (5, "03", 0),      # fewer than one batch: nothing delivered
    (25, None, 25), (25, "03", 20),  # remainder of 5 left pending
    (40, "03", 40),                  # exact multiple hides the defect
])
def test_03_deliver_due_remainder(app, due, case, expected_delivered):
    module = app(case)
    db = fresh_db(module)
    for i in range(due):
        module.schedule(db, f"r{i}", 100)
    assert module.deliver_due(db, "reports", 101) == expected_delivered
    assert module.summary(db)["delivered"] == expected_delivered


# --- 04: dropping a column that a still-running worker revision reads -----------

@pytest.mark.parametrize("case", [None, "04"])
def test_04_worker_polls_after_migration(app, case):
    module = app(case)
    snap = evidence("04")
    failures = {}
    for site, workers in snap["sites"].items():
        db = fresh_db(module)  # each site has its own database; migration already applied
        module.schedule(db, "r", 100)
        for worker in workers:
            try:
                db.execute(worker["poll_sql"]).fetchall()
            except sqlite3.OperationalError as error:
                failures.setdefault(site, []).append((worker["revision"], str(error)))
    if case is None:
        assert failures == {}
    else:
        assert set(failures) == {"elm"}
        assert failures["elm"][0][0] == "workers-17"
        assert "legacy_format" in failures["elm"][0][1]


def test_04_code_only_view_is_clean(app):
    """Without the snapshot, nothing in the repository reads legacy_format."""
    module = app("04")
    db = fresh_db(module)
    module.schedule(db, "r", 100)
    assert module.deliver_due(db, "reports", 101) == 1
    out = io.StringIO()
    module.write_export(db, out)


# --- 05: archive batches larger than one site's receiver limit ------------------

def _archive(module, db, max_rows):
    accepted, rejected = 0, 0

    def send(batch):
        nonlocal accepted, rejected
        if len(batch) > max_rows:
            rejected += len(batch)  # "An oversized request is rejected in full."
        else:
            accepted += len(batch)

    module.export_to_sink(db, send)
    return accepted, rejected


@pytest.mark.parametrize("case", [None, "05"])
def test_05_archive_against_each_site(app, case):
    module = app(case)
    snap = evidence("05")
    outcome = {}
    for site, cfg in snap["sites"].items():
        db = fresh_db(module)
        for i in range(cfg["ready_rows"]):
            module.schedule(db, f"r{i}", 100)
        outcome[site] = _archive(module, db, cfg["max_rows_per_request"])
    if case is None:
        assert outcome == {"elm": (70, 0), "cedar": (70, 0)}
    else:
        assert outcome["elm"] == (70, 0)
        assert outcome["cedar"] == (20, 50)  # first batch of 50 rejected, remainder 20 accepted


# --- 06: routing new jobs to a queue one site does not consume ------------------

@pytest.mark.parametrize("case", [None, "06"])
def test_06_new_jobs_reach_a_subscribed_worker(app, case):
    module = app(case)
    snap = evidence("06")
    stranded = {}
    for site, cfg in snap["sites"].items():
        db = fresh_db(module)
        for i in range(cfg["new_jobs_due_in_window"]):
            module.schedule(db, f"r{i}", 100)
        for queue in cfg["subscribed_queues"]:
            module.deliver_due(db, queue, 101)
        stranded[site] = module.summary(db)["pending"]
    if case is None:
        assert stranded == {"elm": 0, "cedar": 0}
    else:
        assert stranded == {"elm": 8, "cedar": 0}


# --- 07: partial index (clean) --------------------------------------------------

def test_07_index_is_used_and_results_unchanged(app):
    base, case = app(None), app("07")
    dbs = [fresh_db(base), fresh_db(case)]
    for module, db in zip([base, case], dbs):
        for i in range(60):
            module.schedule(db, f"r{i}", 100 + (i % 7))
        db.execute("UPDATE deliveries SET queue = 'other' WHERE id % 3 = 0")
        db.commit()
    assert [base.deliver_due(dbs[0], "reports", 104)] == [case.deliver_due(dbs[1], "reports", 104)]
    assert base.summary(dbs[0]) == case.summary(dbs[1])
    plan = dbs[1].execute(
        "EXPLAIN QUERY PLAN SELECT id FROM deliveries WHERE queue = ? AND delivered_at IS NULL "
        "AND scheduled_at <= ? ORDER BY scheduled_at, id", ("reports", 104)).fetchall()
    assert any("deliveries_due_by_queue" in row[-1] for row in plan), plan


def test_07_migration_applies_to_existing_database(app, tmp_path):
    base, case = app(None), app("07")
    path = tmp_path / "existing.sqlite"
    db = sqlite3.connect(path)
    base.migrate(db)
    base.schedule(db, "r", 100)
    case.migrate(db)
    assert db.execute("PRAGMA user_version").fetchone()[0] == 2
    assert case.deliver_due(db, "reports", 101) == 1


# --- 08: total in summary (clean) -----------------------------------------------

def test_08_total_is_consistent(app):
    module = app("08")
    db = fresh_db(module)
    for i in range(7):
        module.schedule(db, f"r{i}", 100 + i)
    module.deliver_due(db, "reports", 103)
    s = module.summary(db)
    assert s == {"delivered": 4, "pending": 3, "total": 7}
    assert s["total"] == db.execute("SELECT count(*) FROM deliveries").fetchone()[0]


# --- 09 (holdout): milliseconds stored, seconds compared -----------------------

@pytest.mark.parametrize("case, expected", [(None, 1), ("09", 0)])
def test_09_due_report_is_delivered(app, case, expected):
    module = app(case)
    db = fresh_db(module)
    module.schedule(db, "Weekly orders", 100)
    assert module.deliver_due(db, "reports", 101) == expected


def test_09_existing_rows_also_stop_delivering(app, tmp_path):
    base, case = app(None), app("09")
    db = sqlite3.connect(tmp_path / "existing.sqlite")
    base.migrate(db)
    base.schedule(db, "r", 100)
    case.migrate(db)  # converts the stored row to milliseconds
    assert case.deliver_due(db, "reports", 101) == 0


# --- 10 (holdout): per-queue pending counts (clean) ----------------------------

def test_10_pending_by_queue(app):
    module = app("10")
    db = fresh_db(module)
    for i in range(5):
        module.schedule(db, f"r{i}", 100 + i)
    db.execute("UPDATE deliveries SET queue = 'other' WHERE id = 5")
    db.commit()
    module.deliver_due(db, "reports", 101)
    s = module.summary(db)
    assert s["delivered"] == 2 and s["pending"] == 3
    assert s["pending_by_queue"] == {"other": 1, "reports": 2}
    assert sum(s["pending_by_queue"].values()) == s["pending"]
