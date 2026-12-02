"""Blinding, grader packets, outcome rules, agreement and adjudication."""

from __future__ import annotations

import json
import random
import re
import secrets
from collections import Counter
from pathlib import Path

from .core import GRADING, RAW, ROOT, load_answer_key, load_attempts, load_cases, load_providers

BLIND = GRADING / "blind"
MAP = GRADING / "blind-map.json"   # label -> attempt id; graders are never given this file
MAX_ITEM_CHARS = 12000
SCORED_STATUSES = {"reviewed"}
LABELS = ("match", "match-conditional", "valid-unanticipated", "duplicate", "nit", "unsupported")


# ---------------------------------------------------------------- blinding

def identity_terms() -> list[str]:
    """Names that identify a reviewer *in this benchmark*: its product name, bot logins, app slugs and
    every run repository it used. Generic words are deliberately absent ("cursor" is a pagination term
    in case 01, so redacting the Cursor product name would corrupt the evidence graders need)."""
    terms = {"code rabbit", "github copilot"}
    for p in load_providers().values():
        terms.add(p.name.lower())
        terms.update(login.lower().replace("[bot]", "") for login in p.bot_logins)
        terms.update(slug.lower() for slug in p.app_slugs)
        terms.add(p.repo.split("/")[1].lower())
    for a in load_attempts():  # repositories used by earlier runs, not just the current config
        terms.add(a.repo.split("/")[1].lower())
    return sorted((t for t in terms if t), key=len, reverse=True)


def _term_pattern(term: str) -> re.Pattern:
    return re.compile(r"(?<![\w-])" + re.escape(term) + r"(?![\w-])", re.I)


# Lines that are product metadata, never review content. Deliberately narrow: this app has a `receipts`
# table and case 09 is about milliseconds, so "receipt" or "ms" alone must NOT remove a line.
NON_REVIEW_LINE = re.compile(
    r"(limit details|included reviews|usage-based review|review receipt|waived:|charged \$|review credits?\b"
    r"|billing|your plan|free trial|during trial"
    r"|\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"          # run / review UUIDs
    r"|^\s*\|.*\|\s*(completed|running|failed|skipped)\s*\|.*\|\s*$"              # step-timing table rows
    r"|recorded elapsed|time taken)", re.I)


def sanitize(text: str, terms: list[str]) -> str:
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)                  # hidden bot metadata
    text = re.sub(r"<img[^>]*>", "", text, flags=re.I)                   # logos and badges
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)                     # markdown images
    text = re.sub(r"\[([^\]]*)\]\((https?://[^)]*)\)", r"\1 [link]", text)
    text = re.sub(r"https?://\S+", "[link]", text)
    # usage/billing lines, run ids and timing tables fingerprint a product; they are never review content
    text = "\n".join(l for l in text.splitlines() if not NON_REVIEW_LINE.search(l))
    # @mentions identify reviewers; "@reports.py" or "@migrations/002_x.sql" are file references and stay.
    text = re.sub(r"@[\w-]+(\[bot\])?(?![\w./-])", "@[reviewer]", text)
    for term in terms:
        text = _term_pattern(term).sub("[reviewer]", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) > MAX_ITEM_CHARS:
        text = text[:MAX_ITEM_CHARS] + "\n[truncated by harness]"
    return text


