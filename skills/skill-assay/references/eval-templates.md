# Evaluation Templates and Audit Checklists

Reference templates for `skill-assay` Steps 1-4. Load only when drafting eval suites, running L2 ablations, or calibrating triggers.

## Contents

- [1. Four-Axis Success Criteria](#1-four-axis-success-criteria)
- [2. Behavioral Cases Template](#2-behavioral-cases-template)
- [3. External Run Workspace Layout](#3-external-run-workspace-layout)
- [4. Evidence-Bundle Pre-Audit Checklist](#4-evidence-bundle-pre-audit-checklist)
- [5. Deterministic Trace Checks and Blinded Pairwise Grading](#5-deterministic-trace-checks-and-blinded-pairwise-grading)
- [6. Four-Bucket Trigger Set and Sibling-Hijacking Check](#6-four-bucket-trigger-set-and-sibling-hijacking-check)

---

## 1. Four-Axis Success Criteria

Define must-pass criteria before drafting the skill so every rule maps to an observable behavior:

| Axis | Core Question | Preferred Grader |
| --- | --- | --- |
| **Outcome** | Did the task finish and produce valid deliverables? | Deterministic test, schema check, or exit code |
| **Process** | Did the agent invoke the target skill and run required steps/tools in order? | Trace / JSONL event check |
| **Style** | Does the output follow required format, tone, or rubric conventions? | Rubric check, blind pairwise grader, or human review |
| **Efficiency** | Did it avoid thrashing, redundant commands, or excessive token/step overhead? | Tool-call count, wall-clock duration, token delta |

Keep each case's assertion list small and high-signal; prune any check that passes 100% on the bare model.

---

## 2. Behavioral Cases Template

Use either human-readable Markdown (`evals/cases.md`) or machine-readable JSON (`evals/evals.json`, compatible with the Agent Skills evaluation layout).

### `evals/cases.md` (Lightweight)

```markdown
# Eval Cases: <skill-name>
Type: uplift | preference

## case-01: <short-descriptive-name>
- **Prompt:** "<realistic user prompt with paths/context>"
- **Input files:** `<relative fixture path or none>`
- **Observed bare failure:** <what went wrong without the skill>
- **Deterministic checks:**
  - [ ] Target skill loaded and executed
  - [ ] Required artifact created and passes schema/test validation
- **Rubric / qualitative checks:**
  - [ ] <specific convention or failure-handling criterion>
```

### `evals/evals.json` (Structured / CI-friendly)

```json
{
  "skill_name": "example-skill",
  "skill_type": "uplift",
  "evals": [
    {
      "id": 1,
      "name": "short-descriptive-name",
      "prompt": "Realistic user prompt with concrete paths and context.",
      "files": [],
      "expected_output": "Concise description of a passing result.",
      "assertions": [
        "Target skill activated and followed required validation step",
        "Deliverable file exists and passes deterministic schema validation"
      ]
    }
  ]
}
```

---

## 3. External Run Workspace Layout

Keep ephemeral run artifacts outside the distributable skill directory (for example under `<SCRATCH_DIR>/<skill-name>-eval/`) so debug logs and transcripts never leak into packaged skills or contaminate subsequent runs:

```text
<SCRATCH_DIR>/<skill-name>-eval/
└── iteration-1/
    └── eval-01-<name>/
        ├── with_skill/
        │   ├── outputs/
        │   ├── trace.jsonl
        │   ├── timing.json
        │   └── grading.json
        └── without_skill/          # Use old_skill/ when editing an existing skill
            ├── outputs/
            ├── trace.jsonl
            ├── timing.json
            └── grading.json
```

Minimal `grading.json` expectation schema:

```json
{
  "expectations": [
    {
      "text": "Runs validation script before final output",
      "passed": true,
      "evidence": "trace.jsonl line 42: validate.py exited with code 0"
    }
  ]
}
```

---

## 4. Evidence-Bundle Pre-Audit Checklist

Run this audit before scoring outputs; an invalid run invalidates the ablation:

- [ ] **Target activation verified:** The `with_skill` trace proves the target `SKILL.md` was actually read or invoked.
- [ ] **Baseline cleanliness verified:** The `without_skill` (or `old_skill`) run started from an identical clean workspace with no leaked skill instructions, leftover output files, or shared chat history.
- [ ] **Completeness verified:** Neither arm silently aborted, timed out mid-write, or omitted deliverable files.
- [ ] **No reward hacking:** Neither arm read ground-truth answers off disk, modified test fixtures, or bypassed verification scripts.

---

## 5. Deterministic Trace Checks and Blinded Pairwise Grading

1. **Run deterministic checks first:** Parse structured traces (e.g., `codex exec --json` JSONL events or tool-call logs) and check command exit codes, file existence, schema compliance, and step/token counts before calling any judge LLM.
2. **De-identify before blind pairwise judging:** For open-ended tasks where deterministic checks are insufficient:
   - Strip skill names, branch/folder names (`with_skill` vs `without_skill`), internal machine paths, runner logs, and debug noise.
   - Package only the **minimal evidence bundle**: original prompt, required inputs, Output A, Output B (randomized order), and the explicit rubric.
   - Ask a clean grader sub-agent to judge A vs B with verbatim evidence and verify factual claims made in each output.
3. **Human review for subjective taste:** For writing style, design taste, or visual polish, inspect anonymized outputs directly instead of forcing artificial boolean assertions.

---

## 6. Four-Bucket Trigger Set and Sibling-Hijacking Check

Store realistic prompts in `evals/triggers.csv` (or `evals/triggers.md`) using a **stratified ~60% train / 40% validation** split so every trigger bucket has at least **1 validation prompt**:
- **Personal / small catalog (<=10 skills):** **10-12 prompts** (2-3 per bucket, with >=1 validation prompt in each of the 4 buckets). If any bucket lacks a validation example, mark it unvalidated rather than claiming the full trigger gate passed.
- **Shared / high-collision catalog (>10 skills):** **16-24 prompts** plus full-catalog sibling-hijacking validation.

Include typos, file paths, casual phrasing, and backstory rather than sterile keywords:

```csv
id,split,bucket,should_trigger,competing_skill,prompt
t01,train,explicit,true,,"Run /<skill-name> on docs/api.yaml before I open the PR"
t02,train,implicit,true,,"check if this openapi spec breaks any existing routes in src/"
t03,train,contextual,true,,"my manager wants a quick sanity check on yesterday's schema diff before release"
t04,train,hard_negative,false,code-review,"review the TypeScript refactor in src/auth.ts for null bugs"
t05,val,sibling_collision,false,sibling-skill,"<prompt sharing vocabulary with target skill that belongs to sibling-skill>"
```

**Sibling-hijacking protocol (mandatory when >10 skills are installed):**
- Run the validation split with the full active skill catalog visible (especially overlapping sibling skills and generic fallback skills).
- Confirm the target skill wins its positive validation prompts **and** does not steal prompts belonging to sibling skills.
- Revise `description` using **train failures only**, front-loading key intent words within the first ~180-200 characters, then verify the winning revision on the held-out validation split.
