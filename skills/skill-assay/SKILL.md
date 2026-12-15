---
name: skill-assay
description: Create, edit, lint, debug, and audit agent skills with tiered isolated tests. Use when scoping, drafting, fixing failures/misfires/hijacking, tuning descriptions, or pruning after model upgrades.
---

# Skill Assay

Build, verify, lint, and prune agent skills so every instruction earns its context cost through isolated evidence rather than intuition.

## When Not to Use

- One-off prompts or non-repeating tasks — handle directly in chat.
- Always-on repo facts, style rules, global guardrails, or under-10-line inline conventions — place in `AGENTS.md`/`CLAUDE.md`/rules instead of a skill.
- External API or tool access — expose via MCP servers or CLIs, reserving skills for the procedural workflow on top.

## 0. Gate Scope and Pick Effort Tier First

Create a **skill** only for repeatable, on-demand multi-step procedures with a single clear responsibility (1-3 focused skills per task beat monolithic bundles). Match verification effort to change risk:

- **L0 (Direct edit):** Typos, broken links, or minor wording tweaks on an existing skill. Run static validation only: `python <SKILL_DIR>/scripts/lint_skill.py <target-skill-dir>` (`<SKILL_DIR>` = directory containing this `SKILL.md`; without Python, manually verify frontmatter `name == dir`, `description <= 1024`, zero secrets/personal paths, and valid one-hop links).
- **L1 (Smoke ablation):** Adding one rule or patching one observed failure. Run static lint plus 1 isolated before/after check on the 1-2 triggering cases.
- **L2 (Full gate):** New core skill, major workflow restructure, or post-upgrade audit. Run all steps below with 3-5 diverse real cases and 2-3 repeats per case.

**Done when:** Skill boundary is justified, effort tier is chosen, and scope matches that tier.

## 1. Ground in Real Failures and Classify

Run the target task on a bare agent first (or extract from real runbooks, API schemas, PRs, and task transcripts) and capture 3-5 realistic failures in `evals/cases.md` (or `evals/evals.json` — see [eval-templates.md](./references/eval-templates.md)) with checkable criteria across **Outcome, Process, Style, and Efficiency**. Always ground drafts in real failure traces or operational artifacts rather than LLM imagination: ungrounded self-generated skills routinely underperform bare baselines.

- Drop trivial assertions that pass 100% without the skill (zero discriminative power).
- Tag the skill type:
  - `uplift`: Covers a current base-model gap. Re-test on major model upgrades and retire once the bare model passes.
  - `preference`: Encodes a specific workflow, format, or rubric. Measure adherence consistency rather than raw capability.

**Done when:** Every planned rule maps to an observed failure or explicit user preference.

## 2. Draft Minimal, Portable Structure

Store skills in a single source of truth (such as `.agents/skills/<kebab-case-name>/`, or `skills/<kebab-case-name>/` in a dedicated skills repo) and symlink where other hosts expect them. Load [host-portability.md](./references/host-portability.md) **only** when packaging, distributing, or auditing for multiple hosts (Antigravity, Claude Code, Cursor, Codex, OpenCode, Pi).

Apply three-tier progressive disclosure:

1. **`description` (<=1024 chars, single-line imperative, front-loaded):** Front-load the core job and primary trigger intent within the first ~180-200 chars so hosts that truncate long skill catalogs still match. State what the skill does, trigger branches (including implicit user phrasings), and exclusions only for likely near-misses. Disable auto-invocation (`disable-model-invocation: true`, or host equivalent) for explicit-only or side-effectful workflows.
2. **`SKILL.md` (under 500 lines):** Keep only steps shared by every branch, ranked by impact (`Critical` before polish), plus explicit `Inputs`/`Outputs` (when non-obvious), a concise non-redundant **Gotchas** section, and one-hop conditional load pointers.
3. **`references/` and `scripts/`:**
   - Keep `references/` strictly one link deep from `SKILL.md` (no chained links) and add a top TOC to any file over 100 lines.
   - Move deterministic schema checks, parsers, and brittle validations into `scripts/` with agent-friendly ergonomics: suppress verbose tracebacks, emit concise `ERROR` + `HINT` / `VALID OPTIONS` stdout, and document or parameterize numeric thresholds.

Authoring and safety constraints:

- **Security and Trust Gate (blocking before eval):** Never hardcode secrets, machine-specific paths, or unreviewed external fetches; audit any `allowed-tools` pre-approval and script side effects. Enforce non-negotiable safety or precondition invariants in executable scripts or host hooks rather than prompt text alone (prompt rules are probabilistic and vulnerable to pre-load or persona bypasses; verify scripts/hooks fail closed on missing permissions or unquoted paths).
- **Complexity and Failure Contract:** For heavyweight or fragile pipelines, state applicability boundaries, expected cost, explicit `On Failure` handling, and a lightweight fallback path so the skill never traps the agent in an over-engineered recipe.
- **Freedom and clarity:** Explain the **why** behind flexible rules (reserving hard bans for safety guardrails paired with positive actions); give one default path instead of a menu; enforce `plan -> script-validate -> execute` for brittle sequences; end every step with a checkable completion criterion.
- **Portability hygiene:** Use POSIX `/` paths, consistent terminology, no time-sensitive date conditionals (collapse legacy notes under deprecated), and omit environment facts discoverable via one command or read (`--help`, config files, directory tree).

