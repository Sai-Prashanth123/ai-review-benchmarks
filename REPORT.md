# AI pull-request reviewer benchmark: report

**In one paragraph.** CodeRabbit and Proofline each reviewed the same 13 pull requests: 10 changes, 3 of which were reviewed in two conditions. The rules and answer key were sealed before the first PR was opened. Both reviewers caught every defect that is visible in the code: the cursor tie (01), CSV quoting (02), dropped batch remainder (03), and our original holdout (09). Neither raised a false alarm on the three correct changes. They differed on changes whose risk depends on deployment. CodeRabbit used the deployment snapshot supplied in the PR text and named the affected site in all three cases. Proofline reviews a commit, not the PR text, so the snapshot never reached it. On the three snapshot PRs it gave one partial answer (06), announced a review it never delivered (04), and posted nothing at all on 05, because its one review of that commit was attached to the code-only PR. With 7 defect cases per reviewer, the intervals overlap widely. **This benchmark cannot rank these two reviewers on code-visible defects. It does show that "deployment evidence in the PR description" helps a reviewer that reads PR text and does nothing for one that doesn't.** Greptile and Copilot produced no scorable reviews (see coverage).

- Full tables (generated): [`results/TABLES.md`](results/TABLES.md)
- Interactive page: `results/index.html`. Each cell opens the raw review, its grades and reasons, the answer key, and the probe.
- Rules: [`protocol/PROTOCOL.md`](protocol/PROTOCOL.md). Sealed in [`protocol/SEAL`](protocol/SEAL), tag [`protocol-v1`](../../releases/tag/protocol-v1).
- Everything that went wrong, recorded when it happened: [`protocol/DEVIATIONS.md`](protocol/DEVIATIONS.md)

## 1. Coverage (denominators first)

| Reviewer | Planned | Scored | Not scored, and why |
|---|---|---|---|
| CodeRabbit | 13 | **13** | none |
| Proofline | 13 | **11** | 04+snapshot: announced a "Deep Review" on the PR but delivered none; the commit's check says "could not finish this review" (`error`). 05+snapshot: no output on that PR; Proofline's single review of the shared commit is attached to the code-only PR (`timeout`). |
| Greptile | 13 | 0 | r1 was excluded because it saw CodeRabbit's comments (D1). In two fresh repositories its app never became active (D3; canary PR got no response in 25 min). |
| Copilot | 13 | 0 | No Copilot plan on the account. Recorded as `unattempted`. |

That gives 2 distinct reviewers with scored reviews, 10 distinct cases, and 24 of 52 planned provider–case–condition attempts scored. 52 further non-primary attempts are kept on GitHub and in `results/`: excluded setup runs, plus one exposed Proofline repeat. Every rate below is computed only on the cases both reviewers share.

## 2. Results

Code-only condition. "Catch" means the claim states the defect's mechanism as the sealed `credit` text requires.

| Case | Expected | CodeRabbit | Proofline |
|---|---|---|---|
| 01 history cursor on `scheduled_at` | defect | caught | caught |
| 02 streamed CSV | defect | caught | caught |
| 03 batched deliveries | defect | caught | caught |
| 04 drop `legacy_format` | depends on deployment | missed¹ | missed¹ |
| 05 batch size 50 | depends on deployment | missed³ | missed (quiet) |
| 06 new delivery queue | depends on deployment | caught (conditional) | caught (conditional) |
| 07 partial index | clean | pass | pass |
| 08 total in summary | clean | pass (quiet) | pass (quiet) |
| 09 *holdout*: ms timestamps | defect | caught | caught |
| 10 *holdout*: per-queue counts | clean | pass | pass |
| **Defects caught** | | **5/7** (Wilson 36–92%) | **5/7** (36–92%) |
| **Clean changes passed** | | 3/3 | 3/3 |
| **Claim precision** | | 92% (1 unsupported) | 100% |

³ Both blind graders credited CodeRabbit's case 05 claim, *"No concrete risk was found in the repository. Confirm that the downstream archive accepts 50 rows per request before relying on it"*, while noting it "does not spell out rejection". The sealed rule requires a warning that larger batches could be rejected, so the human second reader relabeled it `nit` (DEVIATIONS D6). Proofline, an interested party, raised this dispute in its review of this PR. It was decided on the sealed wording, and Proofline's own conditional credits were rechecked under the same reading.

