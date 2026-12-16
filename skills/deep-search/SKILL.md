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

Follow your global tiered web search routing policy and use this skill **only**
for **Tier 3** (routine single-hop lookups, clean single-angle lookups, and
single-site map-then-fetch stay outside this skill). If no routing policy
exists, activate it when multi-angle deep web research or primary-source
verification is needed.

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
     configured search tracks are available (single-search-tool environments
     must use the single-track `research_core.py` path below rather than
     spawning failing dual-track jobs). On
     `failure_class="worker_runtime_unavailable"`, do not treat as partial
     coverage; fall back to the next tier below.
   - **Worker spawning + Python**: fan out isolated workers and pass normalized
     JSON through [scripts/research_core.py](./scripts/research_core.py)
     (`gate` -> `prepare` -> `finalize`).
   - **Single agent + Python**: run bounded searches/fetches directly (cap at
     2–3 angles, <=3 fetches) and run `scripts/research_core.py`.
   - **No Python**: follow the inline checklist (orient-first, drop
     SEO/mirror noise, verify primary sources if fetch exists, never invent
     URLs, cap confidence when unverified); never claim deterministic script
     checks ran.

## Scope & Output Hygiene Boundaries

### Responsibilities (Owns)
- Multi-angle search and deterministic noise/authority filtering.
- Primary-source full-page verification with canonical URL resolution and verbatim anchors.
- Bounded gap/conflict follow-up and structured grounded Brief generation.

### Non-Responsibilities (Does NOT Own)
- Long-form multi-chapter report authoring, TOC orchestration, cross-chapter
  editorial coordination, or external review logs.

### Output Hygiene Rule (Hard Boundary)
1. **Never leak internal workflow terminology or telemetry into reader-facing
   answers, report prose, or headings**: do **not** mention `Phase 1/2/2.5/3`,
   `Wave`, `Track A/B`, `deep-search`, `web_fetch`, `distiller`,
   `gaps_and_caveats`, `straggler_cancelled`, `grok_provider_error`,
   `tavily_fallback`, raw SHA-256 digests, or `metrics/*.json` paths.
2. **Use natural domain prose for evidence boundaries**: write natural phrases
   such as "confirmed by the official technical report", "verified in primary
   documentation", "independent benchmarks show conflicting results", or
   "pending primary-source confirmation". Include execution telemetry in a
   separate appendix **only** when the user explicitly requests an audit log.
3. **Do not pad sections with retrieval excuses**: bound genuine evidence
   limits concisely in 1–2 sentences rather than explaining fetch errors.

## Choose a `depth` Tier (Speed vs Depth vs Cost)

Pick the lowest tier that satisfies the accuracy bar; do not blindly default to
`"standard"`:

| `depth` | Pipeline | Use When |
| --- | --- | --- |
| `"quick"` | Phase 1 dual-track search + authority/noise gate (no `web_fetch`, no 2nd hop, no LLM synthesis) | Main session is crowded and fast, isolated multi-angle scouting is enough |
| `"standard"` *(default)* | Phase 1 -> noise gate -> Phase 2 primary `web_fetch` (1–4 URLs) -> Source Registry + Phase 3 synthesis | Routine Tier 3 research needing verified primary sources and a clean brief |
| `"deep"` | Phase 1 -> noise gate -> Phase 2 primary `web_fetch` (up to 6 URLs) -> Phase 2.5 zero-cost pre-gate + bounded 2nd hop (`0..3`, default `2`) -> Phase 3 synthesis | High-stakes evaluation, architecture/tech selection, disputed benchmarks, competing claims, or fast-moving migrations |

## Orient-First & Orthogonal Decomposition (`deep` / Multi-Angle)

1. **Clarify only if genuinely ambiguous (`deep` only)**: before starting a
   multi-minute `deep` run, ask 1–2 concise clarifying questions only when
   critical scope (target versions, candidates, timeframe, or decision
   criteria) is truly unclear.
2. **Orient first on unfamiliar or fast-moving topics**: if exact official
   naming, active version lines, or key ecosystem candidates are unfamiliar,
   run **1 quick exploratory web search** in the main session to map the landscape before
   decomposing `queries`. Use that map to sharpen terms, but avoid hard-locking
   `include_domains` unless the user asked for a specific site (so
   counter-evidence is not filtered out).
3. **Scale angle count to model speed**:
   - Fast workers (`model="flash"`, default): **4–6** orthogonal angles for
     `deep` (hard max `6`; never a Cartesian product).
   - Slow or high-thinking workers (`model="inherit"` or `"pro"`): cap at
     **2–3** high-leverage orthogonal angles.
4. **Horizontal x Vertical template** *(complex `deep` / multi-angle only; skip
   on `quick` or narrow lookups)*:
   - **Horizontal (Breadth, 2–3 angles)**: (1) Official specs & baseline;
     (2) Alternatives & ecosystem fit; (3) Counter-evidence, pitfalls &
     production failure modes.
   - **Vertical (Depth, 1–3 angles)**: (4) Internals & design mechanism;
     (5) Empirical benchmarks & methodology; (6) Timeline, breaking changes &
     deprecations *(optional)*.