When a target directory exists on disk, run `python <SKILL_DIR>/scripts/lint_skill.py <target-skill-dir>` (and `skills-ref validate` if installed; without Python, run the manual L0 checks above). Treat `lint_skill.py` as a black-box CLI (`--help` for flags); do not read its source code during audits, and do not instruct end users to run internal `skill-assay` scripts unless they have this skill installed.

**Done when:** Static validation passes with zero security or portability blockers, no rule duplicates environment truth, and branch-only details sit behind one-hop conditional pointers.

## 3. Run Isolated Sub-Agent Ablation

Change one variable per run. Execute every comparison in fresh, isolated sub-agent sessions with identical prompts and tools (repeat 2-3 times for L2 to expose variance). Store ephemeral run traces and outputs in an external scratch workspace (e.g., `<SCRATCH_DIR>/<skill>-eval/iteration-N/`) rather than inside the distributable skill directory.

*Capability degradation:* If the current host lacks sub-agents, run fresh isolated CLI or standalone session invocations (e.g., `codex exec --json` or a clean session) to preserve context isolation.

1. **Evidence-bundle pre-audit:** Before scoring, verify the assisted run actually loaded and followed the target skill, the baseline run did not leak the skill (in multi-skill workspaces, unregister or disable the target skill during `bare` runs so it cannot auto-trigger), outputs are complete, and no run reward-hacked (such as reading ground-truth files off disk).
2. **Deterministic checks before LLM or human grading:** Script objective checks over execution traces and artifacts first (skill invoked, command exit codes, expected files, schema/format validity, token and step budgets). Load [eval-templates.md](./references/eval-templates.md) **only** when authoring eval suites, blind grading packets, or trigger tables. For open-ended or subjective tasks, either run **blind pairwise grading** (strip labels, internal paths, and runner logs, randomize A/B order, and pass anonymized outputs to a grader sub-agent) or use lightweight human review instead of forcing brittle mechanical assertions.
3. **Comparison modes:**
   - **Whole-skill ablation (new skill or model upgrade):** Compare `bare model` vs `model + skill` on `evals/cases.md`.
   - **Clause leave-one-out (L1, edits, or regressions):** When debugging a regression from recent edits, run `current skill` vs `current + edit` (one rule at a time) **before** rewriting `SKILL.md`. Delete any clause that causes no measurable behavioral shift (no-op) or regresses existing cases.
   - **Cross-model / cross-host spot check (L2 shared skills):** When distributing across model tiers or hosts, spot-check both flagship and lighter models (or primary target hosts), as realized uplift varies across `model x harness`.

Audit execution **transcripts**, not just final outputs:

- Check per-case regressions; never rely on aggregate average pass rate alone.
- When pass rates saturate, compare trajectory efficiency (total tool calls and steps to first valid action) alongside token and latency deltas.
- If an eval fails or regresses, prefer simplifying or pruning instructions before stacking new rules.
- If multiple runs independently write the same helper script, bundle it into `scripts/`.
- Generalize fixes into reusable principles rather than patching for one test prompt.

**Done when:** Evidence pre-audit passes, deterministic or blind checks confirm repeatable per-case uplift with acceptable trajectory cost, and repeated helper logic is extracted into `scripts/`.

## 4. Calibrate Trigger Discovery (L2 or Description Edits)

Maintain `evals/triggers.md` (or `.csv` — see [eval-templates.md](./references/eval-templates.md)) with realistic prompts (file paths, casual phrasing, typos, noisy context) across 4 buckets: explicit invocation, implicit direct intent, noisy contextual intent, and near-miss hard negatives (shared keywords, wrong intent).

- Split 60% train / 40% validation. Revise `description` only from train failures and select the winning version by validation score without stuffing prompt-specific keywords.
- **Multi-skill collision check (>10 skills installed):** Test the target skill inside a realistic catalog alongside competing sibling and generic fallback skills to confirm it wins its own prompts and does not hijack sibling prompts.

**Done when:** Validation achieves high positive recall, zero false triggers on hard negatives, and zero sibling hijacking.

## 5. Run Field Reflection, Telemetry, and Retirement

- **Telemetry and lifecycle:** Track skill invocations via a lightweight hook log (or periodic manual/git audit where hooks are unavailable) to surface zero-usage skills (either **obsolete** or **under-triggering**). Using default reference thresholds (e.g., 30 days stale / 90 days archive — tune to your workflow cadence), mark non-pinned zero-usage skills stale and archive them on expiry — **except explicitly pinned (`pin`) low-frequency critical skills** (such as incident rollback or release security audits) that are manual-only by design. If a zero-usage `uplift` skill still shows real uplift on bare re-test, treat it as under-triggering and calibrate its `description` via Step 4 rather than letting it expire.
- **On real-world drift:** Before patching `SKILL.md`, ask the failing agent which missing or ambiguous context caused the detour, then convert that root cause into a minimal L1 edit. Review any agent-generated `SKILL.md` with the same rigor as external code.
- **On model upgrades:** Rerun `evals/cases.md` on the bare model for all `uplift` skills. Archive or delete any skill whose baseline now matches assisted pass rate and efficiency.

## Gotchas

- **Stale host cache or broken links:** Static lint can pass while a host still executes an older cached copy, ignores a broken Windows symlink/junction, or resolves a shadowed duplicate skill from a higher-precedence directory — confirm the exact loaded version in the run trace.
- **Collateral sibling drift:** Tightening or widening one skill's `description` to boost its recall can silently siphon prompts from previously healthy neighboring skills; always re-check adjacent siblings on the validation split.
- **Single-run variance mirage:** Identical prompts can flip pass/fail across runs due to model non-determinism; do not promote an L2 structural change from a 1-shot run without repeats.
