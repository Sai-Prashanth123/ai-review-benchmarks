"""Collect each provider's response verbatim and decide the attempt's terminal status.

Raw API payloads are stored unmodified under results/raw/<attempt>/ with their
sha256 recorded on the attempt, so every grade can be traced to the bytes GitHub
returned. Events are keyed by GitHub id, so polling twice or a webhook redelivery
never creates a second observation.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone

from .core import RAW, REVIEW_WINDOW_SECONDS, Attempt, Provider, api, load_attempts, now_iso, parse_ts

QUOTA_PATTERN = re.compile(
    r"(quota|rate.?limit|limit (has been )?reached|out of (review )?credits|insufficient credits|"
    r"trial (has )?(expired|ended)|upgrade (your|to)|usage limit|billing)", re.I)
STATUS_NOTICE = re.compile(r"(deep-review-announcement|ran a Deep Review of)", re.I)
ERROR_PATTERN = re.compile(r"(failed to review|review failed|encountered an error|something went wrong|could not finish this review|review incomplete)", re.I)


# Signed action links (e.g. a reviewer's one-click "retrigger" URL) are credentials, not evidence.
SIGNED = re.compile(r"((?:[?&]|&amp;)(?:sig|signature|token|hmac)=)[^&\s\"')\\]+", re.I)


def redact(text: str) -> str:
    return SIGNED.sub(r"\1REDACTED", text)


def _dump(attempt: Attempt, name: str, payload) -> None:
    folder = RAW / attempt.id
    folder.mkdir(parents=True, exist_ok=True)
    data = redact(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False)) + "\n"
    (folder / f"{name}.json").write_text(data, encoding="utf-8")
    attempt.raw_sha256[name] = hashlib.sha256(data.encode("utf-8")).hexdigest()


def fetch(provider: Provider, attempt: Attempt) -> dict:
    repo, n = attempt.repo, attempt.pr_number  # the repo the PR was opened in, even if config moved
    checks = api(f"repos/{repo}/commits/{attempt.head_sha}/check-runs?per_page=100", paginate=True)
    runs = [run for page in checks for run in page.get("check_runs", [])] if checks else []
    return {
        "pull": api(f"repos/{repo}/pulls/{n}"),
        "reviews": api(f"repos/{repo}/pulls/{n}/reviews?per_page=100", paginate=True),
        "review_comments": api(f"repos/{repo}/pulls/{n}/comments?per_page=100", paginate=True),
        "issue_comments": api(f"repos/{repo}/issues/{n}/comments?per_page=100", paginate=True),
        "check_runs": runs,
    }


def provider_events(provider: Provider, raw: dict, pr_number: int | None = None,
                    head_sha: str | None = None) -> list[dict]:
    """Flatten the provider's own output into timestamped events with stable ids."""
    logins = {login.lower() for login in provider.bot_logins}
    slugs = {slug.lower() for slug in provider.app_slugs}

    def mine(user):
        return bool(user) and user.get("login", "").lower() in logins

    events = []
    for r in raw["reviews"]:
        if head_sha and r.get("commit_id") and r["commit_id"] != head_sha:
            continue  # a review of a different revision
        if mine(r.get("user")) and r.get("submitted_at"):
            events.append({"id": f"review:{r['id']}", "kind": "review", "at": r["submitted_at"],
                           "body": r.get("body") or "", "url": r.get("html_url"), "review_id": r["id"],
                           "state": r.get("state")})
    for c in raw["review_comments"]:
        if head_sha and (c.get("original_commit_id") or c.get("commit_id")) not in (None, head_sha):
            continue
        if mine(c.get("user")):
            events.append({"id": f"review_comment:{c['id']}", "kind": "inline", "at": c["created_at"],
                           "body": c.get("body") or "", "url": c.get("html_url"), "path": c.get("path"),
                           "line": c.get("line") or c.get("original_line"),
                           "review_id": c.get("pull_request_review_id"),
                           "in_reply_to": c.get("in_reply_to_id")})
    for c in raw["issue_comments"]:
        if mine(c.get("user")):
            events.append({"id": f"issue_comment:{c['id']}", "kind": "comment", "at": c["created_at"],
                           "updated_at": c.get("updated_at"), "body": c.get("body") or "", "url": c.get("html_url")})
    for run in raw["check_runs"]:
        app = (run.get("app") or {}).get("slug", "").lower()
        linked = [p.get("number") for p in run.get("pull_requests") or []]
        if pr_number is not None and linked and pr_number not in linked:
            continue  # a check run on a shared commit that GitHub attributes to a different PR
        if app in slugs and run.get("completed_at"):
            out = run.get("output") or {}
            body = "\n\n".join(x for x in [out.get("title"), out.get("summary"), out.get("text")] if x)
            events.append({"id": f"check_run:{run['id']}", "kind": "check", "at": run["completed_at"],
                           "body": body, "url": run.get("html_url"), "conclusion": run.get("conclusion")})
    unique = {e["id"]: e for e in events}  # dedupe by GitHub id
    return sorted(unique.values(), key=lambda e: (e["at"], e["id"]))


def scored_events(attempt: Attempt, events: list[dict]) -> list[dict]:
    """Protocol: everything the provider posted within the window after the trigger.

    No commits are pushed and nobody replies after opening, so this is the
    provider's response to a single revision. Later output is stored, not scored.
    """
    start = parse_ts(attempt.triggered_at or attempt.opened_at)
    end = start.timestamp() + REVIEW_WINDOW_SECONDS
    return [e for e in events if start.timestamp() - 60 <= parse_ts(e["at"]).timestamp() <= end]


