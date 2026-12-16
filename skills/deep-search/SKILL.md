---
name: deep-search
description: >-
  Conduct multi-angle deep web research with primary-source verification and
  noise filtering to produce cited briefs (Tier 3). Use for broad landscape
  surveys, conflicting public claims, or tracing primary docs and pitfalls
  across web sources. Do not use for routine single-angle lookups, single-URL
  reads, or specific library API docs.
license: MIT
compatibility: >-
  Host-agnostic: Python 3.8+ stdlib for scripts/research_core.py (or inline
  checklist without Python); optional scripts/dual_search.py accelerator when
  programmable async worker workflows (agent + parallel) are available.
---

# Deep Search (Tier 3 Capability-Degrading Research)

Use this skill **only** for **Tier 3** multi-angle web research or
primary-source verification (routine single-hop lookups and single-site
map-then-fetch stay outside this skill).

## Capability-Based Execution Routing

Inspect the **actual tools available** and route along three orthogonal axes
(never branch by host brand):

1. **Search tools**: `>=2` independent tools -> dual-track search; `1` tool ->
   single-track with honest `track` provenance (never spoof dual-track;
   unverified claims cap below cross-track `high`); `0` tools -> fail closed.
2. **Page-fetch tool**: available -> Phase 2 primary verification + verbatim
   excerpts; unavailable -> skip verification, lower confidence, and mark
   unverified (do **not** silently rewrite `depth` to `"quick"`).
3. **Orchestration & Python**:
   - **Programmable async workflow (`agent` + `parallel`) with dual search tools**:
     run [scripts/dual_search.py](./scripts/dual_search.py) **only** when both
     search tracks are available (single-search-tool runtimes must stay on a
     single-track path below). Treat `failure_class="worker_runtime_unavailable"`
     as zero coverage and fall back to the next tier.
   - **Multi-worker spawning + Python (for broad `deep` fan-out)**: when running
     a multi-angle `deep` survey across isolated workers producing structured
     JSON tracks, pass normalized JSON through
     [scripts/research_core.py](./scripts/research_core.py) (`gate` ->
     `prepare` -> `finalize`). For focused `standard` questions, stay on the
     lightweight path below even if subagent spawning exists.
   - **Single agent (or focused `standard` without workflow script)**: run
     bounded direct searches and fetches (`2–3` angles, `<=3` primary fetches)
     using the **inline verification & hygiene checklist** (orient-first, drop
     SEO/mirror/proxy noise, strip tracking params like `utm_*`, verify primary
     pages if fetch exists, cap confidence when unverified, never invent URLs).
     Do **not** hand-serialize multi-stage JSON payloads through
     `scripts/research_core.py` from a single-agent loop, and never claim
     deterministic script checks ran.

## Scope & Output Hygiene Boundaries

- **Responsibilities (Owns)**: Multi-angle search, noise/authority filtering,
  primary-source verification with canonical URLs, bounded gap/conflict
  follow-up, and concise grounded briefs.
- **Non-Responsibilities**: Long-form multi-chapter report authoring, TOC
  orchestration, cross-chapter editorial coordination, or external review logs.

### Output Hygiene Rule (Hard Boundary)
1. **Never leak internal workflow terms, host markers, or dirty URLs into
   reader-facing answers**: omit `Phase 1/2/2.5/3`, `Wave`, `Track A/B`,
   `deep-search`, `web_fetch`, `distiller`, `gaps_and_caveats`,
   `straggler_cancelled`, `grok_provider_error`, `tavily_fallback`, raw citation
   tokens, SHA-256 digests, `metrics/*.json` paths, redirect proxies,
   unofficial mirrors, and tracking query params (`utm_*`, `fbclid`, `gclid`).
2. **Use natural domain prose for evidence bounds**: e.g., "confirmed in the
   official advisory", "verified in primary documentation", or "pending
   primary-source confirmation". Bound genuine limits in 1–2 concise sentences;
   include execution telemetry only when explicitly requested.

## Choose a `depth` Tier & Avoid Over-Decomposition

Pick the **lowest** tier and fewest angles that satisfy the accuracy bar:

