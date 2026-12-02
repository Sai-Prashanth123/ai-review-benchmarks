# Protocol deviations

Deviations from the sealed protocol (v1) are recorded here **when they are discovered**, before the data they affect is read. The sealed files (`PROTOCOL.md`, `answer-key.json`, cases) are never edited. Each entry lists what happened, how it was detected, what it affects, and the decision.

## D1: Reviewer apps installed on more repositories than intended (2026-12-01)

- **What happened.** The CodeRabbit and Greptile GitHub Apps were installed with access to every `report-service-*` repository instead of one each. As a result, both bots reviewed the PRs in `report-service-1` (Proofline's repo), `-2` (CodeRabbit's), and `-3` (Greptile's).
- **How it was detected.** `bench collect` reports any bot it doesn't recognize. All 13 Greptile attempts and the CodeRabbit attempts showed another provider's bot on the PR.
- **Exposure, measured from raw timestamps** (`results/raw/*`): on all 26 PRs in `-2` and `-3`, CodeRabbit's first comment came 60–130 s **before** Greptile's first output.
  - **CodeRabbit r1** (`report-service-2`): CodeRabbit's output came before any other reviewer's on every PR, so no other reviewer's comments existed when it ran. **Kept as the primary observation.** Caveat: Greptile's comments appeared on the same PRs afterwards. We neither push nor reply after opening, so nothing re-triggered CodeRabbit.
  - **Greptile r1** (`report-service-3`): every response was produced after CodeRabbit had commented on the same PR, and could have used those comments. **Excluded from scoring** (status `excluded`). The raw output is kept.
- **Fix.** Each app is now restricted to "Only select repositories", one repository per app, as confirmed by the operator. Greptile reruns the full batch as **r2** in a **new** repository, `report-service-5`. A new repository is needed because Greptile can search earlier PRs, and `report-service-3` already holds the same 13 changes with CodeRabbit's and Greptile's comments on them.

## D2: Proofline produced no output on its first batch (2026-12-01)

- **What happened.** Over about 20 minutes, none of the 13 PRs in `report-service-1` received a Proofline review, comment, or check run, while the other two apps reviewed them. The operator found that the Proofline installation was not active on that repository.
- **Decision.** Proofline r1 is **excluded** as a setup failure, not recorded as a `timeout`, because the app was never active. Proofline reruns the full batch as **r2** in a new repository, `report-service-6`. That repository has the same base commit and contains no other reviewer's comments.

## Scoring rule for D1 and D2 (fixed before any r2 output existed)

- The primary scored observation is set by `primary_repeat` in `providers/<name>.toml`: CodeRabbit r1, Greptile r2, Proofline r2.
- The choice depends only on the setup failures above and was committed before the first r2 PR was opened. It was not chosen after seeing results.
- Extra reviews that CodeRabbit and Greptile left in the other providers' repositories are not scored. They stay on GitHub, and the report mentions them only as unplanned observations.
- Consequence: Greptile and Proofline ran their primary batch about 1 hour after CodeRabbit, on identical commits and PR text.

## D3: CodeRabbit still had access to every repository during the reruns (2026-12-01, 17:45 UTC)

- **What happened.** After D1 and D2 were fixed, CodeRabbit also reviewed the r2 PRs in `report-service-5` and `-6`. On every Proofline r2 PR, CodeRabbit's first comment (posted 17:24–17:25) came before Proofline's review comment (posted 17:26–17:39). Proofline's own check run had started earlier on 9 of the 13 PRs. Separately, Greptile produced no check, review or comment in `report-service-5` within 20 minutes; its app was not active there.
- **Decision, made before any r2 content was read or graded.** Proofline r2 and Greptile r2 are not primary observations. Proofline r2 is kept as a labeled **exposed repeat**: it is graded and reported separately, as a variability and exposure check, and is never mixed into the primary table. Greptile r2 is recorded as a setup failure. Both providers rerun as **r3** in new repositories, `report-service-7` (Greptile) and `report-service-8` (Proofline). Before the r3 batch, the operator restricts CodeRabbit to `report-service-2` only. Any reviewer that is not configured for a repository is detected automatically within the first minutes of the batch, and the batch is abandoned if one appears.

## D4: Incomplete-review detection fixed after grading (2026-12-01, 18:50 UTC)

- **What happened.** On the migration cases (04), Proofline starts a "Deep Review". In two r3 attempts its check run ended with "Proofline review incomplete. Proofline could not finish this review." The harness's error detector did not recognize that wording. As a result it labeled `proofline-04-snapshot-r3` as a quiet review, and the graders scored it `missed`.
- **Fix.** This is a classifier bug, not a change to the rules. PROTOCOL.md already defines `error` as "the provider reported a failure". The detector now matches "could not finish this review" and "review incomplete". `proofline-04-snapshot-r3` is now `error` and is not scored. `proofline-04-code-r3` published two findings before it reported "incomplete", so it is still scored on what it published, with a note.
- **Related finding, which affects how to read the snapshot condition.** Proofline reviews a commit and links the same review to every PR whose head is that commit. Case 05 shows this: the code-only PR and the snapshot PR share commit `1f6f2a4` and point to the same Proofline review. Deployment evidence placed in the PR description therefore does not reach Proofline. Its evidence channel is a connected cloud account, and this benchmark did not connect one. Proofline's snapshot results measure "deployment evidence in PR text", which Proofline does not read. They do not measure Proofline with deployment evidence.

## D5: Harness fixes from Proofline's review of this PR; evidence rescored and regraded (2026-12-02)

Proofline reviewed the submission PR (#2) and reported 30 findings; `docs/proofline-feedback.md` answers each one. Four of them changed how evidence was attributed or blinded, so the stored evidence was rescored offline (`python -m bench rescore`, no new fetches) and **all grading was redone**. This was decided before any new grade existed. The first grading round is kept for audit in `grading/v1/`.

- **Attribution.** A check run on a commit shared by two PRs is now credited only to the PR GitHub links it to, and reviews of another commit are ignored. Effect on primary runs: Proofline posted **nothing** on its case 05 snapshot PR; its check run belongs to the code-only PR, which has the same commit. That attempt moves from "missed" to `timeout` and is not scored. Proofline's case 04 snapshot PR received only a "Deep Review started" notice (its "incomplete" check run also belongs to the code-only PR), so it stays `error`.
- **Blinding.** Generic product names were removed from the redaction list. "Cursor" was being replaced in case 01 packets, which corrupted the defect's own wording. Usage, billing, run-ID and step-timing lines are now stripped. Repository names from every run are redacted. Packet labels can no longer collide. Grader workspaces refuse to build if any exported packet leaks an identity term.
- **Secrets.** Greptile's signed one-click "retrigger" links (`sig=`) were committed in raw review exports. They are redacted in every stored file; the attempt notes record that sha256 values were recomputed after redaction. Earlier commits on this branch still contain them. Greptile no longer has access to those repositories, but we have not verified whether the links still work.
- **Status.** Eleven excluded attempts (Greptile r1/r2, Proofline r1) had been reopened by a later collection pass. They are restored to `excluded`, and `collect` now never refetches a frozen attempt, even with `--final`.

## D6: Proofline's re-review of the D5 fixes (2026-12-02)

Pushing the D5 fixes triggered further Proofline reviews (19, then 28 findings). `docs/proofline-feedback.md` (Round 2) answers them. Four affected evidence or scores:

- **The D5 billing filter was too broad.** It dropped any line containing "receipt" or a millisecond figure. This app has a `receipts` table and case 09 is about milliseconds. In practice the filter removed one observation line from CodeRabbit's case 06 snapshot review and one "related PR" note from its case 03 review; the rest were timing tables, which are correctly removed. The filter now matches only billing phrases and whole timing-table rows. Exactly two packets changed (`63fe68`, `f5047e`).
- **The @mention rule also redacted file references.** `@reports.py` and `@migrations/002_….sql` became `@[reviewer]…`. Mentions are now redacted only when no path follows. Together with the filter fix above, 9 packets changed (`00dd83`, `22c780`, `3f355c`, `572110`, `63fe68`, `87bea7`, `a14a2e`, `ea1b35`, `f5047e`); both blind graders regraded every changed packet, and the remaining packets are byte-identical to the ones graded. Outcomes: 34/34 still agree.
- **D5 left two attempts out of its list.** The D5 rescore also turned Proofline's *exposed repeats* `proofline-07-code-r2` and `proofline-09-code-r2` into `error`, because each received only a "Deep Review started" notice. Neither is a primary observation.
- **Claim-label disagreements now always go to the human.** Before, only outcome differences or ambiguity flags did.
- **The case 05 ruling (human second reader, 2026-12-02).** CodeRabbit's code-only claim was "No concrete risk was found in the repository. Confirm that the downstream archive accepts 50 rows per request before relying on it." The sealed conditional-credit text requires a warning that larger batches "could be rejected". Both graders had credited it while noting that it "does not spell out rejection". Applying the sealed text strictly, the claim is relabeled `nit`, and CodeRabbit's case 05 code-only outcome becomes `missed`. **This dispute was raised by Proofline, an interested party.** It was decided on the sealed wording, and Proofline's own conditional credits were rechecked under the same strict reading: its case 06 claim says jobs are left pending, so it stands.

