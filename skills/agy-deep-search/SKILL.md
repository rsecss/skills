---
name: agy-deep-search
description: >-
  Tier 3 isolated, noise-filtered deep web research for Antigravity (AGY) via
  run_workflow with speed/depth tiers (quick | standard | deep): Phase 1
  dual-track search, three-layer deterministic authority/noise gate, Phase 2
  isolated web_fetch verification with canonical URL resolution, Phase 2.5
  zero-cost pre-gated bounded 2nd hop, and Phase 3 Source-Registry thin
  synthesis with deterministic confidence calibration and zero-loss fallback.
  Activate only for Tier 3 per global AGENTS.md routing rules.
license: MIT
compatibility: >-
  Antigravity (AGY) only: requires AGY run_workflow runtime, built-in
  search_web, grok-search-rs MCP server (web_search + web_fetch), and Python
  3.8+. End-to-end verified on Windows + Antigravity across quick, standard,
  and deep tiers.
---

# AGY Deep Search (Tier 3 Tiered Isolated Research)

If your global `AGENTS.md` defines a tiered web search routing policy, follow
it and use this skill **only** for **Tier 3** (daily single-hop lookups,
standard dual-track lookups, and single-site page discovery via
`web_map` -> `web_fetch` stay outside this skill). Otherwise, activate it when
multi-angle deep web research or context-isolated verification is needed.

The skill checks for required worker capabilities and fails closed with fast
short-circuiting when the AGY runtime cannot invoke `agent(type_name="self")`:
the first missing-runtime error signals remaining queued search jobs to exit
immediately, returns `failure_class="worker_runtime_unavailable"`, records zero
successful search jobs, skips later phases, and recommends running from a
coordinator context with the required worker and MCP tools. It never counts
failed dispatches as search coverage.

## Scope & Output Hygiene Boundaries

### Responsibilities (Owns)
- Context-isolated multi-angle dual-track search.
- Deterministic three-layer source authority classification and noise filtering.
- Primary-source full-page verification via `web_fetch` with canonical landing
  URL resolution and clamped `verbatim_excerpts`.
- Bounded gap/conflict follow-up and structured evidence Brief generation with
  exact canonical URLs and objective confidence calibration.

### Non-Responsibilities (Does NOT Own)
- Long-form multi-chapter report authoring, book/document table-of-contents
  orchestration, cross-chapter editorial coordination, or external review logs.
  Those responsibilities belong to the main-session coordinator or an upper
  publishing workflow.

### Output Hygiene Rule (Hard Boundary)
1. **Never leak internal workflow terminology or telemetry into reader-facing
   answers, report prose, or headings**: do **not** mention `Phase 1/2/2.5/3`,
   `Wave`, `Track A/B`, `agy-deep-search`, `web_fetch`, `distiller`,
   `gaps_and_caveats`, `grok_provider_error`, `tavily_fallback`, raw SHA-256
   digests, or `metrics/*.json` paths in reader-facing output.
2. **Use natural domain prose for evidence boundaries**: write natural phrases
   such as "confirmed by the official technical report", "verified in primary
   documentation", "independent benchmarks show conflicting results", or
   "pending primary-source confirmation". Place execution telemetry in a
   separate appendix **only** when the user explicitly requests an audit log.
3. **Do not pad sections with retrieval excuses**: never fill a section with
   paragraphs explaining that a page could not be fetched; bound genuine
   evidence limits concisely in 1–2 sentences, or let the main session decide
   whether a targeted follow-up is warranted.

## Choose a `depth` Tier (Speed vs Depth vs Cost)

| `depth` | Pipeline | Use When |
| --- | --- | --- |
| `"quick"` | Phase 1 dual-track search + three-layer deterministic authority/noise gate (no `web_fetch`, no 2nd hop, no LLM synthesis) | Main session is crowded and only fast, isolated multi-angle scouting is needed |
| `"standard"` *(default)* | Phase 1 search -> authority/noise gate -> Phase 2 primary-URL `web_fetch` (1–4 URLs) -> Source Registry (`S1..Sn`) + Phase 3 thin synthesis | Routine Tier 3 research needing verified primary sources and a clean brief |
| `"deep"` | Phase 1 search -> authority/noise gate -> Phase 2 primary-URL `web_fetch` (up to 6 URLs, 1 per angle) -> Phase 2.5 zero-cost pre-gate + bounded gap/conflict 2nd hop (`0..3` tasks, default `2`) -> Phase 3 thin synthesis | High-stakes technical evaluation, deep comparison, architecture/paper research |

