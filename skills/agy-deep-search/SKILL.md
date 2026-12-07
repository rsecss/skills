---
name: agy-deep-search
description: >-
  Tier 3 isolated, noise-filtered deep web research for Antigravity (AGY) via
  run_workflow with speed/depth tiers (quick | standard | deep): orient-first
  scoping, Phase 1 dual-track search with straggler guard and model-aware
  scaling, three-layer deterministic authority/noise gate, Phase 2 isolated
  web_fetch verification with canonical URL resolution and partial-gap
  tracking, Phase 2.5 zero-cost pre-gated bounded 2nd hop, and Phase 3
  Source-Registry thin synthesis with deterministic confidence calibration,
  zero-loss fallback, and optional high-stakes fresh verification. Activate
  only for Tier 3 per global AGENTS.md routing rules.
license: MIT
compatibility: >-
  Antigravity (AGY) only: requires AGY run_workflow runtime, built-in
  search_web, grok-search-rs MCP server (web_search + web_fetch), and Python
  3.8+. End-to-end verified on Windows + Antigravity across quick, standard,
  and deep tiers.
---

# AGY Deep Search (Tier 3 Tiered Isolated Research)

Follow your global `AGENTS.md` tiered web search routing policy and use this
skill **only** for **Tier 3** (routine single-hop lookups, standard dual-track
lookups, and single-site `web_map` -> `web_fetch` stay outside this skill). If
no global routing policy exists, activate it when multi-angle deep web research
or context-isolated primary verification is needed.

If the workflow returns `failure_class="worker_runtime_unavailable"`, do **not**
treat it as partial search coverage; explicitly fall back to Tier 2 parallel
search in the main session (or rerun from a coordinator context with required
worker and MCP tools).

## Scope & Output Hygiene Boundaries

### Responsibilities (Owns)
- Context-isolated multi-angle dual-track search and deterministic noise/authority filtering.
- Primary-source full-page verification (`web_fetch`) with canonical URL resolution and verbatim anchors.
- Bounded gap/conflict follow-up and structured grounded Brief generation.

### Non-Responsibilities (Does NOT Own)
- Long-form multi-chapter report authoring, book/document table-of-contents
  orchestration, cross-chapter editorial coordination, or external review logs.
  Those belong to the main-session coordinator or an upper publishing workflow.

### Output Hygiene Rule (Hard Boundary)
1. **Never leak internal workflow terminology or telemetry into reader-facing
   answers, report prose, or headings**: do **not** mention `Phase 1/2/2.5/3`,
   `Wave`, `Track A/B`, `agy-deep-search`, `web_fetch`, `distiller`,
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
   run **1 quick `search_web`** in the main session to map the landscape before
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
2. **Run [scripts/dual_search.py](./scripts/dual_search.py)** via `run_workflow`
   (resolve `<SKILL_DIR>` from this `SKILL.md` path, pass the absolute path as
   `ScriptPath`, `WaitMsBeforeAsync: 0`, `Description: "Tiered isolated deep web research"`):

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

   Key optional tuning parameters (see
   [references/architecture.md](./references/architecture.md) for full internal
   guardrails, noise-gate layers, Source Registry compaction, and fallback
   mechanics):
   - `depth`: `"quick"` | `"standard"` *(default)* | `"deep"`.
   - `model`: default `"flash"` for search, fetch, planner, and follow-up
     workers; if `flash` hits upstream `503` capacity errors, rerun with
     `"model": "inherit"` (and reduce angles to 2–3).
   - `synthesis_model`: override for Phase 3 distiller only (defaults to
     `model`; pass `"inherit"` explicitly only when heavy semantic synthesis is
     needed).
   - `timeout_sec`: default `90` per job (excluding queue wait);
     `synthesis_timeout_sec`: default `max(timeout_sec, 150)`.
   - `straggler_grace_sec`: default `25` (once a majority of started jobs finish
     with full angle coverage, cancels stalled stragglers after this grace
     window instead of stalling the whole phase; set `0` to disable).
   - `max_concurrency`: default `4` on fast models (`2` automatically on
     `"inherit"` / `"pro"` unless explicitly set).
   - `max_fetch_urls`: `0..6` (defaults: `0` for `quick`, `2` for single-query,
     `min(angles, 4)` for multi-angle `standard`, `min(angles, 6)` for
     multi-angle `deep`; multi-angle defaults auto-cap at `3` on `"inherit"` /
     `"pro"` unless explicitly set).
   - `max_followup_tasks`: `0..3` (default `2`; set `0` to skip Phase 2.5).
   - `fetch_max_chars`: default `18000` (`standard`) / `30000` (`deep`).
   - `strict_primary`: default `false`; drops single-track secondary/SEO claims
     in angles that already have primary sources.
   - `include_raw`: default `false`; attaches cleaned `tracks`/`verifications`
     alongside `brief`.
3. **Inspect the returned JSON**:
   - In `standard` / `deep`: read `brief` (`executive_summary`,
     `verified_facts`, `conflicts`, `gaps_and_caveats`, `top_sources`) and
     `stats` (including `distilled_mode`, `confidence_downgrades`,
     `straggler_cancelled`, `followup_fetches`, `followup_searches`,
     `followup_planner_invoked`). If
     `stats.distilled_mode == "deterministic_fallback"`, treat `brief` as a
     grounded deterministic summary compiled from verified evidence and inspect
     `distillation_fallback`.
   - In `quick`: read cleaned `tracks` (or `angles[].tracks`) and `stats`.
4. **Targeted main-session fallback (only when genuinely needed)**:
   - Usually unnecessary in `standard` / `deep`.
   - **Missing deep page / single unresolved static URL**: run at most **1**
     `grok-search-rs` `web_map` (small `max_results`, candidates only) to
     locate the exact page, followed by at most **1** `web_fetch`. If `web_map`
     fails, fall back to search rather than retrying `web_map`.
   - **Live JS-rendered or authenticated page**: if a critical primary source
     was unreadable via `web_fetch` due to client-side rendering or existing
     local session auth — and is **not** gated by a CAPTCHA or anti-bot
     challenge — inspect at most **1–2** key URLs via `chrome-devtools` MCP (or
     recommend `/browser` to the user) instead of retrying `web_fetch`.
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
   - **Optional fresh-eyes verification (high-stakes or data-heavy reports
     only)**: for critical architecture selections, dense benchmark tables, or
     pricing/compliance comparisons, spawn **1** read-only `research` subagent
     with a clean context containing only the draft report plus
     `brief.verified_facts` (including `verbatim_excerpts`) and
     `brief.conflicts` to audit exact numbers/units, source attribution, and
     claims that overreach the cited excerpts before finalizing.
