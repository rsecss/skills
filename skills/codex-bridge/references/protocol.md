# Codex Bridge Protocol & Windows Technical Reference

This reference documents the empirically verified behavior of local Codex CLI
and Windows Codex Desktop sessions (`codex-cli 0.171.x` / `0.172.x`) and the
`codex-bridge` v2.1 runtime contract.

## Contents

- [0. Current Implementation Phase & Contract (v2.1 Phase 1)](#0-current-implementation-phase--contract-v21-phase-1)
- [1. Binary Resolution (Version-Independent)](#1-binary-resolution-version-independent)
- [2. Mode Routing Matrix](#2-mode-routing-matrix)
- [3. Session Storage & Verified Rollout JSONL Schema](#3-session-storage--verified-rollout-jsonl-schema)
- [4. Known Pitfalls & Mitigations](#4-known-pitfalls--mitigations)
- [5. Raw PowerShell 5.1 Fallback (No Python)](#5-raw-powershell-51-fallback-no-python)

## 0. Current Implementation Phase & Contract (v2.1 Phase 1)

- **Implemented in Phase 1**:
  - Portable wrapper entrypoints: `codex-bridge.cmd` (Windows) and
    `codex-bridge` (macOS/Linux), resolving `scripts/codex_bridge.py` relative
    to the skill directory with `PYTHONUTF8=1` and `PYTHONIOENCODING=utf-8`
    (zero hardcoded machine paths; customize via `CODEX_HOME` / `CODEX_BIN`).
  - Process-tree cleanup: Windows binds a Job Object
    (`JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`) at startup for both `exec` and
    `queue` CLI subprocesses; macOS/Linux isolates `exec` in a dedicated
    process group (`start_new_session=True` + `os.killpg` on timeout).
    `job_object` is always emitted as a strict boolean (`true|false`, never
    `null`) on both the `start` stderr line and final output (in `queue` mode
    it protects the bridge's `codex queue` subprocess, not an external
    Desktop/daemon consumer).
  - Three-thread streaming `Popen` engine for `exec` / `exec resume --json` with
    single-line `stderr` heartbeats and periodic `tick verdict=healthy|suspected_stalled`
    computed from `time.monotonic()`.
  - Strict dual-condition completion check: `status == "completed"` requires
    **both** `turn.completed` AND `returncode == 0` (or rollout `task_complete`
    in `queue` / `wait` modes).
  - Atomic `--result-file` JSON output + single trailing sentinel line
    `CODEX_BRIDGE_RESULT {...}` (resistant to merged stdout/stderr and middle
    truncation in background task logs; `--json` retains full stdout JSON).
  - Deterministic fail-closed decision fields (`side_effects_observed`,
    `do_not_resend`, `can_auto_retry`, `recommended_action`): `can_auto_retry`
    is **only** `true` when a failure occurred with zero observed commands,
    file changes, tool calls (`mcp_tool_call` / `collab_tool_call` / any
    unknown future `item.type`), or in-flight items; queued and
    `queue_uncertain` states force `do_not_resend=true`.
- **Planned for Phase 2 / Phase 3 (not yet active in Phase 1)**:
  - Phase 2: `send --mode auto` Exec-First routing restricted to exec-originated
    sessions (`session_meta.originator == "codex_exec"` or `source == "exec"`),
    plus byte-offset incremental rollout tailing and paginated-history
    self-check. Currently in Phase 1, `--mode auto` still uses the consumer
    probe matrix in Section 2 below.
  - Phase 3: `--preset parallel`, `--worktree`, `--add-dir`, `--output-schema`,
    `--ephemeral`.

### `exec --json` Event Lifecycle (`codex-rs/exec/src/exec_events.rs`)

- Top-level `type`: `thread.started` (`thread_id`), `turn.started`,
  `item.started` / `item.updated` / `item.completed`, `turn.completed` (`usage`),
  `turn.failed` (`error.message`), `error` (`message`).
- Item `item.type` values: `agent_message`, `reasoning`, `command_execution`,
  `file_change`, `mcp_tool_call`, `collab_tool_call`, `web_search`,
  `todo_list`, `error`.
- Why `notify` is NOT used on Windows: `notify` passes its JSON payload on the
  command line and silently fails on long `input-messages`
  (`openai/codex#18309`, single source) and does not emit failure/heartbeat
  events.

## 1. Binary Resolution (Version-Independent)

Never hardcode versioned `WindowsApps\OpenAI.Codex_*` paths. Resolution order
used by `scripts/codex_bridge.py`:

1. `CODEX_BIN` environment variable (explicit override).
2. `codex` on `PATH`:
   - If npm installs a `.cmd` / `.ps1` shim, resolve directly to the underlying
     native `vendor\<triple>\bin\codex.exe` (or `node.exe <codex.js>`), avoiding
     `cmd.exe` OEM codepage corruption and shell metacharacter issues.
3. Windows Codex Desktop Appx fallback:
   ```powershell
   $cmd = Get-Command codex -ErrorAction SilentlyContinue
   $codex = if ($cmd) { $cmd.Source } else { $null }
   if (-not $codex) {
       $pkg = Get-AppxPackage *Codex* -ErrorAction SilentlyContinue | Select-Object -First 1
       if ($pkg) { $codex = Join-Path $pkg.InstallLocation "app\resources\codex.exe" }
   }
   ```
   > Note: Do NOT use the PowerShell 7-only `?.` null-conditional operator in
   > scripts that may run under Windows PowerShell 5.1.

## 2. Mode Routing Matrix

| Active Consumer | Recommended Command | Turn Trigger in Rollout | Notes |
| :--- | :--- | :--- | :--- |
| **Codex Desktop GUI open** | `codex queue --thread <ID> --message <MSG>` | `turn_trigger: "queue"` | Avoids `already has an active writer` lock error; Desktop consumes queued turn live in the open window. |
| **Local `app-server daemon` running** | `codex queue --thread <ID> --message <MSG> --resume` | `turn_trigger: "queue"` | Daemon wakes/resumes the thread and writes completion to rollout JSONL. |
| **No Desktop / No Daemon (unlocked thread)** | `codex exec resume --skip-git-repo-check --json <ID> -` (UTF-8 stdin) | `turn_trigger: "exec"` | Synchronous JSONL stdout + rollout append. If lock is unexpectedly held, fall back to `queue`. |
| **Fresh headless conversation** | `codex exec --skip-git-repo-check --json -C <DIR> -` (UTF-8 stdin) | `turn_trigger: "exec"` | Emits `thread.started` with `thread_id`; creates rollout under `~/.codex/sessions/YYYY/MM/DD/`. |

## 3. Session Storage & Verified Rollout JSONL Schema

Storage roots under `$CODEX_HOME` (default `$env:USERPROFILE\.codex`):
- `session_index.jsonl`: Desktop/TUI-named sessions (`id`, `thread_name`,
  `updated_at`). **Caveat**: headless `codex exec` sessions are written to
  `sessions/` but may not appear in `session_index.jsonl`, so discovery merges
  both sources.
- `sessions/YYYY/MM/DD/rollout-<timestamp>-<SESSION_ID>.jsonl`: authoritative
  append-only event log.

Key JSONL record shapes:
- **Session metadata (`type == "session_meta"`)**:
  - `payload.id`, `payload.cwd`, `payload.originator`, `payload.thread_source`
  - Regular user threads have `thread_source == "user"`.
  - Internal review/subagent threads (e.g. `Guardian review`) have
    `thread_source == "guardian_review"` and `payload.parent_thread_id`; skip
    them by default.
- **Turn start (`type == "event_msg"`, `payload.type == "task_started"`)**:
  - `payload.turn_id`
  - `payload.turn_attribution.turn_trigger`: `"user"`, `"exec"`, or `"queue"`
- **Completed items (`type == "event_msg"`, `payload.type == "item_completed"`)**:
  - User message: `payload.item.type == "UserMessage"`,
    `payload.item.content[].text`
  - Assistant final answer: `payload.item.type == "AgentMessage"`,
    `payload.item.phase == "final_answer"`, `payload.item.content[].text`
- **Turn completion (`type == "event_msg"`, `payload.type == "task_complete"`)**:
  - `payload.turn_id`
  - `payload.last_agent_message` (primary final reply string)
  - `payload.duration_ms`
- **Turn aborted (`type == "event_msg"`, `payload.type == "turn_aborted"`)**:
  - Stop waiting immediately and report aborted status.

## 4. Known Pitfalls & Mitigations

1. **`already has an active writer`**: happens when `codex exec resume` targets
   a thread held by Codex Desktop or daemon. Switch to `codex queue`.
2. **`Warning: message was queued, but could not resume thread ...: start a local daemon or specify a server with --remote`**:
   `codex queue --resume` exits `0` even when no daemon/Desktop is running; the
   message stays persisted in the thread's queue until Desktop opens it,
   `codex app-server daemon start` runs, or `codex exec resume` drains it.
3. **PowerShell 5.1 UTF-8 mojibake**: always force UTF-8 before running raw
   PowerShell commands with Chinese text:
   ```powershell
   [Console]::InputEncoding  = [System.Text.UTF8Encoding]::new($false)
   [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
   $OutputEncoding           = [System.Text.UTF8Encoding]::new($false)
   ```

## 5. Raw PowerShell 5.1 Fallback (No Python)

Use this single-invocation synchronous script only as a no-Python emergency
fallback: the bounded in-script rollout wait is not agent-level polling (never
split it into repeated agent tool-call polling loops or timers). For
fire-and-forget queueing into an open Desktop session, stop after `codex queue`
and omit the wait block.

```powershell
[Console]::InputEncoding  = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$OutputEncoding           = [System.Text.UTF8Encoding]::new($false)

$cmd = Get-Command codex -ErrorAction SilentlyContinue
$codex = if ($cmd) { $cmd.Source } else { $null }
if (-not $codex) {
    $pkg = Get-AppxPackage *Codex* -ErrorAction SilentlyContinue | Select-Object -First 1
    $codex = Join-Path $pkg.InstallLocation "app\resources\codex.exe"
}

$sid = "<SESSION_ID>"
$rf = Get-ChildItem "$env:USERPROFILE\.codex\sessions" -Recurse -Filter "*$sid*.jsonl" | Select-Object -First 1
$before = (Get-Content -Encoding UTF8 $rf.FullName).Count

# Active Desktop session:
& $codex queue --thread $sid --message "你好，请汇报当前进展。"

# Wait for task_complete in newly appended rollout lines:
$done = $false
for ($i = 0; $i -lt 90; $i++) {
    Start-Sleep -Seconds 2
    $lines = Get-Content -Encoding UTF8 $rf.FullName
    if ($lines.Count -gt $before) {
        foreach ($l in $lines[$before..($lines.Count - 1)]) {
            $o = $l | ConvertFrom-Json
            if ($o.type -eq "event_msg" -and $o.payload.type -eq "task_complete") {
                Write-Output $o.payload.last_agent_message
                $done = $true
                break
            }
        }
        if ($done) { break }
    }
}
```
