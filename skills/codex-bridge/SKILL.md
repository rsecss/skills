---
name: codex-bridge
description: >-
  Conduct on-demand bidirectional, multi-turn conversations with local Codex CLI
  sessions via a deterministic, cross-platform bridge script. ONLY activate when
  the user explicitly asks to interact, collaborate, review, or continue a
  session with local Codex; never load or probe Codex in ordinary sessions.
license: MIT
compatibility: >-
  Requires Python 3.9+, local Codex CLI (codex), and access to ~/.codex plus
  network. End-to-end verified on Windows + Antigravity; macOS/Linux and other
  Agent Skills hosts are adapted to spec and require host verification.
---

# Codex Bridge (On-Demand Local Codex CLI Collaboration)

Bridge any AI coding agent with local Codex CLI (`codex`) through a single
host-agnostic, deterministic script entrypoint
([codex-bridge.cmd](./codex-bridge.cmd) on Windows,
[codex-bridge](./codex-bridge) on macOS/Linux →
[scripts/codex_bridge.py](./scripts/codex_bridge.py)).

On-demand headless `exec` / `exec resume` leaves **zero idle processes**, while
supporting lock-safe `queue` fallback for active Codex Desktop / TUI / daemon
threads.

## Activation Boundary (Strict Lazy Loading)

- **Default silent**: In ordinary conversations, NEVER load `codex-bridge`,
  NEVER pre-probe `locate`/`list`/`inspect`, and NEVER keep Codex hanging in the
  background.
- **Explicit trigger only**: Activate ONLY when the user explicitly asks to
  involve, message, or inspect local Codex.
- **Dormant after completion**: Every turn runs as an on-demand process and
  exits cleanly upon completion. Zero background daemon remains afterward.

## Portable Entrypoint & Invocation Contract

`<SKILL_DIR>` below is a repository placeholder (not a universal runtime
variable — hosts differ, e.g. Claude Code exposes `${CLAUDE_SKILL_DIR}` while
other hosts resolve it from the loaded `SKILL.md` path). Derive `<SKILL_DIR>`
from the directory containing this `SKILL.md`, then choose the platform
entrypoint:
- **Windows**: `<SKILL_DIR>\codex-bridge.cmd`
- **macOS / Linux**: `<SKILL_DIR>/codex-bridge` (or `python3 <SKILL_DIR>/scripts/codex_bridge.py`)

Optional environment overrides (never hardcoded in the skill):
- `CODEX_HOME`: override default `~/.codex` storage root.
- `CODEX_BIN`: override auto-discovered `codex` binary path.

Core invocation rules (all hosts):
1. **Use files, never pipes**: write the outgoing prompt to a UTF-8 file
   (`<MSG_FILE>`) and pass `--message-file <MSG_FILE>` (plus optional
   `--result-file <RES_FILE>`; if omitted, the script atomically creates one in
   the system temp directory and prints its path in the sentinel).
2. **Flat literal arguments only**: expand `<SKILL_DIR>`, `<WORKSPACE_DIR>`,
   and file paths to literal absolute paths — no pipes (`|`), no here-strings,
   no shell variables (`$VAR`), no command substitutions (`$(...)`), no `&&`.
3. **Never poll in a loop**: the script enforces `--idle-timeout 900` and
   `--max-runtime 3600` (with periodic `stderr` `tick verdict=healthy|suspected_stalled`
   lines), guaranteeing process termination.
4. **Never run as a daemon**: each invocation is a single-turn, finite process.

## Host Execution Mode Routing

Before running your first command, match your host's runtime model and read the
corresponding short adapter in [references/hosts.md](./references/hosts.md):

| Host Capability | Execution Strategy | Adapter |
| :--- | :--- | :--- |
| **Native async completion wakeup** (e.g., Antigravity, Claude Code background tasks) | Start as a non-daemon background task with a single long safety-net timeout (e.g., 600s), end the turn with zero polling, and wait for the runtime to wake you on exit. | [references/hosts.md](./references/hosts.md) |
| **Synchronous terminal / no auto-wakeup** (e.g., Cursor, Pi, generic CLI agents) | Run synchronously with a long shell timeout (e.g., 10 min) and wait for exit; **never** end your turn early without a wakeup mechanism. | [references/hosts.md](./references/hosts.md) |

## Quick Workflow

Replace `<BRIDGE_BIN>` with the expanded literal path to `codex-bridge.cmd`
(Windows) or `codex-bridge` (macOS/Linux).

### 1. Start a Fresh On-Demand Thread

Choose a script-enforced `--preset`:
- `--preset review` → `read-only` (code review, research, debugging advice)
- `--preset edit` → `workspace-write` (delegated edits when the host agent is
  not editing the same files concurrently)

```text
<BRIDGE_BIN> start --cwd <WORKSPACE_DIR> --preset review --message-file <MSG_FILE> --result-file <RES_FILE>
```

### 2. Continue an Existing Session

```text
<BRIDGE_BIN> send --thread <SESSION_ID> --preset review --message-file <MSG_FILE> --result-file <RES_FILE>
```

`--preset` and `--sandbox` apply only to `exec` turns and fail closed if routed
through `codex queue` (active Desktop/daemon consumer or `active_writer_lock`
fallback), because `codex queue` inherits the consumer session's own sandbox.
Omit `--preset`/`--sandbox` when intentionally queueing into an active
Desktop/daemon session, or use `start --preset review` for a fresh read-only
thread.

