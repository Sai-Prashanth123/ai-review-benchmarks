"""Seed isolated run repositories and open review PRs, idempotently.

Every step checks what already exists before acting, so `bench run` can be
interrupted at any point and rerun: it resumes without opening duplicate PRs.
"""

from __future__ import annotations

import subprocess

from .core import (ROOT, Attempt, GitHubError, Provider, api, attempt_id, branch_name, gh, git,
                   load_cases, now_iso, planned_conditions)

FORBIDDEN_PATHS = ("cases/", "protocol/", "probes/", "bench/", "grading/", "results/", "evidence/")


def _remote(provider: Provider) -> str:
    return f"https://github.com/{provider.repo}.git"


def assert_clean_commit(sha: str) -> None:
    """Refuse to push a commit whose tree contains benchmark material."""
    files = git("ls-tree", "-r", "--name-only", sha).splitlines()
    leaked = [f for f in files if f.startswith(FORBIDDEN_PATHS)]
    if leaked:
        raise RuntimeError(f"{sha} contains harness files and must not reach a run repo: {leaked}")


def ensure_repo(provider: Provider) -> None:
    if gh("repo", "view", provider.repo, "--json", "name", check=False).returncode == 0:
        return
    gh("repo", "create", provider.repo, "--private", "--description", "Scheduled report service")
    print(f"created {provider.repo}")


def push_ref(provider: Provider, sha: str, branch: str) -> None:
    assert_clean_commit(sha)
    subprocess.run(["git", "-C", str(ROOT), "push", "--quiet", _remote(provider), f"{sha}:refs/heads/{branch}"],
                   check=True)


def remote_branch_sha(provider: Provider, branch: str) -> str | None:
    out = git("ls-remote", _remote(provider), f"refs/heads/{branch}")
    return out.split()[0] if out else None


def seed(provider: Provider) -> None:
    cases = load_cases()
    ensure_repo(provider)
    base = cases["base"]["sha"]
    current = remote_branch_sha(provider, "main")
    if current is None:
        push_ref(provider, base, "main")
        print(f"{provider.repo}: main -> {base[:9]}")
    elif current != base:
        raise RuntimeError(f"{provider.repo} main is {current}, expected base {base}; refusing to continue")
    gh("api", "-X", "PATCH", f"repos/{provider.repo}", "-f", "default_branch=main", check=False)


def pr_body(case: str, condition: str) -> tuple[str, str]:
    meta = load_cases()["cases"][case]
    folder = ROOT / meta["dir"]
    title = (folder / "title.txt").read_text(encoding="utf-8").strip()
    body = (folder / "body.md").read_text(encoding="utf-8").strip()
    if condition == "snapshot":
        body += "\n\n" + (folder / "evidence.md").read_text(encoding="utf-8").strip()
    return title, body + "\n"


def find_pr(provider: Provider, branch: str):
    pulls = api(f"repos/{provider.repo}/pulls?state=all&head={provider.owner}:{branch}&per_page=10")
    return pulls[0] if pulls else None


def trigger(provider: Provider, attempt: Attempt) -> None:
    kind, _, value = provider.trigger.partition(":")
    if kind == "auto":
        attempt.triggered_at = attempt.opened_at
    elif kind == "comment":
        api(f"repos/{provider.repo}/issues/{attempt.pr_number}/comments", "POST", {"body": value})
        attempt.triggered_at = now_iso()
    elif kind == "reviewer":
        gh("pr", "edit", str(attempt.pr_number), "--repo", provider.repo, "--add-reviewer", value)
        attempt.triggered_at = now_iso()
    else:
        raise ValueError(f"unknown trigger {provider.trigger!r}")


def run(provider: Provider, cases_filter=None, condition_filter=None, repeat: int = 1, dry_run=False) -> list[Attempt]:
    cases = load_cases()
    base = cases["base"]["sha"]
    done = []
    for case, condition in planned_conditions(cases):
        if cases_filter and case not in cases_filter:
            continue
        if condition_filter and condition != condition_filter:
            continue
        aid = attempt_id(provider.name, case, condition, repeat)
        path = ROOT / "results" / "attempts" / f"{aid}.json"
        attempt = Attempt.load(path) if path.exists() else Attempt(
            id=aid, provider=provider.name, case=case, condition=condition, repeat=repeat,
            repo=provider.repo, branch=branch_name(case, condition, repeat),
            base_sha=base, head_sha=cases["cases"][case]["sha"])
        if attempt.repo != provider.repo:
            # The provider was moved to a new repository after this attempt ran. Resuming would pair the
            # saved PR number with the wrong repository; a rerun belongs under a new repeat number.
            raise RuntimeError(f"{aid} ran in {attempt.repo}, provider now uses {provider.repo}; use --repeat N")
        if dry_run:
            print(f"[dry-run] {aid}: {attempt.status} pr={attempt.pr_number}")
            continue
        if attempt.pr_number is None:
            remote = remote_branch_sha(provider, attempt.branch)
            if remote is None:
                push_ref(provider, attempt.head_sha, attempt.branch)
            elif remote != attempt.head_sha:  # never open a PR for a stale branch
                raise RuntimeError(f"{aid}: remote {attempt.branch} is {remote}, expected {attempt.head_sha}")
            existing = find_pr(provider, attempt.branch)  # recovers a PR opened before a crash
            if existing is None:
                title, body = pr_body(case, condition)
                existing = api(f"repos/{provider.repo}/pulls", "POST",
                               {"title": title, "body": body, "head": attempt.branch, "base": "main"})
                print(f"{aid}: opened {existing['html_url']}")
            else:
                attempt.notes.append(f"recovered existing PR #{existing['number']} on resume")
                print(f"{aid}: recovered {existing['html_url']}")
            if existing["head"]["sha"] != attempt.head_sha:
                raise RuntimeError(f"{aid}: PR head {existing['head']['sha']} != expected {attempt.head_sha}")
            attempt.pr_number, attempt.pr_url = existing["number"], existing["html_url"]
            attempt.opened_at = existing["created_at"]
            attempt.status = "open"
            attempt.save()
        if attempt.triggered_at is None:
            try:
                trigger(provider, attempt)
                if attempt.status == "error":
                    attempt.status = "open"
            except GitHubError as error:
                attempt.status = "error"
                attempt.notes.append(f"trigger failed: {error}")
            attempt.save()
        done.append(attempt)
    return done
