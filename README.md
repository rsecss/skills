# Agent Skills

A curated, portable collection of open-source Agent Skills following the
[Agent Skills](https://agentskills.io/specification) format.

## Directory Structure

```text
.
├── AGENTS.md           # Authoring, portability, and review rules for agents
├── README.md
└── skills/
    └── <skill-name>/
        ├── SKILL.md
        ├── scripts/    # Optional deterministic helpers
        ├── references/ # Optional deep documentation & host adapters
        └── tests/      # Optional offline regression tests
```

## Available Skills

| Skill | Purpose | Platforms | Verification Status |
| :--- | :--- | :--- | :--- |
| [codex-bridge](./skills/codex-bridge/SKILL.md) | On-demand bidirectional multi-turn collaboration with local Codex CLI (`exec` / `exec resume` + lock-safe `queue` fallback) | Windows, macOS, Linux | **Verified**: Windows + Antigravity (offline tests + live CLI smoke). **Adapted to spec (unverified on host)**: macOS/Linux, Claude Code, Cursor, Pi. |

## Usage & Installation

Each folder under `skills/` is self-contained with zero machine-specific paths.
Install a skill by copying or symlinking `skills/<skill-name>` into your host's
skill directory:

| Host | User-Level (Global) Directory | Project-Level Directory | Notes |
| :--- | :--- | :--- | :--- |
| **Antigravity (AGY)** | `~/.gemini/config/skills/<skill-name>` | `.agents/skills/<skill-name>` | Verified end-to-end on Windows. |
| **Claude Code** | `~/.claude/skills/<skill-name>` | `.claude/skills/<skill-name>` | Use Claude's native `.claude/skills/` paths (do not assume `.agents/skills/`). |
| **Cursor** | `~/.cursor/skills/<skill-name>` or `~/.agents/skills/<skill-name>` | `.cursor/skills/<skill-name>` or `.agents/skills/<skill-name>` | Local user-level skills do not automatically sync to Cursor Cloud Agents. |
| **Pi (`pi-coding-agent`)** | `~/.pi/agent/skills/<skill-name>` | `.agents/skills/<skill-name>` (or `.pi/skills/<skill-name>`) | Follows Agent Skills open spec; unverified on live host. |

### Quick Symlink Examples

- **Windows (PowerShell — Directory Junction, no admin required)**:
  ```powershell
  New-Item -ItemType Junction -Path "<HOST_SKILLS_DIR>\<skill-name>" -Target "<REPO_DIR>\skills\<skill-name>"
  ```
- **macOS / Linux**:
  ```sh
  ln -s "<REPO_DIR>/skills/<skill-name>" "<HOST_SKILLS_DIR>/<skill-name>"
  ```

## Contributing / Adding a Skill

See [AGENTS.md](./AGENTS.md) for directory layout, portability checks (zero hardcoded user paths), progressive disclosure guidelines, POSIX executable bits, and testing expectations.

## License

This repository is licensed under the [MIT License](./LICENSE).