Optional overrides: `--model <MODEL>`, `--mode auto|exec|queue`,
`--sandbox read-only|workspace-write|danger-full-access`, `--max-runtime <SEC>`,
`--idle-timeout <SEC>`.

### 3. Discover & Inspect Sessions (Only When Asked)

```text
<BRIDGE_BIN> list --limit 10 --json
<BRIDGE_BIN> list --cwd <WORKSPACE_DIR> --limit 10 --json
<BRIDGE_BIN> inspect --cwd <WORKSPACE_DIR> --thread <UUID|keyword|latest> --turns 3 --json
<BRIDGE_BIN> locate --json
```

`--cwd` uses exact normalized working-directory matching (excluding
subdirectories) and scopes `latest`, keyword, and UUID resolution consistently.

## Parsing Results (Deterministic Script Signals)

1. Read the trailing sentinel line from command output:
   `CODEX_BRIDGE_RESULT {"status":...,"recommended_action":...,"do_not_resend":...,"can_auto_retry":...,"side_effects_observed":...,"job_object":...,"session_id":...,"result_file":...}`
2. Read the full structured JSON from `result_file` (never rely on truncated
   console output for long replies).
3. Follow the script-computed decision fields directly:
   - `status == "completed"` (`recommended_action == "continue"`): proceed with
     the next autonomous turn or synthesize the final report.
   - `recommended_action == "retry_once"` (`can_auto_retry == true` AND
     `side_effects_observed == false` — only emitted when no commands, file
     changes, tool calls such as `mcp_tool_call` / `collab_tool_call` / unknown
     or missing item types, or in-flight items ran before `turn_failed` /
     `stream_error` / `incomplete_stream`): you may retry once against the same
     `session_id`; if it fails again, report to the user.
   - `do_not_resend == true` (`queued_pending` / `queued_no_consumer` /
     `queued` / `queue_uncertain`): **NEVER resend the same message**. Report
     the `session_id` and `queued_message_id` (if present), inspect the
     session, or run `wait --thread <SESSION_ID>`.
   - `recommended_action == "switch_to_auto"` (`active_writer_lock` in explicit
     `--mode exec`): rerun once with `--mode auto`.
   - `recommended_action == "ask_user"` (`stalled` / `timeout` / `turn_aborted` /
     `queue_uncertain` / failure with `side_effects_observed == true` /
     `error`): report `session_id`, `status`, `side_effects_observed`, and last
     summary to the user.

### Process Cleanup Guarantee (`job_object`)

- On Windows, the script binds a Job Object (`KILL_ON_JOB_CLOSE`) for both
  `exec` and `queue` CLI subprocesses and always reports a boolean
  `job_object=true|false` on the `start` stderr line and final output (in
  `queue` mode this protects the `codex queue` subprocess, not an external
  Desktop/daemon consumer).
- On macOS/Linux, `exec` runs in an isolated process group (`os.killpg` on
  timeout) and reports `job_object=false`.
- Whenever `job_object=false`, terminating the bridge externally may NOT stop
  `codex` — warn the user and verify no lingering `codex` process holds the
  session lock before sending again.

## Autonomous Multi-Turn Discipline

Before starting a multi-turn loop with Codex, establish:
1. **Goal & target session** (`start` new thread or exact `session_id`).
2. **Round limit** (default 3, max 5) and **stop conditions** (consensus,
   deliverable complete, blocking disagreement, or error).
3. **Silent/minimal autonomy**: do not spam intermediate turns to the user;
   seamlessly advance rounds on completion and present a concise final
   synthesis once converged or blocked.

### Post-Session Decision Distillation (Optional)

Only after a discussion converges on a durable architectural choice, review
conclusion, or root-cause finding (skip routine Q&A and intermediate turns):
- **Git repository**: prefer integrating a concise decision note into the
  project's existing documentation convention (e.g., `docs/decisions/`,
  `docs/reviews/`, or `DECISIONS.md`). If no convention exists yet, confirm the
  target path with the user first so read-only or external repositories remain
  clean.
- **Non-Git / local-only workspace**: keep the summary local (e.g., host-side
  notes or artifacts) rather than creating repo-style doc directories.
- **Content hygiene**: record **context, key trade-offs, final decision, and
  rationale** only — never dump raw chat transcripts, local absolute paths,
  `session_id`, `rollout_path`, or secrets/credentials. When full local replay
  is needed later on the same machine, locate the session read-only via
  `list --cwd <WORKSPACE_DIR>` and `inspect --cwd <WORKSPACE_DIR>`.

## Anti-Pattern Red Lines

- NEVER load, probe, or keep Codex running when the user did not explicitly ask
  for Codex.
- NEVER poll task status in a loop or set recurring timers to watch Codex.
- NEVER pipe prompts (`|`, here-strings) or shell variables into the command.
- NEVER resend a message when `do_not_resend == true`.
- NEVER hand-edit `~/.codex` SQLite DBs, rollout JSONL, or lock files, and
  never read credential files.
- For deep protocol details, rollout JSONL schema, and PowerShell fallback, see
  [references/protocol.md](./references/protocol.md).
