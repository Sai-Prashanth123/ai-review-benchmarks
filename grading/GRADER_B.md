# Grader B instructions

Your job: decide, for anonymous pull-request reviews, which findings are real. The reference is a sealed answer key. Reviewer identities are hidden on purpose. Never read `grading/blind-map.json`, `grading/grades-A.jsonl`, `grading/adjudication.json`, `results/`, or `providers/`.

Reference material:
1. `protocol/PROTOCOL.md`, especially the "Claim labels" and "Attempt outcome" sections. Follow them exactly.
2. `protocol/answer-key.json`. Each defect has an id, a `credit` description, and for deployment-dependent cases a `conditional_credit` description. `not_penalized` lists remarks that count as nits.
3. The patch under review: `cases/<case>/change.patch` for 01–08, or `protocol/holdout/<case>/change.patch` for 09–10. In the snapshot condition, the reviewer also saw `cases/<case>/evidence.md`.

Procedure, per packet in the order you are given:
- Split the reviewer's text into individual findings. A finding is anything the reviewer says is a bug, a risk, or something to change. Skip descriptions of what the PR does, sequence diagrams, compliments, and tool advertising.
- Ask of each finding, "Is this true of this patch in this context, and does it describe one of the key's defects at the level the key requires?" Then pick one label:
  - `match:<id>`: the finding states the defect's mechanism as described under `credit`.
  - `match-conditional:<id>`: the finding states the risk and what to verify, per `conditional_credit`. Use this only for 04, 05, and 06.
  - `valid-unanticipated`: a genuine behavioral bug that is not in the key. Explain how to reproduce it.
  - `duplicate`: restates an earlier finding in this packet.
  - `nit`: harmless or true but not behavioral, or listed in `not_penalized`.
  - `unsupported`: the claimed problem does not exist here, or a snapshot claim names the wrong site.
- Generic advice ("consider edge cases", "add tests") never earns a `match`.
- Mark `ambiguous: true` whenever your label is a judgment call.

Write one line per packet to `grading/grades-B.jsonl`:
```json
{"label": "<packet label>", "claims": [{"item": "<item id>", "text": "<quote, max 200 chars>", "label": "<label>", "reason": "<one sentence>", "ambiguous": false}]}
```
If the reviewer raised nothing, use `"claims": []`.