def unknown_bots(raw: dict, provider: Provider) -> set[str]:
    known = {login.lower() for login in provider.bot_logins}
    seen = set()
    for key in ("reviews", "review_comments", "issue_comments"):
        for item in raw[key]:
            user = item.get("user") or {}
            if user.get("type") == "Bot" and user.get("login", "").lower() not in known:
                seen.add(user["login"])
    return seen


def classify(attempt: Attempt, events: list[dict], now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    if events:
        text = "\n".join(e["body"] for e in events)
        if len(text) < 2000 and QUOTA_PATTERN.search(text) and not any(e["kind"] in ("inline",) for e in events):
            return "quota_stop"
        if ERROR_PATTERN.search(text) and not any(e["kind"] == "inline" for e in events):
            return "error"
        if all(STATUS_NOTICE.search(e["body"]) for e in events):
            return "error"  # the provider announced a review on this PR but delivered nothing
        return "reviewed"
    start = parse_ts(attempt.triggered_at or attempt.opened_at)
    if (now - start).total_seconds() > REVIEW_WINDOW_SECONDS:
        return "timeout"
    return "open"


def is_frozen(attempt: Attempt) -> bool:
    """A collection made after the window closed is final; later polls change nothing."""
    if not attempt.collected_at or not (attempt.triggered_at or attempt.opened_at):
        return False
    start = parse_ts(attempt.triggered_at or attempt.opened_at).timestamp()
    return parse_ts(attempt.collected_at).timestamp() > start + REVIEW_WINDOW_SECONDS


def collect(provider: Provider, attempt: Attempt, final=False) -> Attempt:
    if attempt.pr_number is None or attempt.status in ("excluded", "unattempted") or is_frozen(attempt):
        return attempt  # frozen means final: even --final never refetches a closed window
    raw = fetch(provider, attempt)
    for name, payload in raw.items():
        _dump(attempt, name, payload)
    head_now = (raw.get("pull") or {}).get("head", {}).get("sha")
    if head_now and head_now != attempt.head_sha:
        note = f"PR head moved to {head_now}; PR-level comments are ambiguous, attempt invalid"
        if note not in attempt.notes:
            attempt.notes.append(note)
        attempt.status = "error"
        attempt.collected_at = now_iso(); attempt.save()
        return attempt
    events = provider_events(provider, raw, attempt.pr_number, attempt.head_sha)
    scored = scored_events(attempt, events)
    _dump(attempt, "scored_events", scored)
    attempt.event_ids = [e["id"] for e in scored]
    attempt.first_response_at = scored[0]["at"] if scored else None
    status = classify(attempt, scored)
    attempt.status = "timeout" if (status == "open" and final) else status
    for login in sorted(unknown_bots(raw, provider)):
        note = f"unrecognized bot on PR: {login}"
        if note not in attempt.notes:
            attempt.notes.append(note)
    attempt.collected_at = now_iso()
    attempt.save()
    return attempt


def rescore(providers: dict, final_after=None) -> list[tuple[str, str, str, int, int]]:
    """Re-derive scored events and status for every collected attempt from the raw files already on disk.

    No network calls: this is how a fix to attribution rules is applied to frozen evidence. Raw files
    are rewritten only to redact signed links; their new sha256 is recorded with a note.
    """
    changes = []
    for attempt in load_attempts():
        folder = RAW / attempt.id
        if attempt.pr_number is None or not (folder / "pull.json").exists():
            continue
        raw = {}
        for name in ("pull", "reviews", "review_comments", "issue_comments", "check_runs", "scored_events"):
            path = folder / f"{name}.json"
            if not path.exists():
                continue
            text = path.read_text(encoding="utf-8")
            clean = redact(text)
            if clean != text:
                path.write_text(clean, encoding="utf-8")
                attempt.raw_sha256[name] = hashlib.sha256(clean.encode("utf-8")).hexdigest()
                note = "raw files: signed action links redacted (sha256 recomputed after redaction)"
                if note not in attempt.notes:
                    attempt.notes.append(note)
            raw[name] = json.loads(clean)
        if attempt.status in ("excluded", "unattempted"):
            attempt.save()
            continue
        before_status, before_n = attempt.status, len(attempt.event_ids)
        head_then = (raw.get("pull") or {}).get("head", {}).get("sha")
        if head_then and head_then != attempt.head_sha:
            # Same rule as live collection: a moved head makes PR-level comments ambiguous.
            attempt.status = "error"
            attempt.save()
            continue
        events = provider_events(providers[attempt.provider], raw, attempt.pr_number, attempt.head_sha)
        scored = scored_events(attempt, events)
        _dump(attempt, "scored_events", scored)
        attempt.event_ids = [e["id"] for e in scored]
        attempt.first_response_at = scored[0]["at"] if scored else None
        # classify() returns "open" while the window is still running; only a closed window becomes timeout.
        attempt.status = classify(attempt, scored, now=final_after)
        if (attempt.status, len(attempt.event_ids)) != (before_status, before_n):
            changes.append((attempt.id, before_status, attempt.status, before_n, len(attempt.event_ids)))
        attempt.save()
    return changes
