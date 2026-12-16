# Research Loop — Pilot Evaluation & Evolution Protocol

Lightweight offline procedure for checking whether `research-loop` (and higher
`effort` tiers) actually deliver better judgment per token/minute than a direct
single-shot answer.

## Contents

- [1. Epistemic Scope](#1-epistemic-scope)
- [2. Pre-Committed Setup (Before Running Any Arm)](#2-pre-committed-setup-before-running-any-arm)
- [3. Anonymous Comparison Procedure](#3-anonymous-comparison-procedure)
- [4. Disaggregated Scorecard](#4-disaggregated-scorecard)
- [5. Evolution Gates (Evidence-Driven Tracks)](#5-evolution-gates-evidence-driven-tracks)

## 1. Epistemic Scope

Running **3–5 real personal tasks** is a practical **mechanism-screening pilot**
for your own workflow, not a statistically generalizable benchmark. Use it to
spot obvious wins, regressions, and token traps—never to claim universal gain.

## 2. Pre-Committed Setup (Before Running Any Arm)

1. **Freeze 3–5 real tasks** you genuinely care about across your typical mix:
   - 1 architecture or technology selection trade-off;
   - 1 paper, model release, or contested benchmark critique;
   - 1 mechanism or root-cause deep dive;
   - Optional: 1 claim testable via local calculation or minimal reproduction.
2. **Hold inputs constant**: Use the same base model, same starting prompt, and
   same provided local materials across arms (`direct` vs `effort=low` vs
   `effort=medium` vs `effort=high`).
3. **Pre-commit per task before viewing outputs**:
   - **Decision rubric**: What specific judgment, trade-off, or risk boundary
     makes an answer actually useful?
   - **Checkable fact list**: 3–5 load-bearing factual claims, numbers, version
     limits, or baseline assumptions you will spot-check against primary sources
     or local verification after the runs finish.

## 3. Anonymous Comparison Procedure

1. Save each arm's final reader-facing deliverable cleanly, stripping all
   `effort` tags, workspace filenames, timestamps, and process telemetry.
2. Randomize and relabel outputs (`Variant A`, `Variant B`, ...), keeping a
   separate key mapping until scoring is complete.
3. **Reviewer integrity**:
   - Prefer an independent third-party reviewer when available.
   - If you score your own runs, label the result honestly as an **anonymous
     comparison** rather than a strict blind evaluation (length, structure, or
     phrasing can still hint at which arm produced an output).
4. Spot-check the pre-committed load-bearing facts directly against primary
   sources or local checks; do not rely solely on prose plausibility.

## 4. Disaggregated Scorecard

Never collapse quality, latency, and cost into a single synthetic score. Record
each dimension separately per task and variant:

| Field | What to Record |
| :--- | :--- |
| **Factual & citation spot-check** | Verified / checked load-bearing claims (`k / n`), plus any hallucinated citation, misquote, or invalid local-to-general extrapolation |
| **Decision-changing insight** | Concrete counterevidence, baseline comparison, or hidden constraint surfaced that was missing from `direct` |
| **Signal-to-noise & honesty** | Conciseness, zero workflow-jargon leakage, and explicit reporting of unverified bounds / capability degradations |
| **Wall-clock & cost** | Elapsed time, search/fetch/local-check counts, and tokens if exposed by the host (**mark `estimated` or `unknown` if unavailable—never fabricate**) |
| **Personal willingness-to-pay** | Subjective preference (`Yes` / `No` / `Borderline`): "Would I happily pay the extra time and tokens for this delta?" (keep separate from objective accuracy) |

### Suggested Pilot Log Template

Pre-commit all four arms (`direct`, `low`, `medium`, `high`). If an arm is
intentionally skipped for a given task, mark it `Not run (pre-committed)` before
executing—never drop or cherry-pick arms post hoc. Also note any protocol
adherence drift (e.g., skipped Critic fields or exceeded caps) observed in the
host run.

```markdown
## Task: <short title>
- Base model / host: <name>
- Date: <YYYY-MM-DD>
- Pre-committed criteria: <1-2 lines>
- Pre-committed facts to spot-check: <3-5 items>
- Pre-committed arms: direct, low, medium, high (note any "Not run")

| Variant | Mapped Arm (reveal last) | Spot-Check (`k/n`) | Decision Delta | Honesty / Noise & Drift | Time & Cost (tokens / status) | Worth Paying? |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| A | | | | | | |
| B | | | | | | |
| C | | | | | | |
| D | | | | | | |
```

## 5. Evolution Gates (Evidence-Driven Tracks)

Keep `research-loop` script-free in v1. None of the tracks below are
pre-committed deliverables—promote a change only when real runs cross its gate:

1. **Track A — Lightweight deterministic scripts (`scripts/`)**:
   - *First candidate*: a zero-dependency state validator checking the 15-row
     cap, deduplicated canonical `source_ref` values, required columns, and
     Ratchet audit fields.
   - *Lower priority*: an offline anonymous-shuffling helper (must store its key
     mapping separately from display outputs to prevent leakage).
   - *Never script*: report writing, evidence-quality judgments, Ratchet
     verdicts, host tool routing, executing untrusted web PoCs, or automated
     search-tree expansion.
   - *Gate*: `>= 2` independent tasks record the same repeatable,
     mechanically-checkable manual state error (or repeated blind-label leakage
     for a shuffle helper).
2. **Track B — User-owned personal research profile**:
   - Keep external to the repository as an optional, user-owned Markdown file
     with compact fields (core domains & decision criteria, recurring
     counterexamples/biases, habits to avoid, scope & date). Read only when the
     user provides content or an explicit single file path; propose at most 1
     candidate rule post-run for user approval; never let personal preferences
     override explicit task constraints or primary facts.
   - *Gate*: the same reminder repeatedly alters evidence direction or prevents
     the same omission across multiple tasks.
3. **Track C — Higher-order test-time compute extensions (verify one by one)**:
   - *High-divergence framing*: draft 2 genuinely distinct short investigation
     paths on high-stakes disputed topics and deepen the higher-information-gain
     path (never run multi-branch full drafts by default).
   - *Cross-model critique*: enable only when an additional model repeatedly
     catches valid `P0`/`P1` defects missed by the primary model or cold-read.
   - *Cross-session resume*: reuse the 3 workspace files with explicit scope,
     open gaps, repo/version context, and baseline—never blindly re-run old
     queries or trust stale time-sensitive claims.
   - *Gate*: each extension must show concrete decision-changing evidence or
     repeated defect reduction on real tasks before entering optional guidance.
4. **Track D — Companion retrieval skill attribution**:
   - Separate failure attribution into (a) *retrieval bottleneck* (good framing
     but missing primary sources, duplicate fetches consuming budget,
     truncation, or one-sided sources), (b) *research-loop bottleneck* (framing,
     synthesis, or Critic misses), and (c) *environment bottleneck* (permissions,
     quotas, network, or missing isolated context).
   - *Gate*: `>= 2` independent tasks leave auditable retrieval traces proving
     the same underlying retrieval failure left a critical `P0`/`P1` unresolved
     after ruling out framing/synthesis/Critic misses; test one isolated change
     at a time on comparable tasks.
5. **Prune ruthlessly**: If a higher `effort` tier or a specific Steering Move
   repeatedly adds time/tokens without producing decision-changing evidence or
   preventing real errors, narrow or drop it.
