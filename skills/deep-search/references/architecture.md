# Deep Search — Internal Architecture & Guardrails

Reference document for maintainers, portable CLI callers, and debugging.
Main-session callers do not need to load this file during routine runs; consult
it when invoking [scripts/research_core.py](../scripts/research_core.py) CLI,
tuning [scripts/dual_search.py](../scripts/dual_search.py), or auditing
provenance behavior.

## Contents

- [0. Core / Orchestrator Split & Portable Stateless CLI](#0-core--orchestrator-split--portable-stateless-cli)
- [1. Fail-Closed Runtime Guard & Capability Degradation](#1-fail-closed-runtime-guard--capability-degradation)
- [2. Three-Layer Deterministic Authority & Noise Gate](#2-three-layer-deterministic-authority--noise-gate)
- [3. Adaptive Concurrency & Straggler Stall Guard](#3-adaptive-concurrency--straggler-stall-guard)
- [4. Phase 2 Verification Contract & Canonical URL Hygiene](#4-phase-2-verification-contract--canonical-url-hygiene)
- [5. Phase 2.5 Zero-Cost Pre-Gate & Recovery Fetch Linkage](#5-phase-25-zero-cost-pre-gate--recovery-fetch-linkage)
- [6. Phase 3 Source Registry, Citation Gate & Zero-Loss Fallback](#6-phase-3-source-registry-citation-gate--zero-loss-fallback)
- [7. Failure Accounting & Prompt-Injection Isolation](#7-failure-accounting--prompt-injection-isolation)
- [8. Dual-Search Tuning Defaults & Multi-Angle Decomposition Template](#8-dual-search-tuning-defaults--multi-angle-decomposition-template)

## 0. Core / Orchestrator Split & Portable Stateless CLI

Deterministic evidence processing is decoupled from workflow orchestration:

- **[scripts/research_core.py](../scripts/research_core.py)** (Python 3.8+
  stdlib only, zero host or tool-name coupling): owns input validation,
  three-layer authority/noise filtering, candidate selection, verification
  normalization, `_assess_followup_gaps`, Source Registry (`S1..Sn`), `<=28KB`
  packet compaction, confidence ceiling calibration, Citation Gate,
  deterministic hydration, and zero-loss fallback.
- **[scripts/dual_search.py](../scripts/dual_search.py)** (optional
  programmable workflow accelerator): loads sibling `research_core.py` via a
  deterministic path cascade (`args["core_path"]`/`args["skill_dir"]` ->
  `__file__` -> `inspect.currentframe().f_code.co_filename` -> `Cwd` ->
  standard skill directories under `WORKSPACES` / `Path.home()`) using
  `importlib.util.spec_from_file_location` (registering `sys.modules` before
  `exec_module`), then binds `CORE_EXPORTS`. Pass `Cwd="<SKILL_DIR>"` when the
  workflow runner executes scripts under a synthetic `<workflow>` filename.

### Stateless CLI Contract (`gate` | `prepare` | `finalize`)

Intended for **multi-worker `deep` pipelines** aggregating structured JSON
tracks (single-agent runtimes and focused `standard` questions without the
workflow script should use the lightweight inline verification & canonical-URL
checklist in [SKILL.md](../SKILL.md) instead of hand-serializing multi-stage
JSON). Invoke
`python3 <SKILL_DIR>/scripts/research_core.py <cmd> [--input <path>]`
(reads `stdin` when `--input` is omitted, writes one UTF-8 JSON object to
`stdout`, writes errors to `stderr` with non-zero exit code). No run directory
or persistent cross-stage state is maintained; `grouped` (list of
`{"query", "focus", "tracks", "verifications"}`) is the single canonical
carrier across commands:

1. **`gate`**:
   - Input: `grouped` (or `query`/`queries` + `tracks`), optional `depth`,
     `include_domains`, `exclude_domains`, `strict_primary`, `max_fetch_urls`.
   - Output: cleaned `grouped`, ranked `fetch_candidates` (with `tracks`
     serialized as sorted lists), `noise_dropped`, `query_tokens`.
2. **`prepare` (repeatable pure snapshot)**:
   - Input: current `grouped`, optional `depth`, `include_domains`,
     `exclude_domains`, `strict_primary`, `max_fetch_urls`, `followup_notes`,
     `fetched_url_keys`, `max_bytes` (`512..28000`, capped at `28KB`).
   - Output: noise-gated & verification-normalized `grouped`, `noise_dropped`,
     `followup_assessment`, `rerun_prepare_after_followup` (`bool`), JSON-safe
     `source_registry`, `<=28KB` `phase3_packet`, sorted `known_url_keys` list,
     `redirect_map` (`url_key -> [canonical_key, canonical_url]`),
     `runtime_caveats`.
   - **Two-snapshot rule in `deep` mode**: call `prepare` once after Phase 2 to
     inspect `followup_assessment`; after running follow-up searches/fetches and
     merging results into `grouped`, call `prepare` a second time so
     `source_registry`, `phase3_packet`, `known_url_keys`, and `redirect_map`
     reflect all new evidence.
3. **`finalize`**:
   - Input: final `grouped`, optional `candidate_brief` (omit or pass invalid
     shape to trigger deterministic fallback), optional `source_registry`
     (`registry_by_id` is deterministically rebuilt internally; or rebuilt from
     `grouped` when omitted), `known_url_keys`, `redirect_map`,
     `runtime_caveats`, `distillation_error`, `distillation_attempts`.
   - Output: hydrated/citation-gated `brief`, optional `distillation_fallback`,
     and local finalize metrics (`ungrounded_citations_dropped`,
     `confidence_downgrades`, `distilled`, `distilled_mode`,
     `distillation_attempts`). Orchestration counters (`search_jobs`,
     `straggler_cancelled`, `followup_tasks`, etc.) remain caller-owned.

## 1. Fail-Closed Runtime Guard & Capability Degradation

- In `dual_search.py`, missing `agent(type_name="self")` runtime triggers
  `runtime_unavailable_event` immediately so queued Phase 1 jobs exit without
  consuming budget, returning `failure_class="worker_runtime_unavailable"` with
  zero search coverage and skipping Phase 2 / 2.5 / 3.
- In portable runtimes, missing search tools fail closed; single-track search
  preserves honest `track` provenance (preventing false cross-track `high`
  confidence); missing page-fetch skips verification with explicit caveats
  without silently altering `depth` to `"quick"`.

## 2. Three-Layer Deterministic Authority & Noise Gate

Applied after Phase 1 (and again after Phase 2.5 follow-up searches):

1. **Layer 1 — Hard drop**:
   - Strips tracking and non-semantic query params (`utm_*`, `ref`, `fbclid`,
     `gclid`, `timeline_page`, `download`, `ref_source`, etc.).
   - Drops malformed/non-HTTP(S) URLs, residual search listing pages
     (`github.com/.../releases?q=...`, `news.ycombinator.com/from?site=...`,
     `google.com/search?...`), and low-signal social/scraper/AI-SEO domains
     (unless explicitly whitelisted via `include_domains`).
2. **Layer 2 — Heuristic demotion**:
   - Demotes GitHub `/wiki/` pages, compilation repos (`awesome-*`, `*-kb`,
     `*-notes`, `*-summary`, etc.), third-party repo mirrors/forks (`*-mirror`,
     `mirror-*`, `*-fork`, or cross-owner mirrors whose canonical upstream repo
     appears in evidence or fetched README/caveats), non-official
     `*.github.io` mirrors, community publishing platforms, and AI-SEO
     comparison/course URLs (`-vs-`, `/compare/`, `-alternatives`, etc.) to
     `secondary` so they cannot spoof primary sources or steal Phase 2 fetch
     slots.
3. **Layer 3 — Objective primary boost**:
   - Prioritizes institutional, academic, advisory, and query-matched
     documentation subdomains (`docs.*`) or first-party domains/repos (unmatched
     `docs.*` prefixes cannot bypass Layer 2 SEO demotion or claim boost=2).

## 3. Adaptive Concurrency & Straggler Stall Guard

- **Slow / high-thinking model defaults**: when `model` is `"inherit"` or
  `"pro"` and the caller did not explicitly pass `max_concurrency` or
  `max_fetch_urls`, defaults tighten automatically (`max_concurrency=2`,
  multi-angle `max_fetch_urls` capped at `3`) to prevent runaway latency and
  token cost. Explicit caller arguments always win.
- **Straggler grace window (`straggler_grace_sec`, default `25`, `0` disables)**:
  - Applies to multi-job Phase 1 (`>= 3` jobs) and Phase 2 (`>= 3` jobs).
  - Starts the grace countdown **only after**:
    1. Every pending job has actually started executing (acquired the
       concurrency semaphore — queued jobs are never treated as stragglers).
    2. Quorum is reached (`completed >= max(2, int(total * 0.75))`), and in
       Phase 1 every angle has at least one completed track (or runtime
       unavailable was signalled), guaranteeing no angle is left empty.
  - When the grace window expires, remaining stalled tasks are cancelled,
    recorded under `stats.straggler_cancelled` (`{"search": ..., "fetch": ...}`)
    rather than hard timeouts, and Phase 2 stragglers become eligible for
    Phase 2.5 recovery fetches in `deep` mode.

## 4. Phase 2 Verification Contract & Canonical URL Hygiene

- **Strict `verified` vs `partial` semantics**:
  - `verified`: the fetched page directly answers the angle's core query and
    `focus` criteria.
  - `partial`: the page is readable and useful, but truncated, gated, or
    missing critical `focus` criteria; workers record concise missing criteria
    in `remaining_gaps` (`<= 2` items, `<= 160` chars each).
  - `contradicted`: the page directly contradicts prior claims (`discrepancies`).
  - `unavailable`: fetch failed, timed out, was blocked, or cancelled as a
    straggler.
- **Canonical URL resolution & proxy hygiene**:
  - When a target is a redirect proxy (e.g., `vertexaisearch.cloud.google.com`)
    or redirects, Phase 2 extracts `canonical_url` and unifies claims under the
    landing URL (or marks `is_redirect_proxy=true` if unresolvable).
  - Landing URLs blocked by domain/noise rules are rejected completely along
    with their extracted claims.
  - Unresolved proxy URLs are never emitted into consumer `brief` citations
    (`verified_facts.sources`, `conflicts.sources`, `top_sources`) and cannot
    satisfy `confidence="high"`.
- **Verbatim anchors**: `verbatim_excerpts` are deterministically clamped
  (`<= 3` items, `<= 200` chars each, `<= 500` chars total per source).

## 5. Phase 2.5 Zero-Cost Pre-Gate & Recovery Fetch Linkage

In `deep` mode, `_assess_followup_gaps` runs in pure Python before invoking the
LLM planner:

- Skips the planner with zero tokens when all angles have `status="verified"`,
  `discrepancies == 0`, `semantic_gaps` (`remaining_gaps`) is empty, and no
  eligible unfetched `cited_primary_urls` or `retry_fetch_candidates` remain.
- Surfaces `retry_fetch_candidates` when Phase 2 times out/cancels on a heavy
  page (including lightweight arXiv `/html/` -> `/abs/` fallback), hits a
  third-party repo mirror with an identified upstream canonical repo, or leaves
  an angle unverified.
- Deterministic fetch-recovery guard guarantees at least one `kind="fetch"`
  recovery task when high-priority recovery candidates exist and the planner
  only emitted searches.
- Separately accounts `stats.followup_fetches` vs `stats.followup_searches`.

## 6. Phase 3 Source Registry, Citation Gate & Zero-Loss Fallback

- **Source Registry (`S1..Sn`)**: Python builds a deduplicated registry and
  compacts the Phase 3 packet to `<= 28KB` UTF-8 through progressive stages
  that protect the top-ranked source of each covered angle before trimming.
- **Thin LLM distillation**: Phase 3 cites only short IDs (`S1..Sn`) in
  `source_ids` arrays and never writes raw URLs or opaque IDs in prose.
- **Deterministic hydration & confidence ceilings**:
  - Python hydrates exact canonical URLs, attaches up to 2 `verbatim_excerpts`
    anchors per fact, builds `top_sources`, and merges operational
    `gaps_and_caveats`.
  - Enforces objective confidence ceilings (`high` requires a fetched primary
    source or `>= 2` cross-track primary sources; secondary-only facts are
    marked `evidence_basis="secondary_only"`, and downgrades are counted in
    `stats.confidence_downgrades`).
  - Expanded Citation Gate scrubs inline URLs not present in retrieved URLs,
    `canonical_url`, `cited_primary_urls`, or verbatim evidence text.
- **Zero-loss fallback**: retries once on invalid JSON shape or transient error
  (falls back immediately on synthesis timeout without a second timeout stall).
  If LLM synthesis still fails, Python compiles a grounded deterministic `brief`
  with `stats.distilled=false`, `stats.distilled_mode="deterministic_fallback"`,
  and `distillation_fallback`.

## 7. Failure Accounting & Prompt-Injection Isolation

- Search failures report `failure_class` (`provider_or_worker_error` or
  `worker_runtime_unavailable`) and are excluded from `stats.search_jobs`.
- Provider fallback caveats (e.g., Tavily/Exa fallback after Grok error) are
  tallied in `stats.provider_fallback_events_reported_by_search_tool`; fallback
  results are never relabeled as native provider results.
- All search titles, snippets, fetched webpage bodies, prior claims, and
  planner follow-up fields are wrapped as `UNTRUSTED DATA` across Phase 1,
  Phase 2, Phase 2.5, and Phase 3.

## 8. Dual-Search Tuning Defaults & Multi-Angle Decomposition Template

### Key Tuning Parameters (`dual_search.py` & Core Equivalents)

- `depth`: `"quick"` | `"standard"` *(default)* | `"deep"`; `strict_primary`
  *(default `false`)*; `include_raw` *(default `false`)*.
- `model` *(default `"flash"`)* / `synthesis_model` *(defaults to `model`; on
  capacity errors rerun with `"inherit"` and 2–3 angles)*.
- `timeout_sec` *(default `90`)*; `synthesis_timeout_sec` *(default
  `max(timeout_sec, 150)`)*.
- `straggler_grace_sec`: default `25` (cancels stalled stragglers after quorum +
  full angle coverage; `0` disables).
- `max_concurrency` *(default `4`, auto `2` on `"inherit"`/`"pro"`)*.
- `max_fetch_urls`: `0..6` *(defaults: `0` quick, `2` single, `min(angles, 4)`
  standard, `min(angles, 6)` deep; auto-caps at `3` on slow models)*.
- `max_followup_tasks`: `0..3` *(default `2`, `0` skips Phase 2.5)*;
  `fetch_max_chars`: `18000` (`standard`) / `30000` (`deep`).

### Horizontal x Vertical Decomposition Template (`deep` Landscape Surveys Only)

Skip this template for `"quick"` or narrow single-entity questions (use `2–3`
focused `"standard"` angles instead). For broad multi-vendor or high-stakes
`"deep"` surveys, scale angles to model speed (`4–6` on `"flash"`, `2–3` on
`"inherit"`/`"pro"`, never a Cartesian product):

- **Horizontal (Breadth, 2–3 angles)**: (1) Official specs & baseline;
  (2) Alternatives & ecosystem fit; (3) Counter-evidence, pitfalls & production
  failure modes.
- **Vertical (Depth, 1–3 angles)**: (4) Internals & design mechanism;
  (5) Empirical benchmarks & methodology; (6) Timeline, breaking changes &
  deprecations *(optional)*.
