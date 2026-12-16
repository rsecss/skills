# Agent Skills

**Portable skills and research protocols for daily coding-agent work.**

[![Agent Skills](https://img.shields.io/badge/Spec-Agent%20Skills-0a0a0a?style=flat-square)](https://agentskills.io/specification)
[![License: MIT](https://img.shields.io/github/license/rsecss/skills?style=flat-square)](./LICENSE)

No prompt bloat, no machine-specific paths, no lingering background processes. Just portable [Agent Skills](https://agentskills.io/specification) — from script-backed tools with offline tests to host-agnostic protocols — built for **Antigravity**, **Claude Code**, **Cursor**, **Codex**, **OpenCode**, and **Pi**.

## Install

### Ask Your Agent

Paste into your coding agent:

```text
Install the agent skills from https://github.com/rsecss/skills into my current agent and verify them.
```

Single skill only: `Install the codex-bridge skill from https://github.com/rsecss/skills into my current agent and verify it.`

### CLI

Using the open [Skills CLI](https://github.com/vercel-labs/skills) (Node.js 22.20+):

```bash
npx skills add rsecss/skills        # current project
npx skills add rsecss/skills -g     # global
```

<details>
<summary>Manual install &amp; host directories</summary>

Copy or symlink `skills/<skill-name>` into your host's skills directory:

| Host | Global | Project | Notes |
| :--- | :--- | :--- | :--- |
| **Antigravity** | `~/.gemini/config/skills/<name>` | `.agents/skills/<name>` | Verified end-to-end on Windows. |
| **Claude Code** | `~/.claude/skills/<name>` | `.claude/skills/<name>` | Native `.claude/skills/` paths. |
| **Cursor** | `~/.cursor/skills/<name>` | `.cursor/skills/<name>` | Also supports `.agents/skills/`; local skills don't auto-sync to Cloud Agents. |
| **Codex / Pi / Cline / Zed** | `~/.agents/skills/<name>` | `.agents/skills/<name>` | Pi also supports `.pi/skills/`. |
| **OpenCode** | `~/.config/opencode/skills/<name>` | `.agents/skills/<name>` | Adapted to spec. |

```powershell
# Windows (PowerShell Junction, no admin required)
New-Item -ItemType Junction -Path "<HOST_SKILLS_DIR>\<skill-name>" -Target "<REPO_DIR>\skills\<skill-name>"
```

```sh
# macOS / Linux
ln -s "<REPO_DIR>/skills/<skill-name>" "<HOST_SKILLS_DIR>/<skill-name>"
```

</details>

## Skills

| Skill | Description | Requires | Status |
| :--- | :--- | :--- | :--- |
| [**codex-bridge**](./skills/codex-bridge/SKILL.md) | On-demand bidirectional multi-turn bridge to local Codex CLI (`exec` / `resume` + lock-safe `queue`, zero idle daemons, `review` / `edit` presets, 26 offline tests) | Python 3.9+, `codex` CLI | **Verified:** Windows + Antigravity<br>**Spec-adapted (unverified):** macOS/Linux, Claude Code, Cursor, Pi ([adapters](./skills/codex-bridge/references/hosts.md)) |
| [**deep-search**](./skills/deep-search/SKILL.md) | Host-agnostic, capability-degrading Tier 3 deep web research (`quick` \| `standard` *(default)* \| `deep`): three-layer deterministic noise/authority gate, primary-source verification + `verbatim_excerpts`, zero-cost pre-gated 2nd hop, Source-Registry thin synthesis + Citation Gate (optional `scripts/dual_search.py` workflow accelerator; `scripts/research_core.py` for multi-worker pipelines; inline verification checklist for single-agent runtimes) | Python 3.8+ stdlib (optional; single-agent runtimes use inline checklist); optional async workflow runtime | **Verified (regression tests + 3-task cross-host ablation):** Windows + Antigravity & Codex CLI<br>**Host-agnostic:** capability-degrading across runtimes |
| [**research-loop**](./skills/research-loop/SKILL.md) | Host-agnostic bounded research state machine (`low` \| `medium` *(default)* \| `high`): competing hypotheses, 6 steering moves, on-demand retrieval/critic/local-verification channels with degradation, in-session compact `source_ref` state by default (optional 3-file workspace & isolated Fresh Critic on `high` / resume), and auditable Ratchet promotion gate | None (adapts to available host tools) | **Verified (3-task blind A/B + cross-host ablation):** Windows + Antigravity & Codex CLI ([evaluation](./skills/research-loop/references/evaluation.md)) |
| [**skill-assay**](./skills/skill-assay/SKILL.md) | Risk-tiered (`L0` \| `L1` \| `L2`) meta-skill to author, lint, ablate, calibrate, and prune Agent Skills: scope gating, security & complexity/fallback contracts, evidence-audited isolated ablations, 4-bucket & sibling-hijacking trigger calibration, plus zero-dependency static linter (`scripts/lint_skill.py`, 12 offline tests) | Python 3.8+ stdlib (optional for `lint_skill.py`) | **Verified (12 tests + 4-case blind A/B):** Windows + Antigravity<br>**Host-agnostic protocol:** scoped to the 6 repo hosts ([portability](./skills/skill-assay/references/host-portability.md)) |

## Contributing

See [AGENTS.md](./AGENTS.md) for layout, portability rules (zero hardcoded paths), POSIX executable bits, and testing standards.

## License

[MIT](./LICENSE)
