# Proofline's review of this PR, and what I did about it

Proofline reviewed PR #2 at commit `20229d6`. Its check run finished after about 49 minutes as **"review incomplete: 30 findings"**. Ten findings were posted inline; the other twenty are in the check-run output and on the Proofline dashboard. I checked every finding against the code and the data before acting on it.

**Summary.**
- **28 fixed.** The fixes are in the commit that adds this file, and each has a regression test where one makes sense.
- **1 partly disagreed** (#6).
- **1 duplicate** (#18 restates #8).

**Four findings changed the benchmark itself, not just the code:**
- **#8:** blinding had corrupted the evidence graders read.
- **#19:** one Proofline "miss" was really a PR it never reviewed.
- **#4:** billing and run-ID lines in packets hinted at which reviewer wrote each one.
- **#7:** a signed Greptile link had been committed.

Because of these, I rescored the stored evidence offline and **redid all grading** (protocol/DEVIATIONS.md D5). The first grading round is kept in `grading/v1/`.

**My assessment of the review.** It was the most useful review this project got. Many findings are about measurement validity rather than style: attribution of shared-commit check runs, identity leaks in blinded packets, and coverage denominators. A human reviewer of a benchmark should catch exactly these, and I had missed them. The weaker side:
- The review did not finish ("incomplete").
- Two findings overlap (#8 and #18; #10 and #11).
- #25 describes an exploit path that needs someone to tamper with committed evidence first.

## Findings

| # | Severity | Finding | Verdict | What changed |
|---|---|---|---|---|
| 1 | Serious | Blinded packets keep repository names from earlier runs | **Agree, fixed** | `identity_terms` adds every repository recorded in attempts, not only the current config. |
| 2 | Serious | `collect --final` overwrites finalized snapshots | **Agree, fixed** | A frozen attempt is never refetched. `--final` only turns still-open attempts into timeouts. Test: `test_frozen_attempt_is_never_refetched_even_with_final`. |
| 3 | Serious | Grader workspaces copy packets flagged for identity leaks | **Agree, fixed** | `grader_workspace` runs the leak check on exactly the packets it is about to export, and aborts before copying anything. |
| 4 | Serious | Packets expose run IDs and billing details | **Agree, fixed** | Usage, billing, UUID and step-timing lines are stripped before grading, and the packets were regenerated. A residual risk remains: each product's writing style is recognizable. That is now listed as a limitation. |
| 5 | Serious | A new label can collide with an existing one | **Agree, fixed** | New labels are drawn until unique, and known attempts keep their label. The chance was about 1 in 16M per pair, but a collision would silently misattribute grades. |
| 6 | Serious | Committed evidence includes billing details and links to other runs | **Partly disagree** | The brief asks for every score to be traceable to the original review, so raw payloads stay verbatim. The billing lines are a $0.00 trial receipt, and the links point to the same private run repositories the hiring team can read. I removed what is actually sensitive (#7). Graders never see either, because packets strip them (#4). |
| 7 | Serious | A signed Greptile "retrigger" link was committed | **Agree, fixed** | `collect` redacts `sig`/`token`/`signature`/`hmac` parameters before writing. All stored files were redacted, and the sha256 values were recomputed with a note. Earlier commits still contain the links. Greptile no longer has access to those repositories, but I have not verified whether the links still work. |
| 8 | Warning | Blinding rewrites "cursor" in pagination evidence | **Agree, fixed (most important)** | "cursor" was on the redaction list because of the Cursor product. In case 01, the cursor *is* the bug, so graders read "the [reviewer] is not unique". The redaction list now holds only this benchmark's providers, matched as whole words. All 34 scored packets were regraded. |
| 9 | Warning | A seed does not make labels reproducible | **Agree, fixed** | `blind(seed=…)` uses a seeded generator for new labels. |
| 10 | Warning | Summary says "first runs only" but scores the configured repeat | **Agree, fixed** | Now reads "each provider's primary run" and lists the run used per provider. |
| 11 | Warning | Same as #10, on the HTML page | **Agree, fixed** | Same change in the page template. |
| 12 | Warning | `bench all` opens PRs without verifying the seal | **Agree, fixed** | `cmd_all` calls `verify-seal` first, like `bench run`. |
| 13 | Warning | `bench collect all` silently skips attempts | **Agree, fixed** | Provider arguments go through `_providers`, which expands `all` and rejects unknown names. |
| 14 | Warning | A stale remote branch can produce a PR for the wrong commit | **Agree, fixed** | The remote branch SHA is checked *before* a PR is opened. |
| 15 | Warning | Provider records omit the settings used | **Agree, fixed** | `providers/*.toml` now record what was observed, including the over-broad installs. Controls I could not confirm are marked "not verified". |
| 16 | Warning | Probe databases are left open | **Agree, fixed** | A `connect` fixture closes every connection. The probes pass under `-W error::ResourceWarning`. |
| 17 | Warning | Loading the same case twice raises `FileExistsError` | **Agree, fixed** | Each load gets its own directory. |
| 18 | Warning | Blinding removes pagination evidence | **Duplicate of #8** | See #8. |
| 19 | Warning | A check run from another PR counts as this PR's review | **Agree, fixed, changed a result** | Check runs count only for the PR GitHub links them to. Proofline's case 05 snapshot PR had no output of its own; its "review" was the code-only PR's check on the same commit. It moves from *missed* to *not scored*. |
| 20 | Warning | Collection can score a review of a different commit | **Agree, fixed** | Reviews and inline comments must match the pinned commit. If a PR head ever moves, the attempt becomes invalid. No head moved in these runs. |
| 21 | Warning | Grader agreement includes a failed review | **Agree, fixed** | Agreement is computed only over attempts that are still scored. Their grades are kept for audit. |
| 22 | Warning | κ shows 1.00 when undefined | **Agree, fixed** | When both graders used a single category, κ is `None`. Our κ is computed over several categories, so it is unaffected. Test added. |
| 23 | Warning | Non-primary repeats inflate coverage | **Agree, fixed** | All coverage counts come from the same primary cells as the rates. |
| 24 | Warning | Attempt counts include PRs never opened | **Agree, fixed** | `unattempted` is excluded from "attempted". |
| 25 | Warning | Evidence links could run script in the HTML report | **Agree, fixed** | Only `https://github.com/...` links are rendered. Low practical risk, since the data comes from the GitHub API into a private repo, but the fix is cheap. |
| 26 | Warning | The AWS trace names the wrong commit as smoke-tested | **Agree, fixed** | The PR check tested the merge ref `1ac3cde`, not the branch tip `45abea5`. The trace says so, and the CI log is committed. |
| 27 | Warning | The teardown trace doesn't prove removal | **Agree, fixed** | The delete workflow log (`Removed ai-review-bench from us-east-1.`) is committed. The CLI "absent" check was seen but not saved, and the README says that. |
| 28 | Warning | Cleanup can remove the OIDC provider before the roles | **Agree, fixed** | The README gives region, `delete-stack`, `wait stack-delete-complete`, and only then the provider. |
| 29 | Warning | `fetch-cases` reports success with commits missing | **Agree, fixed** | It verifies every pinned SHA after fetching and exits non-zero if any is missing. |
| 30 | Warning | Resuming after a repository change targets the wrong PR | **Agree, fixed** | `run` refuses when an attempt's repository differs from the provider's current one. That is exactly the situation the D1–D3 reruns created: I had used new repeat numbers, so no data was affected, and now the harness enforces it. |