| `depth` | Pipeline | Use When |
| --- | --- | --- |
| `"quick"` | Phase 1 dual-track search + noise gate (no page fetch, no 2nd hop, no synthesis) | Fast isolated multi-angle scouting |
| `"standard"` *(default)* | Phase 1 (`2–3` angles) -> noise gate -> Phase 2 primary fetch (`1–4` URLs) -> Source Registry + synthesis | Focused single-entity/CVE/paper/feature questions or routine Tier 3 briefs |
| `"deep"` | Phase 1 (`4–6` angles on fast workers, `2–3` on slow) -> noise gate -> Phase 2 (`<=6` URLs) -> Phase 2.5 pre-gate + bounded 2nd hop (`0..3`) -> synthesis | **Broad multi-vendor landscape surveys**, multi-candidate architecture selections, or heavily contested cross-source evaluations |

- **Anti-over-decomposition gate**: Focused questions about a single paper,
  CVE, tool, or mechanism MUST default to **`"standard"` with `2–3` crisp
  angles** (4–8 high-signal terms each)—not `"deep"` with 5–6 angles.
- **Orient-First**: Ask 1–2 clarifying questions only when critical scope for a
  multi-minute `deep` run is genuinely ambiguous. On unfamiliar or fast-moving
  topics, run **1** quick exploratory search before decomposing queries; avoid
  hard-locking `include_domains` unless requested so counter-evidence survives.
  For the optional 6-angle `Horizontal x Vertical` template and tuning defaults
  (`straggler_grace_sec`, concurrency, timeouts), consult
  [references/architecture.md](./references/architecture.md) only when needed.

## Steps

1. **Do NOT preload internal files on routine runs**: invoke
   [scripts/dual_search.py](./scripts/dual_search.py) as a black-box workflow
   script using the contract below; open `references/architecture.md` or script
   source **only** when debugging failures, tuning `straggler_grace_sec` /
   timeouts, or wiring a custom multi-worker `research_core.py` JSON pipeline.
2. **Execute via the highest matching path**:
   - **Programmable workflow path**: call `scripts/dual_search.py` via the
     workflow runner (absolute `ScriptPath`, `Cwd: "<SKILL_DIR>"`,
     `WaitMsBeforeAsync: 0`):

     ```json
     {
       "queries": [
         {"query": "<angle 1: primary spec/advisory/paper>", "focus": "<criteria>"},
         {"query": "<angle 2: counter-evidence & limits>", "focus": "<criteria>"}
       ],
       "depth": "standard"
     }
     ```

     Optional args (pass only when overriding defaults): `recency_days`,
     `include_domains`, `exclude_domains`, `strict_primary`, `model` (default
     `"flash"`; on capacity errors rerun with `"inherit"` and 2–3 angles),
     `max_fetch_urls`, `max_followup_tasks`, `straggler_grace_sec`.
   - **Multi-worker + Python CLI path (broad `deep` fan-out)**: run workers,
     then invoke
     `python3 <SKILL_DIR>/scripts/research_core.py <gate|prepare|finalize>`
     (see [references/architecture.md](./references/architecture.md)).
   - **Single-agent or focused `standard` path**: run `2–3` focused searches +
     `<=3` primary fetches directly and apply the inline verification &
     canonical-URL hygiene rules.
3. **Inspect output once**: read the returned `brief` (`executive_summary`,
   `verified_facts`, `conflicts`, `gaps_and_caveats`, `top_sources`) and `stats`
   (in `quick`, read cleaned `tracks`). Never double-read both the step output
   file and the identical task log. If `stats.distilled_mode ==
   "deterministic_fallback"`, inspect `distillation_fallback`.
4. **Bounded main-session fallback (only for an unresolved load-bearing gap)**:
   - Run **at most 1–2 targeted primary fetches** (or 1 site-map + 1 fetch if a
     deep doc page is missing; 1–2 browser reads for non-CAPTCHA JS pages). Do
     **not** launch open-ended extra web searches after the workflow completes.
5. **Synthesize & deliver concisely in one pass**:
   - Write directly in the user's language, strictly scoped to the user's
     question (no tangential background essays, no unverified chart/figure
     guesses presented as facts), with clean inline canonical links and strict
     compliance with the **Output Hygiene Rule**.
   - **Lead with a 2-sentence top-line summary** stating the verdict first.
   - **Include a brief `Unresolved` / `分歧与未决项` section** when sources
     conflict or key details remain unverified.
   - **Artifact routing**: for substantial `deep` reports when an Artifact
     Directory exists, write an artifact and keep chat to a brief pointer; reply
     directly in headless/CLI sessions or for concise answers.
   - **Optional fresh-eyes verification (high-stakes/data-heavy only)**: spawn
     **1** clean read-only subagent with only the draft, `verified_facts`, and
     `conflicts` (zero searches, `<=400` words) to audit numbers and claims.
