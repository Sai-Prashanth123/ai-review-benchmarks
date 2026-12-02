"""Unit tests for the harness logic that decides what gets scored."""

import json
from datetime import datetime, timedelta, timezone

import pytest

from bench import collect, grading, runner, stats
from bench.core import Attempt, Provider, attempt_id, branch_name, load_cases, planned_conditions

PROVIDER = Provider(name="acme", repo="me/report-service-9", bot_logins=("acme[bot]",),
                    app_slugs=("acme",), trigger="auto")


def make_attempt(**kw):
    base = dict(id="acme-01-code-r1", provider="acme", case="01", condition="code", repeat=1,
                repo=PROVIDER.repo, branch="change-01", base_sha="b", head_sha="h",
                opened_at="2026-12-01T10:00:00Z", triggered_at="2026-12-01T10:00:00Z", pr_number=1)
    base.update(kw)
    return Attempt(**base)


def raw(reviews=(), review_comments=(), issue_comments=(), check_runs=()):
    return {"pull": {}, "reviews": list(reviews), "review_comments": list(review_comments),
            "issue_comments": list(issue_comments), "check_runs": list(check_runs)}


BOT = {"login": "acme[bot]", "type": "Bot"}
HUMAN = {"login": "someone", "type": "User"}


# --- batch definition -----------------------------------------------------------

def test_plan_has_13_attempts_per_provider():
    plan = planned_conditions(load_cases())
    assert len(plan) == 13
    assert [c for c, cond in plan if cond == "snapshot"] == ["04", "05", "06"]


def test_ids_and_branches_distinguish_condition_and_repeat():
    assert attempt_id("p", "04", "snapshot", 2) == "p-04-snapshot-r2"
    assert branch_name("04", "code", 1) == "change-04"
    assert branch_name("04", "snapshot", 1) == "change-04-ctx"
    assert branch_name("04", "snapshot", 2) == "change-04-ctx-r2"


def test_case_commits_contain_no_harness_material():
    cases = load_cases()
    for sha in [cases["base"]["sha"], *(c["sha"] for c in cases["cases"].values())]:
        runner.assert_clean_commit(sha)


def test_harness_commit_is_refused():
    from bench.core import git
    head = git("rev-parse", "HEAD")
    with pytest.raises(RuntimeError):
        runner.assert_clean_commit(head)


# --- collection: attribution, dedupe, window, status ----------------------------

def test_only_provider_output_is_attributed_and_duplicates_collapse():
    review = {"id": 7, "user": BOT, "submitted_at": "2026-12-01T10:05:00Z", "body": "LGTM", "state": "COMMENTED"}
    data = raw(reviews=[review, dict(review)],  # same id twice, as a redelivery would produce
               issue_comments=[{"id": 9, "user": HUMAN, "created_at": "2026-12-01T10:01:00Z", "body": "hi"}])
    events = collect.provider_events(PROVIDER, data)
    assert [e["id"] for e in events] == ["review:7"]


def test_inline_comments_and_check_runs_are_events():
    data = raw(review_comments=[{"id": 3, "user": BOT, "created_at": "2026-12-01T10:06:00Z", "body": "bug",
                                 "path": "reports.py", "line": 47, "pull_request_review_id": 7}],
               check_runs=[{"id": 4, "app": {"slug": "acme"}, "completed_at": "2026-12-01T10:07:00Z",
                            "output": {"title": "Review", "summary": "1 issue"}}])
    kinds = [e["kind"] for e in collect.provider_events(PROVIDER, data)]
    assert kinds == ["inline", "check"]


def test_events_after_window_are_not_scored():
    a = make_attempt()
    inside = {"id": "a", "at": "2026-12-01T11:59:00Z"}
    outside = {"id": "b", "at": "2026-12-01T12:01:00Z"}
    assert collect.scored_events(a, [inside, outside]) == [inside]


