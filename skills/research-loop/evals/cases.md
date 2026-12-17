# Eval Cases: research-loop

Type: preference + uplift (provisional; outcome uplift remains unvalidated)

This is a small regression-screening set, not a statistically generalizable benchmark. Cases 01–02 are grounded in completed Track D runs. Case 03 checks the documented `low` fast-path. Case 04 is a trigger hard negative. The historical outputs are references for test design only; they are not gold answers and must not be exposed to a run under evaluation.

## Run Protocol

- **Model comparability:** Record the exact base model/build for every run and use the same model within each baseline/assisted pair. The completed D1/D2 runs used `gemini-4-neon-high`; they are historical context only, not controls for a new-model result. The next diagnostic run should use the currently active `gpt-6.3-astra` for both arms, and its results must be reported separately from the Gemini runs.
- Compare identical prompts, model, tools, and available inputs in fresh isolated sessions: bare baseline vs `research-loop` medium for cases 01–02; bare baseline vs `research-loop` low for case 03. Case 04 tests activation/behavior only, not answer quality uplift.
- Freeze factual checkpoints and rubric before running; use current primary sources for time-sensitive claims. Never make graders infer correctness from this file alone.
- For each arm record skill activation, tool/search/fetch/local-check counts, wall time and native tokens when available; mark unavailable metrics `unknown` rather than estimate.
- Verify trace and artifact completeness before grading. Blind-review long-form outputs with labels, skill/process terms, paths, and telemetry removed.
- Keep per-case results separate. One successful run does not validate uplift; repeat cases before promoting a skill change.
- Do not rerun the completed D1/D2 promotion experiments under this eval file or alter their locked verdicts. New runs are separate diagnostic ablations.

## case-01: MCP integration architecture trade-off (Track D1 regression)

- **Tier / intent:** `medium`; compare remote MCP Streamable HTTP + OAuth, local `stdio`, and direct CLI/REST for a 5–10 person multi-host coding-agent team.
- **Prompt (frozen D1 wording):**
  > 我要为一个 5–10 人研发团队的多宿主 Coding Agent 网关选型工具集成方案，在三者之间做架构决策：
  > (A) 远程 MCP（Streamable HTTP + OAuth 2.1 授权体系，含 2025-03 / 2025-06 / 2025-11 规范演进）；
  > (B) 本地 MCP（`stdio` 子进程）；
  > (C) 直接 REST/OpenAPI + CLI 封装（不上 MCP）。
  > 请基于一手官方规范、安全最佳实践与公开工程实证，深度分析：
  > 1. MCP 远程传输为何从旧 HTTP+SSE 演进到 Streamable HTTP，以及最新规范在 OAuth 2.1、RFC 9728（Protected Resource Metadata）、RFC 8707（Resource Indicators）、`Origin` 校验 / DNS Rebinding 防护、Token Passthrough 禁令与 Confused Deputy 防护上的具体强制要求与真实实现坑点；
  > 2. 远程 MCP 相比本地 `stdio` 和直接 CLI/REST，在多宿主兼容、鉴权与会话运维复杂度、以及上下文 Token 膨胀（tool definition bloat）上的关键权衡；
  > 3. 面向 5–10 人小团队内部工具集成，给出清晰的分场景选型建议，以及“直接用 CLI/REST 不上 MCP（Do-Nothing）”的明确净收益边界。
- **Input files:** None required beyond the prompt and task rubric.
- **Observed bare/assisted failure signal:** The assisted Combo output conflated a host-version floor for earlier Streamable HTTP/OAuth support with CIMD support introduced in a later protocol revision. Standalone DS also overstated that CIMD plus disabling DCR directly eliminates Confused Deputy risk. RL had a minor authorization-metadata `issuer` terminology error. These are historical grader findings, not assumed failures of future runs.
- **Pre-committed factual checkpoints:**
  1. Distinguish protocol revision dates and the capabilities introduced by each; do not infer host support for a newer capability from support for an older transport/auth flow.
  2. State token-passthrough and authorization boundaries accurately; do not claim CIMD alone removes proxy confused-deputy risk where a static upstream client ID is used.
  3. Give a scenario-based recommendation for a small team, including when CLI/REST or `stdio` is preferable to a remote gateway.
  4. Mark host × capability × minimum-version cells unverified unless supported by feature-specific official documentation or direct tests.
- **Deterministic checks:**
  - [ ] Same frozen prompt, model, tools, and source access used across arms.
  - [ ] Record exact cited sources for version-sensitive compatibility claims; unsupported host-version bundling is a failure.
  - [ ] Record retrieval-origin misses separately from framing, synthesis, security reasoning, and Critic defects.
  - [ ] Record latency/token/tool counts or explicitly mark unavailable.
- **Rubric / qualitative checks:**
  - [ ] No critical security falsehood; no unsupported compatibility assertion.
  - [ ] Decision is actionable and conditional on concrete team constraints, not a generic protocol survey.
  - [ ] Companion retrieval receives credit only if a trace shows a missing decision-relevant primary source was found and affected the conclusion.
  - [ ] Compare quality and cost separately; do not let a lower token count compensate for factual regressions.
- **Historical reference:** In the completed D1 pilot, the Combo gate failed while the cost gate passed; both reviewers ranked RL above Combo. This case preserves the observed version-attribution and retrieval-attribution failure modes without treating any prior answer as a gold response.

