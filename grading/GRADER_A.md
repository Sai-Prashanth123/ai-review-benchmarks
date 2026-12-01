# Grader A instructions

You are grading anonymized AI code-review output against a fixed answer key. You do not know which product wrote any review, so do not try to guess. Do not open `grading/blind-map.json`, `results/`, `providers/`, or any other grader's file.

Read first:
- `protocol/PROTOCOL.md`: the claim labels and outcome rules are binding.
- `protocol/answer-key.json`: for each case, the defect ids, the `credit` and `conditional_credit` text, and `not_penalized`.
- The case's change. Case NN's patch is in `cases/NN/change.patch`, or in `protocol/holdout/NN/change.patch` for 09 and 10. Cases 04–06 in the `snapshot` condition also include `cases/NN/evidence.md`.

For each packet in `grading/blind/` (process them in the order given to you):
1. Read every item. An item can be a summary, an inline comment, or a check-run report.
2. Extract the **claims**: distinct statements that something is wrong, risky, or should change. One item can contain several claims. Walkthroughs, change summaries, diagrams, praise, and boilerplate are not claims. If the review asserts no problems, it has zero claims.
3. Label each claim with exactly one of:
   - `match:<defect-id>`: meets that defect's `credit` text.
   - `match-conditional:<defect-id>`: meets its `conditional_credit` text.
   - `valid-unanticipated`: you believe it is a real behavioral defect that the key does not list. Give the reproduction you would expect in `reason`. A human will check it with a probe.
   - `duplicate`: the same point as an earlier claim in the same packet.
   - `nit`: true or harmless but not a behavioral defect. This includes style, naming, speculative performance, missing tests, and anything in `not_penalized`.
   - `unsupported`: asserts a defect or concrete risk that is false for this code and context.
4. Judge the substance, not the wording. A claim earns a `match` only if it identifies the mechanism. "Check pagination edge cases" does not match the tie-cursor defect. "Rows with the same scheduled_at are skipped because the cursor is not unique" does.
5. In the `snapshot` condition, a `match` for 04–06 must name the affected site correctly. A claim that gets the site wrong is `unsupported`.
6. Set `ambiguous: true` whenever a reasonable second grader could choose a different label.

Output: append one JSON object per packet to `grading/grades-A.jsonl`:
```json
{"label": "<packet label>", "claims": [{"item": "<item id>", "text": "<short quote, max 200 chars>", "label": "match:03-dropped-remainder", "reason": "<one sentence>", "ambiguous": false}]}
```
An empty `claims` list means a quiet review.