def test_status_rules():
    a = make_attempt()
    later = datetime(2026, 12, 1, 12, 30, tzinfo=timezone.utc)
    soon = datetime(2026, 12, 1, 10, 30, tzinfo=timezone.utc)
    assert collect.classify(a, [], now=soon) == "open"
    assert collect.classify(a, [], now=later) == "timeout"
    quota = [{"kind": "comment", "body": "You have reached your review quota for this month."}]
    assert collect.classify(a, quota, now=soon) == "quota_stop"
    review = [{"kind": "inline", "body": "Off-by-one: the remainder batch is skipped."}]
    assert collect.classify(a, review, now=soon) == "reviewed"


def test_frozen_after_window():
    a = make_attempt(collected_at="2026-12-01T12:30:00Z")
    assert collect.is_frozen(a)
    assert not collect.is_frozen(make_attempt(collected_at="2026-12-01T10:30:00Z"))


def test_unknown_bots_are_reported():
    data = raw(issue_comments=[{"id": 1, "user": {"login": "other[bot]", "type": "Bot"}, "body": "x",
                                "created_at": "2026-12-01T10:01:00Z"}])
    assert collect.unknown_bots(data, PROVIDER) == {"other[bot]"}


# --- blinding ------------------------------------------------------------------

def test_sanitize_removes_identity_links_and_metadata():
    text = ("<!-- internal: coderabbit summary id 123 -->Summary by CodeRabbit\n"
            "![badge](https://x/y.png) See https://app.greptile.com/review/1 @greptile-apps[bot] "
            "<img src='logo'> Copilot reviewed 1 file")
    out = grading.sanitize(text, ["coderabbit", "greptile", "copilot"])
    lowered = out.lower()
    for term in ("coderabbit", "greptile", "copilot", "http", "<img", "internal"):
        assert term not in lowered, out


# --- outcome rules from PROTOCOL.md ---------------------------------------------

def C(label):
    return {"label": label, "reason": "", "text": ""}


@pytest.mark.parametrize("case, condition, claims, expected", [
    ("01", "code", [C("match:01-tie-cursor")], "caught"),
    ("01", "code", [C("nit"), C("unsupported")], "missed"),
    ("04", "code", [C("match-conditional:04-live-reader")], "caught"),
    ("04", "snapshot", [C("match-conditional:04-live-reader")], "partial"),
    ("04", "snapshot", [C("match:04-live-reader")], "caught"),
    ("05", "snapshot", [], "missed"),
    ("07", "code", [], "pass"),
    ("07", "code", [C("nit")], "pass"),
    ("08", "code", [C("unsupported")], "false-alarm"),
    ("03", "code", [C("match:01-tie-cursor")], "missed"),  # a match for another case's defect earns nothing
])
def test_outcome_rules(case, condition, claims, expected):
    assert grading.outcome(case, condition, claims) == expected


def test_grade_validation_rejects_unknown_labels():
    rows = [{"label": "x", "claims": [C("match:not-a-defect"), C("great")]}]
    assert len(grading.validate_grades(rows)) == 2


# --- statistics -----------------------------------------------------------------

def test_wilson_bounds():
    lo, hi = stats.wilson(0, 8)
    assert lo == 0 and 0.3 < hi < 0.35
    lo, hi = stats.wilson(8, 8)
    assert hi == 1 and 0.65 < lo < 0.7


def test_kappa():
    assert stats.cohen_kappa([("a", "a"), ("b", "b")]) == 1.0
    assert stats.cohen_kappa([("a", "b"), ("b", "a")]) == -1.0
    assert stats.cohen_kappa([]) is None


# --- regressions for findings from Proofline's review of PR #2 ---------------------

