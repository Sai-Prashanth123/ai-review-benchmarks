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