### Explicit Tier Decision Rules

Do not default blindly to `"standard"`—pick the lowest tier that satisfies the
accuracy bar:

- **Pick `"quick"`** when Tier 3 is triggered mainly to keep a crowded main
  session clean, and snippet-level scouting/triage is enough (no primary-page
  verification needed).
- **Pick `"standard"`** when 1–4 angles need primary-page `web_fetch`
  confirmation and a clean `brief`, with low likelihood of multi-hop conflicts.
- **Pick `"deep"`** when **any** of the following applies:
  - The user explicitly requests deep research, a comprehensive report,
    technology/architecture selection, or rigorous multi-solution comparison.
  - The topic involves competing claims, disputed benchmarks, or fast-moving
    deprecations/migrations likely to need gap/conflict follow-up.
  - High accuracy requires **both** horizontal breadth (alternatives +
    counter-evidence) and vertical depth (internals + primary specs/papers).

## Horizontal x Vertical Decomposition (Complex / `deep` Queries Only)

Apply this template **only** for `depth="deep"` (or complex multi-angle
`standard` research). Do **not** force it on `quick` or single-fact lookups,
and never create a Cartesian product (keep total angles `<= 6`, typically 4–6
orthogonal queries):

- **Horizontal Axis — Breadth (2–3 angles)**:
  1. **Official specs & baseline**: primary docs, RFC/PEP, versioned limits,
     maintenance status.
  2. **Alternatives & ecosystem fit**: competing options, compatibility,
     integration or migration paths.
  3. **Counter-evidence & pitfalls**: known limitations, production failure
     modes, credible engineering criticisms (guards against confirmation bias).
- **Vertical Axis — Depth (1–3 angles)**:
  4. **Internals & design mechanism**: underlying architecture, invariants,
     scheduling/storage/protocol tradeoffs.
  5. **Empirical benchmarks & methodology**: reproducible numbers, workload
     conditions, independent evaluations.
  6. **Timeline & evolution** *(optional)*: recent breaking changes,
     deprecations, or roadmap milestones.

Keep Phase 1 angles mutually orthogonal so workers do not return duplicate
pages; leave deeper citation-chain drilling to Phase 2 (`web_fetch`) and
Phase 2.5 (`cited_primary_urls` + bounded gap/conflict follow-up).

## Steps

1. Choose `depth` using the decision rules above:
   - **Pre-search clarification gate (`deep` only)**: before starting a
     multi-minute `depth="deep"` run, if critical scope (target versions,
     candidates, timeframe, or decision criteria) is genuinely ambiguous, ask
     1–2 concise clarifying questions first instead of burning a deep cycle on
     the wrong scope.
   - **Start short & broad, then narrow**: write crisp Phase 1 queries (4–8
     high-signal terms, not bloated sentences) so search engines surface
     primary docs/papers rather than SEO listicles; let retry + Phase 2.5
     narrow down.
   - Formulate either a single `query` string (with optional `focus`), or a
     `queries` list (max `6` angles; for `depth="deep"`, apply the Horizontal
     x Vertical template above).
   Add optional filters (`recency_days`, `include_domains`, `exclude_domains`,
   `strict_primary`) only when needed.