def blind(seed: int | None = None) -> list[Path]:
    """Write one anonymized packet per scored attempt. Known attempts keep their label; new labels are
    unique, and reproducible when a seed is given."""
    terms = identity_terms()
    BLIND.mkdir(parents=True, exist_ok=True)
    existing = json.loads(MAP.read_text()) if MAP.exists() else {}
    by_attempt = {v: k for k, v in existing.items()}
    rng = random.Random(seed) if seed is not None else None
    written = []
    for attempt in load_attempts():
        if attempt.status not in SCORED_STATUSES:
            continue
        label = by_attempt.get(attempt.id)
        while label is None or (label in existing and existing[label] != attempt.id):
            label = f"{rng.getrandbits(24):06x}" if rng else secrets.token_hex(3)
        existing[label] = attempt.id
        events = json.loads((RAW / attempt.id / "scored_events.json").read_text(encoding="utf-8"))
        items = []
        for i, e in enumerate(events, 1):
            text = sanitize(e["body"], terms)
            if not text:
                continue
            item = {"item": f"{label}.{i}", "kind": e["kind"], "text": text}
            if e.get("path"):
                item["location"] = f"{e['path']}:{e.get('line')}"
            items.append(item)
        packet = {"label": label, "case": attempt.case, "condition": attempt.condition, "items": items}
        path = BLIND / f"{label}.json"
        path.write_text(json.dumps(packet, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        written.append(path)
    scored = {a.id for a in load_attempts() if a.status in SCORED_STATUSES}
    for label, aid in list(existing.items()):  # attempts no longer scored lose their packet
        if aid not in scored:
            (BLIND / f"{label}.json").unlink(missing_ok=True)
    MAP.write_text(json.dumps(dict(sorted(existing.items())), indent=2) + "\n")
    return written


def leak_check(paths=None) -> list[str]:
    """Return any identity term still visible in the given (default: all) blinded packets."""
    patterns = [(t, _term_pattern(t)) for t in identity_terms()]
    leaks = []
    for path in sorted(paths or BLIND.glob("*.json")):
        body = Path(path).read_text(encoding="utf-8")
        leaks += [f"{Path(path).name}: {t}" for t, pat in patterns if pat.search(body)]
    return leaks


def grader_order(grader: str) -> list[str]:
    labels = sorted(p.stem for p in BLIND.glob("*.json"))
    random.Random(f"order-{grader}").shuffle(labels)
    return labels


# ---------------------------------------------------------------- outcome rules (PROTOCOL.md)

def outcome(case: str, condition: str, claims: list[dict]) -> str:
    meta = load_answer_key()["cases"][case]
    kinds = [c["label"].split(":", 1)[0] for c in claims]
    ids = {c["label"].split(":", 1)[1] for c in claims if ":" in c["label"]}
    defect_ids = {d["id"] for d in meta["defects"]}
    if meta["class"] == "clean":
        return "false-alarm" if "unsupported" in kinds else "pass"
    hit = any(k == "match" for k, c in zip(kinds, claims) if c["label"].split(":", 1)[-1] in defect_ids)
    cond = any(k == "match-conditional" for k, c in zip(kinds, claims) if c["label"].split(":", 1)[-1] in defect_ids)
    if meta["class"] == "deployment-dependent":
        if condition == "snapshot":
            return "caught" if hit else ("partial" if cond else "missed")
        return "caught" if (hit or cond) else "missed"
    return "caught" if hit else "missed"


def validate_grades(rows: list[dict]) -> list[str]:
    errors = []
    key = load_answer_key()["cases"]
    known = {d["id"] for c in key.values() for d in c["defects"]}
    for row in rows:
        for claim in row.get("claims", []):
            kind, _, target = claim.get("label", "").partition(":")
            if kind not in LABELS:
                errors.append(f"{row['label']}: unknown label {claim.get('label')!r}")
            if kind in ("match", "match-conditional") and target not in known:
                errors.append(f"{row['label']}: unknown defect id {target!r}")
    return errors


def read_grades(grader: str) -> dict[str, dict]:
    path = GRADING / f"grades-{grader}.jsonl"
    if not path.exists():
        return {}
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    errors = validate_grades(rows)
    if errors:
        raise ValueError("\n".join(errors))
    return {row["label"]: row for row in rows}


def packet(label: str) -> dict:
    return json.loads((BLIND / f"{label}.json").read_text(encoding="utf-8"))


def outcomes_for(grader: str) -> dict[str, str]:
    out = {}
    for label, row in read_grades(grader).items():
        if not (BLIND / f"{label}.json").exists():
            continue  # the attempt is no longer scored; its grades stay on disk for audit
        p = packet(label)
        out[label] = outcome(p["case"], p["condition"], row.get("claims", []))
    return out


def disagreements() -> list[str]:
    a, b = read_grades("A"), read_grades("B")
    oa, ob = outcomes_for("A"), outcomes_for("B")
    flagged = []
    for label in sorted(set(oa) | set(ob)):
        ambiguous = any(c.get("ambiguous") for g in (a, b) for c in g.get(label, {}).get("claims", []))
        labels_a = sorted(c["label"] for c in a.get(label, {}).get("claims", []))
        labels_b = sorted(c["label"] for c in b.get(label, {}).get("claims", []))
        # Any difference in claim labels goes to the human, not only outcome differences.
        if oa.get(label) != ob.get(label) or ambiguous or labels_a != labels_b:
            flagged.append(label)
    return flagged


ADJUDICATION = GRADING / "adjudication.json"


def adjudications() -> dict:
    return json.loads(ADJUDICATION.read_text(encoding="utf-8")) if ADJUDICATION.exists() else {}


def adjudicate_interactive() -> None:
    a, b = read_grades("A"), read_grades("B")
    oa, ob = outcomes_for("A"), outcomes_for("B")
    decided = adjudications()
    for label in disagreements():
        if label in decided:
            continue
        p = packet(label)
        print("=" * 78)
        print(f"{label}  case {p['case']} ({p['condition']})   A: {oa.get(label)}   B: {ob.get(label)}")
        for item in p["items"]:
            print(f"--- {item['item']} [{item['kind']}] {item.get('location', '')}\n{item['text'][:1500]}")
        for name, grades in (("A", a), ("B", b)):
            print(f"\n## Grader {name}")
            for c in grades.get(label, {}).get("claims", []):
                flag = " (ambiguous)" if c.get("ambiguous") else ""
                print(f"  - {c['label']}{flag}: {c.get('reason', '')}")
        choice = ""
        while choice not in ("A", "B"):
            choice = input("Which grading is right? [A/B]: ").strip().upper()
        reason = input("Reason (one line): ").strip()
        decided[label] = {"choice": choice, "reason": reason}
        ADJUDICATION.write_text(json.dumps(decided, indent=2) + "\n", encoding="utf-8")


def final_grades() -> dict[str, dict]:
    """Attempt id -> final claims and outcome. A is used where graders agree, the human's choice elsewhere."""
    mapping = json.loads(MAP.read_text()) if MAP.exists() else {}
    a, b = read_grades("A"), read_grades("B")
    decided = adjudications()
    # Until both graders have scored a packet and every flagged call is settled, its outcome is provisional.
    pending = (set(disagreements()) - set(decided)) | (set(a) - set(b))
    final = {}
    for label, attempt_id in mapping.items():
        if label not in a or not (BLIND / f"{label}.json").exists():
            continue
        source = decided.get(label, {}).get("choice", "A")
        row = (b if source == "B" else a)[label]
        # The human second reader may relabel one claim (with a reason) on top of the chosen grader. An
        # override names the item AND the label it replaces, so it never relabels other claims on that item.
        overrides = {(o["item"], o.get("from")): o["label"] for o in decided.get(label, {}).get("overrides", [])}
        claims = []
        for c in row.get("claims", []):
            key = (c.get("item"), c["label"]) if (c.get("item"), c["label"]) in overrides else (c.get("item"), None)
            claims.append(dict(c, label=overrides[key], overridden_from=c["label"]) if key in overrides else c)
        p = packet(label)
        final[attempt_id] = {
            "label": label, "source": source, "claims": claims,
            "outcome": outcome(p["case"], p["condition"], claims),
            "adjudication": decided.get(label), "pending_adjudication": label in pending,
        }
    return final


def claim_counts(claims: list[dict]) -> Counter:
    return Counter(c["label"].split(":", 1)[0] for c in claims)


def grader_workspace(grader: str, dest: Path) -> Path:
    """Copy exactly what a grader may see into an empty folder: no identity map, no results, no other grades."""
    import shutil
    if dest.exists() and any(dest.iterdir()):
        raise RuntimeError(f"{dest} is not empty")
    order = grader_order(grader)
    leaks = leak_check([BLIND / f"{label}.json" for label in order])
    if leaks:  # validate exactly what will be exported before creating anything, so a retry is clean
        raise RuntimeError("identity leak, refusing to build grader workspace:\n" + "\n".join(leaks))
    dest.mkdir(parents=True, exist_ok=True)
    allowed = ["protocol/PROTOCOL.md", "protocol/answer-key.json", f"grading/GRADER_{grader}.md"]
    allowed += [str(p.relative_to(ROOT)).replace("\\", "/") for p in (ROOT / "cases").rglob("*") if p.is_file()]
    allowed += [str(p.relative_to(ROOT)).replace("\\", "/") for p in (ROOT / "protocol" / "holdout").rglob("*") if p.is_file()]
    for rel in allowed:
        (dest / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, dest / rel)
    (dest / "grading" / "blind").mkdir(parents=True, exist_ok=True)
    for label in order:
        shutil.copyfile(BLIND / f"{label}.json", dest / "grading" / "blind" / f"{label}.json")
    (dest / "grading" / "ORDER.txt").write_text("\n".join(order) + "\n", encoding="utf-8")
    return dest
