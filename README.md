# Personal Agent Skills

A curated, portable collection of reusable skills for AI coding agents (Antigravity, Codex CLI, Claude Code, and other Agent Skills-compatible tools).

## Directory Structure

```text
.
├── AGENTS.md           # Authoring, portability, and review rules for agents
├── README.md
└── skills/
    └── <skill-name>/
        ├── SKILL.md
        ├── scripts/    # Optional deterministic helpers
        ├── references/ # Optional deep documentation
        └── tests/      # Optional offline regression tests
```

## Installed Skills

*(No skills added yet. Add skills under `skills/<skill-name>/` and list them here.)*

| Skill | Purpose | Platforms |
| :--- | :--- | :--- |
| — | — | — |

## Usage & Installation

Each folder under `skills/` is self-contained with zero machine-specific paths. You can install a skill globally or per-project by copying or symlinking it.

### Antigravity (Global)

- **Windows (PowerShell)**:
  ```powershell
  New-Item -ItemType SymbolicLink -Path "$env:USERPROFILE\.gemini\config\skills\<skill-name>" -Target "<REPO_DIR>\skills\<skill-name>"
  ```
- **macOS / Linux**:
  ```sh
  ln -s "<REPO_DIR>/skills/<skill-name>" "$HOME/.gemini/config/skills/<skill-name>"
  ```

### Project-Local (Shared via VCS)

Copy or link into `.agents/skills/<skill-name>` at your project root.

## Contributing / Adding a Skill

See [AGENTS.md](./AGENTS.md) for directory layout, portability checks (zero hardcoded user paths), progressive disclosure guidelines, and testing expectations.