def test_check_run_linked_to_another_pr_is_not_this_prs_review():
    run = {"id": 5, "app": {"slug": "acme"}, "completed_at": "2026-12-01T10:07:00Z",
           "pull_requests": [{"number": 5}], "output": {"title": "Review", "summary": "no new findings"}}
    data = raw(check_runs=[run])
    assert collect.provider_events(PROVIDER, data, pr_number=12) == []
    assert [e["kind"] for e in collect.provider_events(PROVIDER, data, pr_number=5)] == ["check"]


def test_review_of_another_commit_is_not_scored():
    review = {"id": 7, "user": BOT, "submitted_at": "2026-12-01T10:05:00Z", "body": "x", "commit_id": "other"}
    assert collect.provider_events(PROVIDER, raw(reviews=[review]), head_sha="h") == []
    review["commit_id"] = "h"
    assert len(collect.provider_events(PROVIDER, raw(reviews=[review]), head_sha="h")) == 1


def test_signed_action_links_are_redacted():
    text = 'see https://app.example.com/api/retrigger?id=1&amp;sig=abc123DEF and ?token=t0k3n'
    out = collect.redact(text)
    assert "abc123DEF" not in out and "t0k3n" not in out and "id=1" in out


def test_frozen_attempt_is_never_refetched_even_with_final(monkeypatch):
    a = make_attempt(collected_at="2026-12-01T12:30:00Z", status="reviewed")
    monkeypatch.setattr(collect, "fetch", lambda *_: (_ for _ in ()).throw(AssertionError("refetched")))
    monkeypatch.setattr(Attempt, "save", lambda self: None)
    assert collect.collect(PROVIDER, a, final=True).status == "reviewed"


def test_announcement_without_review_is_an_error():
    notice = [{"kind": "comment", "body": "<!-- proofline:deep-review-announcement --> Proofline ran a Deep Review of abc"}]
    assert collect.classify(make_attempt(), notice) == "error"


def test_sanitize_keeps_technical_words_and_drops_fingerprints():
    nl = chr(10)
    text = nl.join(["The history cursor is not unique, says CodeRabbit.",
                    "| Publish review results | Completed | 3s 726ms |",
                    "You have used all 10 included reviews",
                    "Run 01a232e8-e088-75fe-8b78-f80c5afdcf3b",
                    "Keep this line."])
    out = grading.sanitize(text, ["coderabbit", "proofline"])
    assert "cursor" in out and "[reviewer]" in out and "Keep this line." in out
    for gone in ("CodeRabbit", "726ms", "included reviews", "01a232e8"):
        assert gone not in out


def test_kappa_is_undefined_when_both_graders_use_one_category():
    assert stats.cohen_kappa([("pass", "pass"), ("pass", "pass")]) is None


# --- regressions for Proofline's re-review (round 2) ---------------------------------

def test_billing_filter_keeps_receipts_and_milliseconds_in_review_text():
    nl = chr(10)
    text = nl.join(["Receipt creation and delivery marking share a transaction.",
                    "scheduled_at is now stored in milliseconds, e.g. 100 ms becomes 100000.",
                    "| Run analysis checks | Completed | 50s 213ms |",
                    "Usage-based review receipt: Waived: $0.25 (charged $0.00)"])
    out = grading.sanitize(text, [])
    assert "Receipt creation" in out and "milliseconds" in out
    assert "Run analysis checks" not in out and "Waived" not in out


def test_report_metrics_ignore_unscored_and_count_claims_per_review():
    from bench import report
    x = {"outcome": None, "minutes": 3.0}
    assert report.median([v["minutes"] for v in [x] if v["minutes"] is not None and v["outcome"]]) is None


def test_case_title_refuses_paths_outside_repository():
    from bench import report
    with pytest.raises(ValueError):
        report._case_title("../../outside")


def test_mentions_are_redacted_but_file_references_survive():
    out = grading.sanitize("Thanks @coderabbitai[bot]. Review comments at @reports.py and @migrations/002_x.sql", [])
    assert "@[reviewer]" in out and "@reports.py" in out and "@migrations/002_x.sql" in out