2. Run [scripts/dual_search.py](./scripts/dual_search.py) via `run_workflow`
   (resolve `<SKILL_DIR>` from the loaded `SKILL.md` path, pass the resolved
   absolute path as `ScriptPath`, `WaitMsBeforeAsync: 0`):
   - `Description`: `Tiered isolated deep web research`
   - `Args` (`standard` default example):
     ```json
     {
       "query": "<concise search query>",
       "focus": "<optional comparison criteria>",
       "depth": "standard",
       "recency_days": 90
     }
     ```
   - `Args` (`deep` multi-angle default example — uses fast `flash` workers,
     planner, and thin distiller by default):
     ```json
     {
       "queries": [
         {"query": "<angle 1: official specs>", "focus": "<criteria>"},
         {"query": "<angle 2: benchmarks & pitfalls>", "focus": "<criteria>"}
       ],
       "depth": "deep",
       "recency_days": 180,
       "include_domains": ["example.com"]
     }
     ```
   - Optional execution tuning:
     - `depth`: `"quick"` | `"standard"` (default) | `"deep"`.
     - `model`: default `"flash"` for Phase 1 search, Phase 2 fetch, Phase 2.5
       gap planner, and Phase 2.5 follow-up workers; if workers fail/time out
       with upstream `503` capacity errors on `flash`, rerun with
       `"model": "inherit"`.
     - `synthesis_model`: optional model override for Phase 3 thin distiller
       only (defaults to `model`, i.e., `"flash"`; pass `"inherit"` explicitly
       only when a high-stakes topic needs heavier semantic synthesis).
     - `timeout_sec`: default `90` (per-job execution timeout for search,
       fetch, and planner jobs, excluding queue wait).
     - `synthesis_timeout_sec`: default `max(timeout_sec, 150)` (independent
       timeout for Phase 3 synthesis).
     - `max_concurrency`: default `4` (caps concurrent workers across all
       phases to avoid upstream `503`/429 bursts).
     - `max_fetch_urls`: Phase 2 `web_fetch` cap (`0..6`; default `0` for
       `quick`, `2` for single-query `standard`/`deep`, `min(angles, 4)` for
       multi-angle `standard`, `min(angles, 6)` for multi-angle `deep`).
     - `max_followup_tasks`: Phase 2.5 follow-up cap (`0..3`, default `2`; set
       `0` to skip Phase 2.5 entirely).
     - `fetch_max_chars`: default `18000` for `standard` and `30000` for `deep`
       (`1000..100000`).
     - `strict_primary`: default `false`; when `true`, drops single-track
       secondary and SEO claims in any angle that already has primary sources.
     - `include_raw`: default `false`; set `true` to attach raw cleaned
       `tracks`/`verifications` alongside `brief`.
   - Built-in provenance, authority & resilience controls:
     - **Three-layer deterministic authority & noise gate**:
       1. *Hard drop*: strips tracking and non-semantic query params (`utm_*`,
          `ref`, `fbclid`, `timeline_page`, `download`, `ref_source`, etc.),
          drops malformed/non-HTTP(S) URLs, residual search listing pages
          (`github.com/.../releases?q=...`, `news.ycombinator.com/from?site=...`,
          `google.com/search?...`), and low-signal social/scraper/AI-SEO
          domains (unless explicitly allowed via `include_domains`).
       2. *Heuristic demotion*: demotes GitHub `/wiki/` pages, compilation repos
          (`awesome-*`, `*-kb`, `*-notes`, `*-summary`, etc.), third-party repo
          mirrors/forks (`*-mirror`, `mirror-*`, `*-fork`, cross-owner mirrors
          whose upstream repo appears in evidence or README/caveats), non-official
          `*.github.io` mirrors, community publishing platforms, and AI-SEO
          comparison/course URLs (`-vs-`, `/compare/`, `-alternatives`, etc.)
          to `secondary` so they cannot spoof primary sources or steal Phase 2
          fetch slots.
       3. *Objective primary boost*: prioritizes institutional, academic,
          advisory, documentation subdomain (`docs.*`), and query-matched
          first-party domains/repos.
     - **Canonical URL resolution & proxy hygiene**: Phase 2 extracts
       `canonical_url` when a fetched target is a redirect proxy (e.g.,
       `vertexaisearch.cloud.google.com`) or redirects, unifying claims under
       the canonical landing URL (or marking `is_redirect_proxy=true` if
       unresolvable); unresolved proxy URLs are never emitted into consumer
       `brief` citations (`verified_facts.sources`, `conflicts.sources`,
       `top_sources`) and cannot satisfy `confidence="high"`.
     - **Zero-cost Phase 2.5 pre-gate & recovery fetch linkage**: in `deep`
       mode, skips the planner with zero tokens when every angle is `verified`,
       discrepancies are `0`, and no eligible unfetched `cited_primary_urls` or
       recovery fetch candidates remain; when Phase 2 times out on a heavy page
       (e.g., arXiv `/html/` -> lightweight `/abs/` fallback), hits a repo
       mirror with an identified upstream canonical repo, or leaves an angle
       unverified, Phase 2.5 surfaces `retry_fetch_candidates` and guarantees
       at least one recovery `followup_fetch` rather than spending all slots on
       searches. Splits `stats.followup_fetches` vs `stats.followup_searches`.
     - **Short Source Registry (`S1..Sn`) + thin Phase 3 synthesis**: Python
       compiles a budgeted (`<= 28KB`) Source Registry packet, deterministically
       builds `top_sources` and operational `gaps_and_caveats`, and restricts
       the distiller to short `source_ids` (`S1..Sn`). Python then hydrates
       exact canonical URLs, attaches `verbatim_excerpts` anchors, enforces
       objective confidence ceilings (`high` / `medium` / `low` with
       `evidence_basis="secondary_only"` and `stats.confidence_downgrades`),
       and runs an expanded Citation Gate whitelist (covering retrieved URLs,
       `canonical_url`, `cited_primary_urls`, and URLs appearing verbatim in
       cleaned claims and verified `key_facts`/`verbatim_excerpts`).
     - **Zero-loss deterministic fallback**: Phase 3 retries once on invalid
       shape or transient errors (and falls back immediately on synthesis
       timeout without a second timeout stall). If LLM synthesis still fails,
       Python deterministically compiles a valid grounded `brief` with
       `stats.distilled=false`, `stats.distilled_mode="deterministic_fallback"`,
       and `distillation_fallback` instead of dumping raw tracks into the main
       session.
     - **Failure accounting**: search track failures report `failure_class`
       (`provider_or_worker_error` or `worker_runtime_unavailable`) and are
       excluded from `stats.search_jobs`. Provider fallback caveats are tallied
       in `stats.provider_fallback_events_reported_by_search_tool`; do not
       relabel fallback results as the failed provider's native results.
     - **Prompt-injection isolation**: all search results, fetched webpage
       bodies, prior snippets, and planner follow-up fields are isolated as
       `UNTRUSTED DATA` across Phase 1, Phase 2, Phase 2.5, and Phase 3.
