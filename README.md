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
| [**codex-bridge**](./skills/codex-bridge/SKILL.md) | On-demand bidirectional multi-turn bridge to local Codex CLI (`exec` / `resume` + lock-safe `queue`, zero idle daemons, `review` / `edit` presets, 24 offline tests) | Python 3.9+, `codex` CLI | **Verified:** Windows + Antigravity<br>**Spec-adapted (unverified):** macOS/Linux, Claude Code, Cursor, Pi ([adapters](./skills/codex-bridge/references/hosts.md)) |
| [**agy-deep-search**](./skills/agy-deep-search/SKILL.md) | Tiered isolated deep web research (`quick` \| `standard` \| `deep`) via AGY `run_workflow`: dual-track search, deterministic noise gate, isolated `web_fetch` + `verbatim_excerpts`, bounded 2nd hop, clean distillation + Citation Gate (99% offline line coverage) | Antigravity (AGY) `run_workflow`, Python 3.8+, `grok-search-rs` MCP | **Verified:** Windows + Antigravity (`quick`/`standard`/`deep` live-tested)<br>**Host-specific:** AGY only |
| [**research-loop**](./skills/research-loop/SKILL.md) | Host-agnostic bounded research state machine (`low` \| `medium` \| `high`): competing hypotheses, 6 steering moves, on-demand retrieval/critic/local-verification channels with degradation, compact 3-file workspace (`source_ref` table), and auditable Ratchet promotion gate | None (adapts to available host tools) | **Piloted (3-task blind A/B):** Windows + Antigravity & Codex CLI ([evaluation](./skills/research-loop/references/evaluation.md)) |

## Contributing

See [AGENTS.md](./AGENTS.md) for layout, portability rules (zero hardcoded paths), POSIX executable bits, and testing standards.

## License

[MIT](./LICENSE)
