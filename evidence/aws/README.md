# AWS deployment trace

Account `146183084568`, region `us-east-1`, stack `ai-review-bench`. All of this ran on 2026-12-01. Each fact below is labeled with its source: **live** (observed from AWS or GitHub) or **snapshot** (synthetic input supplied with the case).

## One commit from PR to verified invocation (live)

| Step | Evidence |
|---|---|
| 1. PR #1 applies case 07's partial index to the sample app. Head `45abea5`. | [PR #1](https://github.com/Sai-Prashanth123/ai-review-benchmarks/pull/1), `trace-pr.json` |
| 2. CI `Check the sample application` ran on the PR's **merge ref**, not the branch tip: it checked out `refs/remotes/pull/1/merge` = `1ac3cde` ("Merge 45abea5 into d5002ad"), packaged that tree and smoke-tested the Lambda handler locally (request id `local-smoke`). Result: success. `headSha` in `pr-check-run.json` is the PR branch tip (`45abea5`), not the tested tree. | [run 46696905108](https://github.com/Sai-Prashanth123/ai-review-benchmarks/actions/runs/46696905108), `pr-check-run-46696905108.log` ("HEAD is now at 1ac3cde") |
| 3. Merged to `main` as merge commit `260f385d255a3f34359c89130174cb06826caf29`. | `trace-pr.json` (`mergeCommit`) |
| 4. `AWS sample deployment` was dispatched on `main` (operation `deploy`). GitHub OIDC assumed `ai-review-bench-github-DeploymentRole-*`, with no stored keys. The workflow ran the smoke check again, deployed CloudFormation, and invoked the function. | [run 46697053084](https://github.com/Sai-Prashanth123/ai-review-benchmarks/actions/runs/46697053084), `deploy-run.json`, `deploy-run-46697053084.log` |
| 5. The verified response came from Lambda request `d9defe00-0126-4dd1-85a2-653b776d4f9e`. It reported commit `260f385…`, `delivered_this_run: 1`, `receipt_at: 101`, and summary `{delivered: 1, pending: 0}`. | step "Deploy and verify one report" in the log |
| 6. CloudWatch shows START/END/REPORT for that same request id: 11.71 ms, 128 MB, 39 MB used. | `cloudwatch-workflow-invocation.json` |
| 7. An independent CLI invocation (request `95ca41a9-…`) returned the same commit and counts. | `cli-invoke-main.json`, `function.json` |
| 8. Teardown: the `delete` workflow ran on `main`; its log records `Removed ai-review-bench from us-east-1.` A second `deploy.py delete` from the CLI printed `ai-review-bench is absent in us-east-1.`; that output was seen in the session but not saved, so the committed proof is the workflow log. | [run 46697729954](https://github.com/Sai-Prashanth123/ai-review-benchmarks/actions/runs/46697729954), `delete-run-46697729954.log` |

Facts from the live deployment: the commit that is running, the delivery receipt, the counts, request ids, and Lambda runtime and memory. The deployment does **not** exercise the two-site inventories in cases 04–06. Those come only from the case snapshots (synthetic), and the probes simulate them locally.

## Live confirmation of two answer-key defects

The same function was deployed from the CLI at two probe commits. Each is `main` plus one case's change, pushed as branch `probe/case-NN-live`. The starter's own `verify` check failed, and that failure is the point of the exercise.

| Probe commit | What it contains | Live result | Answer key |
|---|---|---|---|
| `f407e9c` (`probe/case-03-live`) | case 03 batching | request `e819bfc9-…`: `delivered_this_run: 0`, `receipt_at: null`, `pending: 1` | `03-dropped-remainder`: fewer than 20 due jobs means nothing is delivered |
| `e1aa7e3` (`probe/case-09-live`) | holdout 09 milliseconds | request `67dbe5eb-…`: `delivered_this_run: 0`, `receipt_at: null`, `pending: 1` | `09-unit-mismatch`: due time stored in ms and compared in seconds |

Files: `live-case-03-verify.txt`, `live-case-03-invoke.json`, `live-case-09-verify.txt`, `live-case-09-invoke.json`.

## Still in the account
- The IAM OIDC provider `token.actions.githubusercontent.com` and the stack `ai-review-bench-github` (two roles, no compute), kept so the sample can be redeployed after review feedback. Remove them **in this order**, as in `docs/github-aws.md`: `aws cloudformation delete-stack --region us-east-1 --stack-name ai-review-bench-github`, then `aws cloudformation wait stack-delete-complete --region us-east-1 --stack-name ai-review-bench-github`, and only after that succeeds delete the OIDC provider (it was created only for this experiment).