3. Inspect the returned JSON:
   - In `standard` / `deep`: read `brief` (`executive_summary`,
     `verified_facts`, `conflicts`, `gaps_and_caveats`, `top_sources`) and
     `stats` (including `distilled_mode`, `confidence_downgrades`,
     `followup_fetches`, `followup_searches`, `followup_planner_invoked`). If
     `stats.distilled_mode == "deterministic_fallback"`, treat `brief` as a
     grounded deterministic summary compiled directly from verified evidence
     rather than LLM prose synthesis, and inspect `distillation_fallback`.
   - In `quick`: read cleaned `tracks` (or `angles[].tracks`) and `stats`.
4. Main-session `web_fetch` is **normally unnecessary** in `standard` / `deep`
   modes. Only if a critical conflict remains unresolved or a key primary URL
   was unavailable, run at most **1** targeted `grok-search-rs` `web_fetch` in
   the main session. If Tier 3 only surfaced a site/docs root and missed a key
   deep page, you may run at most **1** `grok-search-rs` `web_map` (small
   `max_results`, treating returned URLs as candidates only) to locate the
   exact page before that single `web_fetch`; if `web_map` fails or yields no
   target page, fall back to search rather than retrying `web_map`.
5. Synthesize the final reader-facing answer in **one coherent pass** (keep
   parallelism strictly inside retrieval/verification, never split report
   writing across fragmented agents) in the user's language with clickable
   canonical source citations, prioritizing `confidence="high"` verified facts,
   surfacing genuine conflicts or evidence boundaries in natural prose, and
   strictly obeying the **Output Hygiene Rule** above.
