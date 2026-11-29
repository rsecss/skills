---
name: agy-deep-search
description: >-
  Tier 3 isolated, noise-filtered deep web research for Antigravity (AGY) via
  run_workflow with speed/depth tiers (quick | standard | deep): Phase 1
  dual-track search, deterministic noise gate, Phase 2 isolated web_fetch
  verification, optional Phase 2.5 bounded gap/conflict 2nd hop, and Phase 3
  clean distillation into verified_facts/conflicts/gaps_and_caveats. Activate
  only for Tier 3 per global AGENTS.md routing rules.
license: MIT
compatibility: >-
  Antigravity (AGY) only: requires AGY run_workflow runtime, built-in
  search_web, grok-search-rs MCP server (web_search + web_fetch), and Python
  3.8+. End-to-end verified on Windows + Antigravity across quick, standard,
  and deep tiers.
---

# AGY Deep Search (Tier 3 Tiered Isolated Research)

If your global `AGENTS.md` defines a tiered web search routing policy, follow
it and use this skill **only** for **Tier 3** (daily single-hop and standard
dual-track lookups stay on Tier 1 / Tier 2 outside this skill). Otherwise,
activate it when multi-angle deep web research or context-isolated verification
is needed.

All raw search snippets and full fetched web pages stay inside isolated
workflow workers; `standard` and `deep` modes normally return a clean,
deduplicated `brief`, while `quick` mode and Phase 3 distillation fallback
return cleaned `tracks`/`verifications`.

## Choose a `depth` Tier (Speed vs Depth vs Cost)

| `depth` | Pipeline | Use When |
| --- | --- | --- |
| `"quick"` | Phase 1 dual-track search + deterministic noise gate (no `web_fetch`, no 2nd hop, no LLM distillation) | Main session is crowded and only fast, isolated multi-angle scouting is needed |
| `"standard"` *(default)* | Phase 1 search -> noise gate -> Phase 2 primary-URL `web_fetch` (1–4 URLs) -> Phase 3 clean distillation | Routine Tier 3 research needing verified primary sources and a noise-free brief |
| `"deep"` | `standard` + Phase 2.5 bounded gap/conflict 2nd hop (at most 2 targeted search/fetch tasks; auto-skipped if no gaps remain) -> Phase 3 distillation | High-stakes technical evaluation, deep comparison, architecture/paper research |

### Explicit Tier Decision Rules

Do not default blindly to `"standard"`—pick the lowest tier that satisfies the
accuracy bar:

- **Pick `"quick"`** when Tier 3 is triggered mainly to keep a crowded main
  session clean, and snippet-level scouting/triage is enough (no primary-page
  verification needed).
- **Pick `"standard"`** when 1–3 angles need primary-page `web_fetch`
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
   Add optional filters (`recency_days`, `include_domains`, `exclude_domains`)
   only when needed.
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
   - `Args` (`deep` multi-angle + heterogeneous model example):
     ```json
     {
       "queries": [
         {"query": "<angle 1: official specs>", "focus": "<criteria>"},
         {"query": "<angle 2: benchmarks & pitfalls>", "focus": "<criteria>"}
       ],
       "depth": "deep",
       "synthesis_model": "inherit",
       "recency_days": 180,
       "include_domains": ["example.com"]
     }
     ```
   - Optional execution tuning:
     - `depth`: `"quick"` | `"standard"` (default) | `"deep"`.
     - `model`: default `"flash"` for high-fan-out Phase 1/2/2.5 retrieval and
       fetch workers; if workers fail/time out with upstream `503` capacity
       errors on `flash`, rerun with `"model": "inherit"`.
     - `synthesis_model`: optional heterogeneous model override for Phase 2.5
       Planner and Phase 3 Distiller (defaults to `model`; set `"inherit"` on
       high-stakes `deep` research to minimize orchestrator citation errors
       while keeping retrieval workers cheap).
     - `timeout_sec`: default `90` (per-job execution timeout, excluding queue
       wait).
     - `max_concurrency`: default `4` (caps concurrent workers across all phases
       to avoid upstream `503`/429 bursts).
     - `max_fetch_urls`: Phase 2 `web_fetch` cap (`0..4`; default `0` for
       `quick`, `2` for single-query `standard`/`deep`, `min(angles, 4)` for
       multi-angle `standard`/`deep`).
     - `fetch_max_chars`: default `18000` for `standard` and `30000` for `deep`
       (`1000..100000`).
     - `include_raw`: default `false`; set `true` to attach raw cleaned
       `tracks`/`verifications` alongside `brief`.
   - Built-in noise, grounding & safety controls:
     - Deterministic noise gate strips tracking query params (`utm_*`, `ref`,
       `fbclid`, etc.), drops malformed/non-HTTP(S) URLs and low-signal
       aggregators (unless explicitly included), strictly enforces
       `include_domains`/`exclude_domains`, prioritizes direct canonical URLs
       over `vertexaisearch.cloud.google.com` redirect proxies, deduplicates
       claims, and gates single-track `secondary` blogs out of Phase 2 when
       primary sources exist.
     - Anti-drift & citation gate: Phase 2 extracts `verbatim_excerpts` clamped
       deterministically (`<= 3` items, `<= 200` chars each, `<= 500` chars
       total per source) to prevent multi-hop paraphrasing drift; Phase 3 runs
       a deterministic URL whitelist check that strips unseen URLs and uncited
       entries from `verified_facts`/`top_sources` and scrubs unseen inline
       URLs across `executive_summary`, `conflicts`, `gaps_and_caveats`, and
       `top_sources[].note` (`stats.ungrounded_citations_dropped`).
     - All search results, fetched webpage bodies, prior snippets, and planner
       follow-up fields are isolated as `UNTRUSTED DATA` across Phase 1,
       Phase 2, Phase 2.5, and Phase 3.
3. Inspect the returned JSON:
   - In `standard` / `deep`: read `brief` (`executive_summary`,
     `verified_facts`, `conflicts`, `gaps_and_caveats`, `top_sources`) and
     `stats`. (If Phase 3 distillation ever fails or returns an invalid shape,
     the script falls back automatically to cleaned `tracks`/`verifications`
     with `distillation_fallback`.)
   - In `quick`: read cleaned `tracks` (or `angles[].tracks`) and `stats`.
4. Main-session `web_fetch` is **normally unnecessary** in `standard` / `deep`
   modes. Only if a critical conflict remains unresolved or a key primary URL
   was unavailable, run at most **1** targeted `grok-search-rs` `web_fetch` in
   the main session.
5. Synthesize the final answer in **one coherent pass** (keep parallelism
   strictly inside retrieval/verification, never split report writing across
   fragmented agents) in the user's language with clickable source citations,
   prioritizing `confidence="high"` verified facts and explicitly surfacing any
   `conflicts` or `gaps_and_caveats`.
