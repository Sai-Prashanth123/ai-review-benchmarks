# Application email (draft: fill the [brackets], then send yourself)

**To:** intern-applicants@proofline.sh
**Subject:** Software Engineering Intern: AI review benchmark (Sai-Prashanth123)

---

Hi Proofline team,

I'm applying for the Software Engineering Intern role. I chose the AI Review Benchmarks project.

- **Pull request:** https://github.com/Sai-Prashanth123/ai-review-benchmarks/pull/2. The repository is private; I've given read access to [the GitHub account you use for applications].
- **Walkthrough video (1:50):** [video link]
- **GitHub username (the account I used to sign in to Proofline):** Sai-Prashanth123

**What I built.** The harness runs AI reviewers on identical PRs, each in its own isolated repository.
- **Rules first:** the rules, an executable answer key (probes that reproduce every expected bug) and two original holdout cases were sealed before the first review.
- **Grading:** blind, by two graders. They agreed on all 34 outcomes, and I adjudicated the flagged calls.
- **AWS:** one commit is traced through CI and an OIDC deploy to a verified Lambda invocation, and two answer-key bugs are reproduced on live Lambda.
- **Results:** CodeRabbit and Proofline both caught every defect visible in the code, with no false alarms. They differed on deployment evidence. My snapshot condition put that evidence in the PR text, which Proofline doesn't read. I report that as a limit of my design, not as a verdict.

**Using Proofline on my work.** Proofline reviewed the PR and reported 30 findings. 28 were real, and I fixed them, with regression tests. Four of them changed the evidence itself:
- check runs on a shared commit were credited to the wrong PR;
- the blinding was redacting "cursor" out of the case 01 bug;
- billing lines leaked reviewer identity;
- a signed Greptile link had been committed.

I rescored offline and regraded everything blind. I partly disagreed with one finding and explained why. Details are in `docs/proofline-feedback.md`, and I replied to each inline finding on the PR.

**About me.** [2–3 sentences: who you are, what you've built, why Proofline.]

**Location:** [city, country]. I'm authorized to work there.
**Availability:** [start date], full-time for [3–6] months.

I built this with Claude Code as a pair. The protocol, the adjudication calls and the disclosures are my decisions, and I'm happy to walk through any of the code live.

Thanks,
[Your name]