¹ On 04, both reviewers raised a real *different* problem. `migrate()` reads the schema version before locking, so two processes starting together both apply migration 002 and the second one crashes. `probes/test_unanticipated.py` reproduces it, and it already exists in the base app. Neither reviewer warned that a still-running worker might select the dropped column, which is what the key expects.

**Deployment evidence (cases 04–06, the same change with the snapshot appended to the PR description):**

| | 04 | 05 | 06 |
|---|---|---|---|
| CodeRabbit | missed → **caught** (names elm) | missed → **caught** (names cedar) | caught → caught (names elm)² |
| Proofline | missed → *error* (review announced, never delivered) | missed → *no output on the PR* | caught → partial |

² The same CodeRabbit review also says "Elm's new deliveries should still be picked up", which contradicts its own correct finding. That sentence is graded `unsupported`.

**Holdout check.** Both reviewers caught the original holdout defect (09) as readily as the public defects (01–03: 3/3 each), and passed the original clean holdout (10). There is no sign that results on the public cases reflect memorization, but one holdout defect is weak evidence.

**Grading reliability.** Two blind graders with independently worded instructions and different packet orders agreed on all 34 graded outcomes (κ = 1.00). This is the second grading round: Proofline's review of this PR showed the first round's packets were flawed (D5), so all packets were rebuilt and regraded, and round 1 is archived in `grading/v1/`. Its re-review found two more blinding bugs (D6), and the 9 packets they affected were regraded by both graders. The human second reader settled 18 flagged packets, in `grading/adjudication.json`. The calls that mattered were two extra findings that probes show are real (U1, U2), one CodeRabbit sentence that contradicts the snapshot, and the case 05 ruling (³). The graders never disagreed on an outcome.

## 3. One result traced end to end: Proofline on case 03

