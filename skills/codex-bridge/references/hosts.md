# Host Adapters for `codex-bridge`

`codex-bridge` scripts and output contracts are 100% host-agnostic. Use only
the short section matching your current agent host.

---

## Antigravity (AGY)

*Verification status: end-to-end tested on Windows with Antigravity.*

Antigravity supports native background-task completion wakeup and a one-shot
long safety-net notification.

### File Paths
- Write outgoing prompts with `write_file` to your conversation scratch
  directory: `<SCRATCH_DIR>/codex_msg_<n>.md`
- Pass `--result-file <SCRATCH_DIR>/codex_res_<n>.json` and read it back with
  `read_file`.

### `run_command` Parameters (Fixed)
- `BypassSandbox: true` (reading `~/.codex` and reaching Codex API require
  access outside the workspace sandbox; requires user approval/policy).
- `WaitMsBeforeAsync: 5000`
- `NotificationTimeoutSeconds: 600` (single 10-minute safety-net wakeup).
- Never set `IsDaemon: true`.

### Wakeup & Health-Check Flow
1. **Immediately after launching the bridge command, end your turn** (call no
   more tools; never call `schedule` or loop `manage_task`).
2. **Normal completion**: Antigravity wakes you automatically with the task
   output. Parse the trailing `CODEX_BRIDGE_RESULT` sentinel, read
   `result_file`, and follow `recommended_action` / `do_not_resend`.
3. **Single 600s safety-net wakeup**:
   - Call `manage_task(Action="status", TaskId=...)` **once**.
   - Read the latest `[codex-bridge HH:MM:SS] tick verdict=...` line computed by
     the script (never do mental timestamp arithmetic) and check `job_object` on
     the `start` line:
     - `verdict=healthy`: post a one-sentence progress update and **end your
       turn** without setting any timer (the script's own completion /
       `--idle-timeout` / `--max-runtime` exit will wake you).
     - `verdict=suspected_stalled` (or no tick at all): report the stuck point,
       `session_id`, `job_object`, and last heartbeat to the user; offer either
       to keep waiting until `--idle-timeout` or cancel via `manage_task(kill)`
       (when `job_object=true`, `codex` exits automatically; when `false`,
       verify `codex` exited before sending again).

---

## Claude Code

*Verification status: adapted to official Claude Code docs; not end-to-end tested in this repo.*

- **Skill path**: Claude Code provides `${CLAUDE_SKILL_DIR}` for locating the
  skill directory (distinct from the generic `<SKILL_DIR>` placeholder in
  `SKILL.md`).
- **Message & result files**: Write `<MSG_FILE>` with `Write` into a writable
  temp directory permitted by your host settings (e.g., `%TEMP%\codex-bridge\`
  on Windows or `/tmp/codex-bridge/` on macOS/Linux); pass `--result-file` or
  omit it so the script creates one and returns its path in
  `CODEX_BRIDGE_RESULT`. Read the full result JSON with `Read`.
- **Running the command (`Bash` tool)**:
  - **Preferred (foreground with long timeout)**: pass an explicit `timeout`
    (e.g., `600000` ms = 10 min, subject to `BASH_MAX_TIMEOUT_MS`) and let the
    script exit cleanly on completion or `--idle-timeout`.
  - **Optional (background)**: if running with `run_in_background: true`, wait
    for completion notification rather than polling in a tight loop.
- **Sandbox & policy compliance**: reading `~/.codex` and reaching Codex API
  may be blocked by Claude Code's sandbox. Do NOT silently bypass sandbox
  controls — explain the access requirement and follow the user's /
  organization's configured approval policy (e.g., `sandbox.allowUnsandboxedCommands`
  / explicit approval for `dangerouslyDisableSandbox` if permitted).

---

## Cursor / Pi / Generic Synchronous CLI Agents

*Verification status: adapted to Agent Skills / host conventions; not end-to-end tested in this repo.*

- **Never end your turn early**: if your host does not automatically wake the
  agent when a background shell process exits, always run `<BRIDGE_BIN>`
  **synchronously** in the foreground with the longest supported command
  timeout (e.g., 10 minutes if supported by the host).
- **Files**: write prompts to a temp file (`%TEMP%\codex-bridge\` or
  `/tmp/codex-bridge/`), pass `--message-file <MSG_FILE>`, and pass or omit
  `--result-file` — the script prints the exact `result_file` path on the final
  `CODEX_BRIDGE_RESULT` line.
- **Timeouts & safe recovery (never guess resend safety)**:
  1. First, if a `result_file` was written (or a `CODEX_BRIDGE_RESULT` line
     appeared), read it and strictly obey `do_not_resend`, `can_auto_retry`,
     `side_effects_observed`, and `recommended_action`.
  2. Only if the host shell killed the bridge before any result file was
     written: inspect `stderr` for `session_id` and `job_object`, verify no
     lingering `codex` process holds the session lock, run
     `<BRIDGE_BIN> inspect --thread <SESSION_ID> --json` to check whether the
     turn completed or is still queued, and **ask the user before resending**
     if delivery status is uncertain.
