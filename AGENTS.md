# AGENTS.md — Skills Repository Guide

This repository hosts reusable, open-source-ready Agent Skills under `skills/<skill-name>/`.
`AGENTS.md` defines this repository's always-on contract (layout, open-source hygiene, Git, and test gates). When scoping a new skill, adding or pruning rules, running isolated ablations, calibrating triggers, or auditing old skills, invoke the `skill-assay` skill (`skills/skill-assay/SKILL.md`) for the full L0/L1/L2 workflow.

## 1. Repository Layout

```text
skills/
└── <skill-name>/
    ├── SKILL.md           # Required: YAML frontmatter (name, description) + concise runbook
    ├── scripts/           # Optional: deterministic helper scripts (Python / Node / shell)
    ├── references/        # Optional: detailed protocol docs, schemas, troubleshooting
    ├── examples/          # Optional: sample inputs/outputs
    ├── assets/            # Optional: templates or static assets (or resources/)
    └── tests/             # Recommended whenever scripts/ is present
```

- Directory name `<skill-name>` must match `name` in `SKILL.md` frontmatter (lowercase, hyphenated).
- Always author and edit skill sources under `skills/<skill-name>/`. The root `.agents/skills/` directory is gitignored and reserved for local project-scoped symlinks/junctions into `skills/`.

## 2. Portability & Open-Source Hygiene (Hard Rules)

- **Zero machine-specific paths**: Never hardcode usernames, home directories (`C:\Users\<user>`, `/Users/<user>`, `/home/<user>`), drive letters (`D:\`, `E:\`), or private repo URLs in docs, scripts, or tests.
- **Relative links & placeholders**: In `SKILL.md`, link bundled scripts and docs using relative links (`./scripts/...`, `./references/...`). Use placeholders (`<SKILL_DIR>`, `<WORKSPACE_DIR>`, `<SCRATCH_DIR>`) and let the agent resolve `<SKILL_DIR>` from the loaded `SKILL.md` path at runtime.
- **Configuration via env/flags**: Any machine-local override must come from CLI flags or environment variables — never committed config files.
- **No secrets**: Never commit tokens, API keys, credentials, or personal session logs.
- **Line endings & executable bits**: Keep POSIX scripts LF and Windows `.cmd`/`.bat`/`.ps1` CRLF (`.gitattributes` enforces this). When adding an extensionless or `.sh` POSIX entrypoint, set its executable bit in Git:
  `git update-index --chmod=+x skills/<skill-name>/<entrypoint>`

## 3. Skill Authoring Discipline

- **Progressive disclosure**: Keep `SKILL.md` focused on activation triggers, workflow, and guardrails. Move bulky schemas, tables, and edge-case references into `references/`.
- **Tight trigger scope**: Write a precise `description` in frontmatter stating both *what* the skill does and *when* it should (and should not) activate. Avoid overly broad triggers that fire on ordinary tasks.
- **Scriptify deterministic work**: Encapsulate fragile shell quoting, encoding (UTF-8), timeout handling, lock/state checks, and structured output parsing in `scripts/` rather than asking the LLM to improvise shell one-liners.
- **Cross-platform awareness**: Prefer Python standard library (zero external dependencies when practical) or clearly document runtime prerequisites and platform caveats.

## 4. Verification Before Finishing Changes

- Whenever a skill contains `scripts/`, run its offline test suite before concluding.
- Run static lint and portability hygiene before finishing: `python skills/skill-assay/scripts/lint_skill.py skills/<skill-name>` (use `--strict` on new or refactored skills to verify frontmatter, links, TOCs, and zero leaked personal paths or secrets).
- Use Conventional Commits (`feat(skill-name): ...`, `fix(skill-name): ...`, `docs: ...`) when creating commits.