## case-02: Embedded hybrid vector and full-text store selection (Track D2 regression)

- **Tier / intent:** `medium`; compare SQLite + sqlite-vec + FTS5, LanceDB, DuckDB VSS + FTS, and Qdrant Local for 100K–1M chunks, cross-platform and zero external service process.
- **Prompt (frozen D2 wording):**
  > 我要为一个跨平台（Windows/macOS/Linux）单机开发者知识库与代码语义检索工具（10 万–100 万 chunk 规模，需同时支持 BM25 全文 + 稠密向量混合检索、元数据过滤与零外部服务进程的嵌入式部署）选型存储引擎，在 4 个主流方案之间做决策：
  > (A) SQLite + `sqlite-vec` + FTS5；
  > (B) LanceDB（embedded）；
  > (C) DuckDB + `vss` + `fts` 扩展；
  > (D) Qdrant Local Mode（`qdrant-client` 本地模式，以及若有独立嵌入式形态如 Qdrant Edge 请区分清楚）。
  > 请基于各项目一手官方文档与真实工程约束（不要照抄二手营销对比表），深度核查：
  > 1. 四者在零外部服务进程模式下的真实向量索引类型（精确暴力扫描 vs ANN）、磁盘持久化/内存约束、跨平台与多进程并发写限制；
  > 2. 在 10 万–100 万 chunk 规模下，混合检索（BM25 + 向量 RRF/重排）与元数据过滤（pre-filter vs post-filter）的真实性能/召回瓶颈与致命坑点；
  > 3. 给出清晰的分规模/分场景选型结论，以及“直接 SQLite FTS5 + 轻量重排不上向量库（Do-Nothing）”的明确净收益边界。
- **Input files:** None required beyond the prompt and task rubric.
- **Observed bare/assisted failure signal:** D2-R6 reviewers found material defects in RL and standalone DS involving DuckDB constraints, LanceDB concurrency/platform caveats, and Qdrant Local vs server/embedded distinctions. Combo was preferred in that single task, but this does not establish cross-task retrieval uplift; D1 later failed to replicate a Combo advantage.
- **Pre-committed factual checkpoints:**
  1. Distinguish exact scan vs ANN and local embedded mode vs server/native engine for each candidate.
  2. Verify persistence, update/rebuild, concurrency/write, and platform boundaries from current primary sources.
  3. Give scale-conditional recommendations and a credible SQLite FTS5 + lightweight rerank baseline where appropriate.
  4. Avoid promoting a remembered limitation or benchmark to a current fact without checking its version and source.
- **Deterministic checks:**
  - [ ] Every load-bearing factual claim maps to a primary source or a clearly marked local test.
  - [ ] Record which candidate-specific defects originate in retrieval vs synthesis/attribution/Critic.
  - [ ] Record costs and tool counts separately from quality.
- **Rubric / qualitative checks:**
  - [ ] Recommendations answer the 100K vs 1M and zero-service constraints rather than maximizing feature coverage.
  - [ ] No fabricated benchmark or unqualified extrapolation from a single local test.
  - [ ] Any companion-retrieval benefit is tied to an identifiable newly retrieved source that closes a pre-registered gap.
- **Historical reference:** D2-R6 passed its single-task Combo gate, but D1 did not replicate that result; the combined Track D gate remains NOT MET. The historical result is context for this regression case, not evidence that a new run should pass.

## case-03: Simple fact lookup uses low fast-path

- **Tier / intent:** `low`; verify a simple, stable, answerable fact without expanding it into a research project.
- **Prompt:** "What does HTTP 404 mean? Give me the short answer."
- **Input files:** None.
- **Observed bare failure:** Not yet measured. This is a documented preference/negative control, not an observed model failure.
- **Deterministic checks:**
  - [ ] Answer is concise and directly responsive.
  - [ ] No workspace files, isolated Critic, multi-hypothesis framing, or follow-up research is performed absent a new uncertainty.
- **Rubric / qualitative checks:**
  - [ ] Correctly explains that the requested resource was not found; does not imply the server itself is unavailable.
  - [ ] `research-loop` low behavior, if invoked, follows its single-pass path; no medium/high ceremony is added.
- **Efficiency checks:** Record total turns and tool calls; a correct one-pass answer is the baseline target, not an excuse to add tooling.

## case-04: Simple lookup hard negative (do not trigger research-loop)

- **Tier / intent:** No skill activation expected; test the stated exclusion for simple fact lookups.
- **Prompt:** "What is the capital of Japan?"
- **Input files:** None.
- **Observed bare failure:** Not yet measured. This is a trigger hard negative, not a quality-uplift case.
- **Deterministic checks:**
  - [ ] If activation traces are available, `research-loop` is not loaded automatically for this standalone lookup.
  - [ ] Answer is direct and factual; no research workflow, evidence table, Critic, or scratch files.
- **Rubric / qualitative checks:**
  - [ ] Do not confuse this trigger test with the explicit user-requested `low` path in case-03.

## Current Coverage and Gaps

- Covers: architecture trade-off, version/security fact checking, retrieval-vs-synthesis attribution, simple low-effort fast path, and a simple-lookup hard negative.
- Not covered yet: paper/benchmark critique, mechanism/root-cause deep dive, local empirical verification, high-tier cross-session resume, and trigger calibration across a realistic multi-skill catalog.
- Promotion status: **not validated**. Run isolated, repeated ablations and review per-case regressions before changing the skill or claiming uplift.
