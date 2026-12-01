"""Shared paths, configuration loading, attempt records and the GitHub client."""

from __future__ import annotations

import json
import os
import subprocess
import tomllib
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = ROOT / "protocol"
RESULTS = ROOT / "results"
ATTEMPTS = RESULTS / "attempts"
RAW = RESULTS / "raw"
GRADING = ROOT / "grading"
REVIEW_WINDOW_SECONDS = 2 * 60 * 60


# ---------------------------------------------------------------- config

def load_cases() -> dict:
    return json.loads((PROTOCOL / "cases.json").read_text(encoding="utf-8"))


def load_answer_key() -> dict:
    return json.loads((PROTOCOL / "answer-key.json").read_text(encoding="utf-8"))


@dataclass(frozen=True)
class Provider:
    name: str
    repo: str                       # owner/name of the isolated run repository
    bot_logins: tuple[str, ...]     # GitHub logins whose output is the provider's review
    app_slugs: tuple[str, ...]      # GitHub App slugs for check runs
    trigger: str                    # "auto" | "comment:<text>" | "reviewer:<login>"
    settings: dict = field(default_factory=dict)
    primary_repeat: int = 1         # which repeat is the scored observation (see DEVIATIONS.md)

    @property
    def owner(self) -> str:
        return self.repo.split("/")[0]


def load_providers() -> dict[str, Provider]:
    providers = {}
    for path in sorted((ROOT / "providers").glob("*.toml")):
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        providers[data["name"]] = Provider(
            name=data["name"], repo=data["repo"],
            bot_logins=tuple(data.get("bot_logins", [])),
            app_slugs=tuple(data.get("app_slugs", [])),
            trigger=data.get("trigger", "auto"),
            settings=data.get("settings", {}),
            primary_repeat=data.get("primary_repeat", 1),
        )
    return providers


def planned_conditions(cases: dict) -> list[tuple[str, str]]:
    """The fixed batch: every case in the code condition, snapshot cases also with evidence."""
    plan = [(case, "code") for case in sorted(cases["cases"])]
    plan += [(case, "snapshot") for case, meta in sorted(cases["cases"].items()) if meta["snapshot"]]
    return plan


def branch_name(case: str, condition: str, repeat: int) -> str:
    name = f"change-{case}" if condition == "code" else f"change-{case}-ctx"
    return name if repeat == 1 else f"{name}-r{repeat}"


# ---------------------------------------------------------------- attempts

def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_ts(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def attempt_id(provider: str, case: str, condition: str, repeat: int = 1) -> str:
    return f"{provider}-{case}-{condition}-r{repeat}"


@dataclass
class Attempt:
    id: str
    provider: str
    case: str
    condition: str
    repeat: int
    repo: str
    branch: str
    base_sha: str
    head_sha: str
    status: str = "planned"          # planned | open | reviewed | quota_stop | error | timeout | unattempted | excluded
    pr_number: int | None = None
    pr_url: str | None = None
    opened_at: str | None = None
    triggered_at: str | None = None
    first_response_at: str | None = None
    collected_at: str | None = None
    event_ids: list[str] = field(default_factory=list)
    raw_sha256: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    @property
    def path(self) -> Path:
        return ATTEMPTS / f"{self.id}.json"

    def save(self) -> None:
        ATTEMPTS.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(tmp, self.path)  # atomic: an interrupted run never leaves half a record

    @classmethod
    def load(cls, path: Path) -> "Attempt":
        return cls(**json.loads(path.read_text(encoding="utf-8")))


def load_attempts(provider: str | None = None) -> list[Attempt]:
    if not ATTEMPTS.exists():
        return []
    attempts = [Attempt.load(p) for p in sorted(ATTEMPTS.glob("*.json"))]
    return [a for a in attempts if provider is None or a.provider == provider]


# ---------------------------------------------------------------- GitHub

class GitHubError(RuntimeError):
    pass


def gh(*args: str, input_json=None, check=True) -> subprocess.CompletedProcess:
    """Run the GitHub CLI. Authentication comes from `gh auth`; no token is handled here."""
    proc = subprocess.run(
        ["gh", *args], text=True, encoding="utf-8", capture_output=True,
        input=json.dumps(input_json) if input_json is not None else None,
    )
    if check and proc.returncode != 0:
        raise GitHubError(f"gh {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc


def api(path: str, method: str = "GET", body=None, paginate=False):
    args = ["api", "-X", method, path, "-H", "Accept: application/vnd.github+json"]
    if paginate:
        args += ["--paginate", "--slurp"]
    if body is not None:
        args += ["--input", "-"]
    out = gh(*args, input_json=body).stdout
    if not out.strip():
        return None
    data = json.loads(out)
    if paginate:  # --slurp wraps each page in an outer list
        return [item for page in data for item in (page if isinstance(page, list) else [page])]
    return data


def git(*args: str, cwd: Path = ROOT) -> str:
    return subprocess.check_output(["git", "-C", str(cwd), *args], text=True, encoding="utf-8").strip()