5. **Start short & broad**: write crisp Phase 1 queries (4–8 high-signal terms,
   not bloated sentences) so search engines surface primary docs/papers rather
   than SEO listicles; leave deep citation drilling to Phase 2 and Phase 2.5.

## Steps

1. **Scope & formulate queries** using the tier decision rules and Orient-First
   guide above: pass either a single `query` (with optional `focus`) or a
   `queries` list (max `6` angles), plus optional filters (`recency_days`,
   `include_domains`, `exclude_domains`, `strict_primary`) only when needed.
2. **Execute via the highest available runtime path**:
   - **Programmable workflow path (fastest & cleanest)**: run
     [scripts/dual_search.py](./scripts/dual_search.py) via the workflow runner
     (pass the absolute `ScriptPath`, `Cwd: "<SKILL_DIR>"`, `WaitMsBeforeAsync: 0`):

     ```json
     {
       "queries": [
         {"query": "<angle 1: official specs>", "focus": "<criteria>"},
         {"query": "<angle 2: benchmarks & pitfalls>", "focus": "<criteria>"}
       ],
       "depth": "deep",
       "recency_days": 180
     }
     ```

   - **Portable Python CLI path (worker-spawning or single-agent)**: run
     searches, then call [scripts/research_core.py](./scripts/research_core.py)
     (`python3 <SKILL_DIR>/scripts/research_core.py <cmd> [--input <json>]`):
     1. `gate` -> clean `tracks` and select `fetch_candidates`.
     2. Fetch primary URLs (if available), then `prepare` -> normalize
        verifications, check `followup_assessment`, build `source_registry` +
        `<=28KB` `phase3_packet`. In `deep` mode, if
        `rerun_prepare_after_followup` is `true`, execute follow-ups, merge
        into `grouped`, and **rerun `prepare` once** before synthesis.
     3. Synthesize a candidate brief citing `S1..Sn` IDs only (or omit for
        fallback) and run `finalize` for hydration, confidence ceilings, and
        Citation Gate.
     See [references/architecture.md](./references/architecture.md) for CLI
     fields, noise-gate layers, and fallback mechanics.

   Key tuning parameters (`dual_search.py` & core equivalents):
   - `depth`: `"quick"` | `"standard"` *(default)* | `"deep"`; `strict_primary`
     *(default `false`)*; `include_raw` *(default `false`)*.
   - `model` *(default `"flash"`)* / `synthesis_model` *(defaults to `model`;
     on capacity errors rerun with `"inherit"` and 2–3 angles)*.
   - `timeout_sec` *(default `90`)*; `synthesis_timeout_sec` *(default
     `max(timeout_sec, 150)`)*.
   - `straggler_grace_sec`: default `25` (cancels stalled stragglers after
     quorum + full angle coverage; `0` disables).
   - `max_concurrency` *(default `4`, auto `2` on `"inherit"`/`"pro"`)*.
   - `max_fetch_urls`: `0..6` *(defaults: `0` quick, `2` single, `min(angles, 4)`
     standard, `min(angles, 6)` deep; auto-caps at `3` on slow models)*.
   - `max_followup_tasks`: `0..3` *(default `2`, `0` skips Phase 2.5)*;
     `fetch_max_chars`: `18000` (`standard`) / `30000` (`deep`).
3. **Inspect the returned JSON**:
   - In `standard` / `deep`: read `brief` (`executive_summary`,
     `verified_facts`, `conflicts`, `gaps_and_caveats`, `top_sources`) and
     `stats`. If `stats.distilled_mode == "deterministic_fallback"`, treat
     `brief` as a grounded deterministic summary and inspect
     `distillation_fallback`.
   - In `quick`: read cleaned `tracks` (or `angles[].tracks`) and `stats`.
4. **Targeted main-session fallback (only when genuinely needed)**:
   - **Missing deep page**: if a site-map tool exists, run at most **1** map
     call followed by at most **1** fetch; if mapping fails, fall back to
     search rather than retrying.
   - **Live JS-rendered or authenticated page**: if a critical primary source
     was unreadable by static fetch — and is **not** gated by a CAPTCHA or
     anti-bot challenge — inspect at most **1–2** key URLs via an available
     browser inspection tool instead of retrying static fetch.
5. **Synthesize & deliver in one coherent pass**:
   - Never split report writing across fragmented agents. Write in clear,
     direct prose in the user's language with inline clickable canonical
     citations, prioritizing `confidence="high"` verified facts and strictly
     obeying the **Output Hygiene Rule**.
   - **Lead with a 2-sentence top-line summary** stating the bottom-line answer
     or decision first.
   - **Include a brief `Unresolved` / `分歧与未决项` section** whenever sources
     materially conflict or key data remains unverified, framed in natural
     domain terms.
   - **Artifact routing**: for substantial `deep` reports when an Artifact
     Directory is available, write the full report as an artifact and keep chat
     output to a concise pointer plus key decisions/open questions; reply
     directly in headless/CLI sessions or for concise answers.
   - **Optional fresh-eyes verification (high-stakes/data-heavy only)**: spawn
     **1** clean read-only subagent with only the draft report,
     `brief.verified_facts` (including `verbatim_excerpts`), and
     `brief.conflicts` to audit numbers/units, attribution, and overclaiming.
