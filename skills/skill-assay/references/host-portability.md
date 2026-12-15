# Host Portability Reference (6 Repository Hosts)

Portability reference scoped strictly to the six hosts supported by this repository: **Antigravity**, **Claude Code**, **Cursor**, **Codex**, **OpenCode**, and **Pi**, anchored on the [Agent Skills open specification](https://agentskills.io/specification).

## Contents

- [1. Portable Core vs Host Extensions](#1-portable-core-vs-host-extensions)
- [2. Discovery Paths and Precedence](#2-discovery-paths-and-precedence)
- [3. Invocation Controls and Context Budgets](#3-invocation-controls-and-context-budgets)
- [4. Isolation and Telemetry Degradation](#4-isolation-and-telemetry-degradation)
- [5. Verification Status](#5-verification-status)

---

## 1. Portable Core vs Host Extensions

Treat only the open-standard core as universally portable across all six hosts:

| Field / Asset | Portability | Guidance |
| --- | --- | --- |
| `name` (1-64 chars, lowercase `a-z0-9-`, must match parent folder) | **Universal (Required)** | Always match directory name verbatim; no leading/trailing `-` or `--`. |
| `description` (1-1024 chars, single-line imperative) | **Universal (Required)** | Front-load primary job and trigger words in the first ~180-200 chars to survive catalog truncation. |
| `license`, `compatibility` (<=500 chars), `metadata` | **Spec Optional** | Include only when needed; keep `compatibility` factual and concise. |
| `allowed-tools` | **Experimental / Host-dependent** | Space-separated pre-approved tool list; support and enforcement vary across hosts — audit security impact and never rely on it as the sole guardrail. |
| `disable-model-invocation`, `user-invocable`, `context`, `hooks` | **Host Extension (e.g., Claude Code)** | Safe to include when targeting supporting hosts, but document manual-only intent or fallback behavior in `SKILL.md` for hosts that ignore the field. |
| `agents/openai.yaml` | **Codex Extension** | Optional metadata/UI/policy file for Codex (e.g., `policy.allow_implicit_invocation: false`, MCP `dependencies.tools`). Ignored cleanly by non-Codex hosts. |
| Relative paths (`./scripts/...`, `./references/...`) + `<SKILL_DIR>` | **Universal** | Never hardcode home directories, drive letters, or host-specific env vars (such as `${CLAUDE_SKILL_DIR}`) inside portable instructions without noting the generic `<SKILL_DIR>` resolution. |

---

## 2. Discovery Paths and Precedence

Maintain skills in a single source of truth (such as a Git repo or `.agents/skills/<name>/`) and link into host-specific paths where required:

| Host | Global Path | Project Path | Key Discovery Notes |
| --- | --- | --- | --- |
| **Antigravity** | `~/.gemini/config/skills/<name>` | `.agents/skills/<name>` | Verified end-to-end on Windows in this repo; also reads built-in skills. |
| **Claude Code** | `~/.claude/skills/<name>` | `.claude/skills/<name>` | Native `.claude/skills/`; nested subdirectory skills lazy-load when files in that subtree are touched; supports worktree fallback and `--add-dir` prefixed collision resolution (`/prefix:name`). |
| **Cursor** | `~/.cursor/skills/<name>` | `.cursor/skills/<name>` | Also scans `.agents/skills/`; local skills do not auto-sync to Cloud Agents. |
| **Codex** | `~/.agents/skills/<name>` | `.agents/skills/<name>` | Scans `.agents/skills` from CWD up to repo root, plus `/etc/codex/skills` (admin) and bundled system skills (`$skill-creator`, `$skill-installer`); follows symlinks. |
| **OpenCode** | `~/.config/opencode/skills/<name>` | `.agents/skills/<name>` | Follows the `.agents/skills/` project convention. |
| **Pi** | `~/.agents/skills/<name>` | `.agents/skills/<name>` | Also supports `.pi/skills/`. |

Cross-platform linking (use directory junctions on Windows to avoid admin prompts):

```powershell
# Windows (PowerShell)
New-Item -ItemType Junction -Path "<HOST_SKILLS_DIR>\<skill-name>" -Target "<REPO_DIR>\skills\<skill-name>"
```

```sh
# macOS / Linux
ln -s "<REPO_DIR>/skills/<skill-name>" "<HOST_SKILLS_DIR>/<skill-name>"
```

---

## 3. Invocation Controls and Context Budgets

- **Turn-zero routing inspects only metadata (`name` + `description`):** Full `SKILL.md` bodies load only after selection. Never hide primary trigger cues inside the body.
- **Catalog truncation risk:** Codex caps the initial skills catalog at **2% of the context window** (or **8,000 characters** fallback, configurable via `skills.max_context_tokens` up to 10,000 tokens) and **shortens descriptions first** when overloaded before omitting skills. Always front-load the core trigger intent in the opening sentence of `description`.
- **Blocking implicit invocation (manual-only / side-effectful skills):**
  - **Claude Code:** set `disable-model-invocation: true` in YAML frontmatter (and `user-invocable: false` for model-only background skills).
  - **Codex:** set `policy.allow_implicit_invocation: false` inside `agents/openai.yaml` (explicit `$skill` / `/skills` invocation remains enabled).
  - **Other hosts:** keep `disable-model-invocation: true` in frontmatter if supported and state explicit-only invocation at the top of `description` as a belt-and-suspenders guardrail.
- **Distribution vs local authoring:** Direct skill folders work for local development and repo check-ins (`npx skills add <owner/repo>`); for cross-repo distribution bundled with MCP servers or hooks, package as a host plugin where supported (Claude Code / Codex plugins).

---

## 4. Isolation and Telemetry Degradation

Adapt `skill-assay` Steps 3 and 5 cleanly to the active host's capabilities:

| Capability | Preferred Path | Degradation When Unavailable |
| --- | --- | --- |
| **Isolated ablation runs** | Spawn fresh sub-agents in parallel (Antigravity `invoke_subagent`, Claude Code subagents / `context: fork`) | Run fresh headless CLI invocations (`codex exec --json --sandbox workspace-write`) or separate clean sessions; never reuse the drafting session. |
| **Usage telemetry** | Lightweight hook log recording skill activations, or built-in audits (e.g., Claude Code `/doctor`) | Periodic manual review against Git history and active workflows; still honor explicit `pin` tags for critical manual-only skills. |
| **Cross-harness spot check** | Test L2 shared skills on both the primary host and at least one secondary target host (or flagship + lighter model tier) | Record single-host / single-model verification status explicitly in `README.md` or skill notes instead of claiming universal pass rates. |

---

## 5. Verification Status

- **Verified from official docs:** `agentskills.io` spec, Claude Code skills docs (discovery, invocation controls, `/doctor`, worktree/nested loading), Codex build-skills & eval-skills docs (2% / 8,000-char catalog budget, `.agents/skills/` hierarchy, `agents/openai.yaml`, `codex exec --json`).
- **Verified locally in this repo:** Antigravity discovery & symlink/junction workflow on Windows.
- **Spec-adapted (unverified end-to-end in this repo):** Cursor, OpenCode, and Pi runtime specifics beyond the paths documented in this repository's `README.md`.
