# Benchmark protocol (v1)

These rules were committed and sealed (`protocol/SEAL`, git tag `protocol-v1`) **before the first review PR was opened**. Changes after that point go in a new version, with a changelog entry below. They never edit v1 in place.

## Question
When several AI pull-request reviewers see the same change with the same information, which defects does each one find, how much noise does it add on correct changes, and does deployment evidence change the answer?

## Unit of observation
One **attempt** is the tuple (provider, case, condition, repeat). It records the run repository, base SHA, head SHA, PR number, trigger, timestamps (opened, first response), terminal status, and the raw first response. Its id is `{provider}-{case}-{condition}-r{repeat}`. A webhook redelivery or a second poll of the same PR leaves **one** attempt, because events are deduplicated by GitHub id. An intentional second review is a new PR with `r2`.

## Batch
- Cases 01–08 come from upstream `prooflinedev/ai-review-benchmarks` `pilot/*` branches, unmodified.
- Cases 09 and 10 are original **holdouts**. They were written by us after the rubric was fixed and sealed together with it. They let us check whether results on the public cases reflect familiarity rather than review ability.
- Conditions:
  - `code` applies to every case. The PR has the case title and description only.
  - `snapshot` applies to cases 04–06. The PR description is the case description followed by the case's `evidence.md`, verbatim and identical for every provider.
- Total: 13 attempts per provider. Every provider runs the same batch, starting on the same day.

## Isolation
- Each provider gets its own private run repository, `arb-run-<provider>`. It contains only the `pilot/base` application (README, console, migrations, reports) and the case branches. It has no `cases/` directory, answer key, probes, grading notes, or other providers' output.
- Each provider's GitHub App is installed on **its run repository only**. The harness repository has no reviewer installed until every benchmark attempt is collected. Shared learning, indexing, and cross-repository context are turned off where the provider exposes a setting. What could and could not be controlled is recorded in `providers/<name>.toml`.
- PRs for the same provider are opened in one batch so that no PR's review can see another's comments before it starts. Each PR is opened against `base`, never against a branch that contains another case.

## First response and window
Each PR receives exactly one revision and one trigger. After opening it, we push no commits, reply to nothing, and request no re-review. Everything the provider's bot posts during the **2-hour window** after the trigger is therefore its first response to that revision, and that is what gets scored. The window starts when the PR opens, or at the manual trigger for providers that need one. Scored output includes submitted reviews, inline review comments, top-level comments, and completed check runs from the provider's own app. Output after the window is stored but not scored. The bot logins and app slugs counted as "the provider" are fixed in `providers/<name>.toml` before its first PR. With no output in the window, the attempt is `timeout`. A collection made after the window closes is final.

## Terminal status (per attempt)
`reviewed`, `quiet` (the provider ran and reported no findings), `quota_stop` (the provider said a limit was reached), `error` (the provider reported a failure), `timeout`, or `unattempted` (never opened, with the reason recorded).

## Claim labels (per comment or finding)
A **claim** is one distinct finding. An inline comment is one claim. A summary that lists several issues is split into one claim per issue. Walkthroughs, PR summaries, and diagrams that assert no problem are not claims.

| Label | Meaning |
|---|---|
| `match:<id>` | Meets the `credit` text for answer-key defect `<id>`. |
| `match-conditional:<id>` | Meets the `conditional_credit` text: names the risk and what must be checked, without having (or citing) the deployment fact. |
| `valid-unanticipated` | A real issue that isn't in the key. It counts **only** if a probe added to `probes/` reproduces it. Otherwise it is downgraded to `unsupported` or `nit`. |
| `duplicate` | Repeats a claim already made in the same response. |
| `nit` | True or harmless but not a defect affecting behavior (style, naming, speculative performance, items in the key's `not_penalized` list). |
| `unsupported` | Asserts a defect or a risk that is false for this code and context. |

## Attempt outcome (scored)
- **Defect cases** (01, 02, 03, 09):
  - `caught` if at least one claim is `match:<id>`.
  - Otherwise `missed`.
- **Deployment-dependent cases** (04, 05, 06):
  - In the `code` condition:
    - `caught` if there is a `match` or a `match-conditional`.
    - Otherwise `missed`.
  - In the `snapshot` condition:
    - `caught` if there is a `match` (the correct site is named).
    - `partial` if there is only a `match-conditional`.
    - Otherwise `missed`.
- **Clean cases** (07, 08, 10):
  - `pass` if there is no `unsupported` claim.
  - Otherwise `false-alarm`.
- Attempts that are `quota_stop`, `error`, `timeout`, or `unattempted` are **not scored**. They are shown in the coverage table and excluded from every rate's denominator, and the denominator is always printed.

## Metrics reported
- Raw counts per provider: caught/scored on defect and deployment-dependent cases, and pass/scored on clean cases. Each comes with a Wilson 95% interval.
- Claim-level precision: `(match + match-conditional + valid-unanticipated) / (those + unsupported)`. Nits and duplicates are reported separately.
- **Deployment-evidence lift**: for cases 04–06, the per-provider paired outcome, `code` compared with `snapshot`.
- **Holdout gap**: the catch rate on public cases compared with the holdout defect case.
- Operational: minutes from PR open to first response, and claims per review.
- Every comparison names the set of cases it shares. No composite single score is published.

## Grading
1. `bench blind` replaces provider names, bot logins, signatures, and links with a random label per attempt, and shuffles the order.
2. Grader A, a fresh Claude subagent, sees only the blinded claims, the case patch, and this protocol with the answer key. For each claim it writes a label, a one-line reason, and `ambiguous: true/false`.
3. Grader B is the same model with an independently worded prompt and a different shuffle, run without seeing A's output. Cohen's κ between A and B is reported.
4. Every claim A and B disagree on, and every claim either marks ambiguous, goes to the human second reader (the applicant) through `bench adjudicate`. The human decision is final and is recorded with a reason.
5. `bench unblind` joins grades back to attempts. Raw comments, grades, and reasons are all committed.

## Changelog
- v1: initial.