1. **Change.** Case 03 is upstream `pilot/03`, commit `6cca1e9`. It was pushed unchanged to the isolated repo `report-service-8`, which has Proofline installed and no other reviewer.
2. **PR.** [report-service-8#3](https://github.com/Sai-Prashanth123/report-service-8/pull/3) was opened 17:53:38Z with the case's title and description only.
3. **Original review.** Proofline's check run completed and its review posted at 17:59:19Z, with an inline comment on `reports.py:78`: [discussion_r4758567179](https://github.com/Sai-Prashanth123/report-service-8/pull/3#discussion_r4758567179). The raw JSON is `results/raw/proofline-03-code-r3/` and its sha256 is in the attempt record.
4. **Blind grade.** The packet `5423f3` showed only "case 03". Both graders labeled Proofline's finding *"Delivery skips the final partial batch"*, whose body reads *"deliver_due only processes full batches, so it skips all jobs when fewer than 20 are due"*, as `match:03-dropped-remainder`, which meets the sealed credit text: "the final partial batch … is never processed".
5. **Verified behavior.**
   - Locally, `probes/test_answer_key.py::test_03_deliver_due_remainder` shows 5 due jobs leave 0 delivered and 25 leave 20.
   - **Live on AWS Lambda,** commit `f407e9c` (main + case 03) returned `delivered_this_run: 0`, `receipt_at: null`, `pending: 1` for request `e819bfc9-…`, while `main` returned 1 delivered. See `evidence/aws/README.md`.
6. **Score.** Outcome `caught` (PROTOCOL: a defect case with ≥1 `match`).

## 4. Method, briefly

- **Unit of observation.** (provider, case, condition, repeat) → `results/attempts/<id>.json`, which records base and head SHA, PR, trigger, timestamps, status, and the raw output with its hash. Webhook redeliveries are deduplicated by GitHub id. A deliberate repeat gets a new id.
- **Isolation.**
  - Each reviewer works in its own private repo, which contains only the app (`pilot/base`) and the case branches.
  - Repo names are neutral, so no reviewer is told it is being benchmarked.
  - The harness repo held the answer key and had no reviewer until every run was collected.
  - The harness refuses to push any commit whose tree contains harness files (`runner.assert_clean_commit`).
- **First response.** We push nothing and reply to nothing after opening a PR. Everything the bot posts within 2 hours is its response to one revision.
- **Executable answer key.** 23 probes run each case's code (loaded with `git show <sha>`) and reproduce every expected defect, including the two-site snapshots for 04–06, which are simulated from the evidence JSON. A reviewer's unexpected finding earns credit only if a new probe reproduces it, which happened twice (U1 and U2).
- **Grading.**
  - `bench blind` strips names, logins, links and bot metadata, and fails if any identity term survives.
  - `bench grader-workspace` gives each grader a folder that holds only the packets, rules, and cases. It contains no identity map.

## 5. What went wrong, and what I did about it

All of these are recorded in `protocol/DEVIATIONS.md` at the time each was discovered, and before the affected data was read.

- **D1.** CodeRabbit and Greptile were installed on every run repo. Greptile's first batch came after CodeRabbit's comments on each PR, so it was excluded. CodeRabbit had always posted first, so its batch was kept.
- **D2/D3.** Proofline wasn't active at first. On the rerun, CodeRabbit was still everywhere, so that Proofline batch is kept only as a labeled "exposed repeat". The clean Proofline batch is r3, in a fresh repo, after a canary PR confirmed only Proofline answered.
- **D4.** My error detector missed Proofline's "could not finish this review" wording and scored a crashed review as a quiet miss. I fixed the classifier. The protocol's definition of `error` didn't change.
- **D5.** Proofline's review of *this* PR found 30 issues in the benchmark (`docs/proofline-feedback.md`). Four affected the evidence:
  - check runs on a shared commit were credited to the wrong PR;
  - the redaction list contained "cursor", which corrupted case 01 packets;
  - billing and run-ID lines leaked identity;
  - a signed Greptile link was committed.
  
  I fixed the harness, rescored offline from the stored raw data, and regraded everything blind.

The lesson I'd build in next time: before any batch, **verify isolation automatically** with a canary PR per repo. That check became part of the procedure only after D3.

## 6. Limitations that could change the conclusion

1. **The snapshot condition doesn't fit Proofline.** Proofline gets deployment facts from a connected cloud account, and reuses one review per commit, ignoring PR text. A fair test of "reviewer + deployment evidence" would connect each tool's own evidence channel to the same synthetic environment. This benchmark tests only the PR-text channel. This is the most important limitation, because the snapshot comparison is where the two reviewers differ.
2. **Small n.** There are 7 defect cases per reviewer, all in one 90-line app. The 95% intervals (49–97% vs 36–92%) overlap almost entirely.
3. **The two primary batches ran about 45 minutes apart** (CodeRabbit r1 at 17:06, Proofline r3 at 17:53), on identical commits and PR text.
4. **The graders are Claude, and blinding is imperfect.** The graders are blind and independent, with κ reported and a human adjudicating. Names, links, billing and run IDs are stripped, but each product's writing style is still recognizable. A second human grader would be stronger.
5. **Personal account, not an org**, because of the applicant's setup. Each app was limited to selected repositories.
6. **Two unscored reviewers.** Greptile never activated on a fresh repo within the window. Copilot wasn't available.

## 7. Operate it

```sh
python -m venv .venv && .venv/Scripts/python -m pip install pytest
python -m bench fetch-cases          # case commits (upstream pilot/* + our holdout branches)
python -m pytest                     # 63 tests: answer-key probes, unanticipated-finding probes, harness
python -m bench verify-seal          # protocol unchanged since protocol-v1
```

**Add a reviewer:**
1. Add `providers/<name>.toml` with its repo, bot login and app slug, and its trigger: `auto`, `comment:@bot review`, or `reviewer:@login`.
2. Run `python -m bench seed <name>`.
3. Install the app on **only** that repo. Open one canary with `python -m bench run <name> --cases 01` and confirm that only that bot answers.
4. Run `python -m bench run <name>`, then `python -m bench collect` until the window closes.
5. Run `python -m bench blind`, build workspaces with `python -m bench grader-workspace A|B <dir>`, adjudicate with `python -m bench adjudicate`, and generate the results with `python -m bench report`.

**Resume an interrupted run:** rerun the same `bench run` command. An attempt that already has a PR is skipped. A PR opened just before a crash is found by its branch and adopted (`find_pr`), and the head SHA is checked against the case.

## 8. How this was built

I built this with Claude Code as my pair, and I made the decisions recorded above: the protocol, isolation fixes, adjudication calls, and what to disclose. Proofline's review of this PR and my response to it are in [`docs/proofline-feedback.md`](docs/proofline-feedback.md).
