#!/usr/bin/env python3
"""Deterministic fake Codex CLI for offline unit testing of codex_bridge.py."""

from __future__ import annotations

import json
import os
import sys
import time


def emit(obj: dict) -> None:
    print(json.dumps(obj, ensure_ascii=False), flush=True)


def main() -> int:
    for name in ("stdin", "stdout", "stderr"):
        s = getattr(sys, name, None)
        if s is not None and hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")

    scenario = os.environ.get("FAKE_CODEX_SCENARIO", "ok")
    args = sys.argv[1:]
    prompt = sys.stdin.read() if (args and args[-1] == "-") else ""
    sid = os.environ.get("FAKE_CODEX_SID", "11111111-2222-3333-4444-555555555555")

    if scenario == "active_writer_lock":
        print("Error: session already has an active writer", file=sys.stderr, flush=True)
        return 1

    emit({"type": "thread.started", "thread_id": sid})
    emit({"type": "turn.started"})

    if scenario == "ok":
        emit({
            "type": "item.started",
            "item": {"id": "item_1", "type": "command_execution", "command": "pytest -q", "aggregated_output": "", "exit_code": None, "status": "in_progress"},
        })
        emit({
            "type": "item.completed",
            "item": {"id": "item_1", "type": "command_execution", "command": "pytest -q", "aggregated_output": "1 passed", "exit_code": 0, "status": "completed"},
        })
        emit({
            "type": "item.completed",
            "item": {"id": "item_2", "type": "file_change", "changes": [{"path": "src/demo.py", "kind": "update"}], "status": "completed"},
        })
        emit({
            "type": "item.completed",
            "item": {"id": "item_3", "type": "agent_message", "text": f"ECHO_ARGS={' '.join(args)} | PROMPT_LEN={len(prompt)}"},
        })
        emit({"type": "turn.completed", "usage": {"input_tokens": 100, "cached_input_tokens": 50, "output_tokens": 25}})
        return 0

    if scenario == "turn_failed":
        emit({"type": "turn.failed", "error": {"message": "upstream rate limit"}})
        return 1

    if scenario == "turn_failed_after_side_effect":
        emit({
            "type": "item.started",
            "item": {"id": "cmd_se", "type": "command_execution", "command": "git apply patch.diff", "aggregated_output": "", "exit_code": None, "status": "in_progress"},
        })
        emit({
            "type": "item.completed",
            "item": {"id": "cmd_se", "type": "command_execution", "command": "git apply patch.diff", "aggregated_output": "applied", "exit_code": 0, "status": "completed"},
        })
        emit({"type": "turn.failed", "error": {"message": "model stream interrupted after tool"}})
        return 1

    if scenario == "eof_with_in_flight_cmd":
        emit({
            "type": "item.started",
            "item": {"id": "cmd_inflight", "type": "command_execution", "command": "npm run migrate", "aggregated_output": "", "exit_code": None, "status": "in_progress"},
        })
        return 1

    if scenario == "turn_failed_after_mcp_call":
        emit({
            "type": "item.started",
            "item": {"id": "mcp_1", "type": "mcp_tool_call", "server": "github", "tool": "create_issue", "arguments": {}, "status": "in_progress"},
        })
        emit({
            "type": "item.completed",
            "item": {"id": "mcp_1", "type": "mcp_tool_call", "server": "github", "tool": "create_issue", "arguments": {}, "status": "completed"},
        })
        emit({"type": "turn.failed", "error": {"message": "failed after external mcp mutation"}})
        return 1

    if scenario == "turn_failed_after_unknown_item":
        emit({
            "type": "item.completed",
            "item": {"id": "u_1", "type": "future_mutating_tool", "status": "completed"},
        })
        emit({"type": "turn.failed", "error": {"message": "failed after unknown tool"}})
        return 1

    if scenario == "turn_failed_after_missing_item_type":
        emit({
            "type": "item.completed",
            "item": {"id": "u_2", "status": "completed"},
        })
        emit({"type": "turn.failed", "error": {"message": "failed after untyped item"}})
        return 1

    if scenario == "error_then_completed":
        emit({"type": "error", "message": "transient reconnect warning"})
        emit({"type": "item.completed", "item": {"id": "item_1", "type": "agent_message", "text": "recovered ok"}})
        emit({"type": "turn.completed", "usage": {"input_tokens": 10, "cached_input_tokens": 0, "output_tokens": 5}})
        return 0

    if scenario == "stream_error":
        emit({"type": "error", "message": "fatal stream disconnect"})
        return 1

    if scenario == "incomplete_eof":
        emit({"type": "item.completed", "item": {"id": "item_1", "type": "agent_message", "text": "partial reply"}})
        return 0

    if scenario == "completed_nonzero_exit":
        emit({"type": "item.completed", "item": {"id": "item_1", "type": "agent_message", "text": "done but nonzero"}})
        emit({"type": "turn.completed", "usage": {"input_tokens": 10, "cached_input_tokens": 0, "output_tokens": 5}})
        return 1

    if scenario == "hang_after_thread":
        emit({"type": "item.completed", "item": {"id": "item_1", "type": "agent_message", "text": "working..."}})
        time.sleep(30)
        return 0

    if scenario == "in_flight_cmd":
        emit({
            "type": "item.started",
            "item": {"id": "cmd_1", "type": "command_execution", "command": "long-build --all", "aggregated_output": "", "exit_code": None, "status": "in_progress"},
        })
        time.sleep(2.2)
        emit({
            "type": "item.completed",
            "item": {"id": "cmd_1", "type": "command_execution", "command": "long-build --all", "aggregated_output": "ok", "exit_code": 0, "status": "completed"},
        })
        emit({"type": "item.completed", "item": {"id": "msg_1", "type": "agent_message", "text": "build done"}})
        emit({"type": "turn.completed", "usage": {"input_tokens": 20, "cached_input_tokens": 0, "output_tokens": 10}})
        return 0

    if scenario == "heavy_stderr":
        for i in range(4000):
            print(f"stderr-noise-line-{i:04d}-" + ("x" * 40), file=sys.stderr)
        sys.stderr.flush()
        emit({"type": "item.completed", "item": {"id": "msg_1", "type": "agent_message", "text": "survived stderr flood"}})
        emit({"type": "turn.completed", "usage": {"input_tokens": 10, "cached_input_tokens": 0, "output_tokens": 5}})
        return 0

    if scenario == "large_cjk_stdin":
        head = prompt[:30]
        tail = prompt[-30:]
        emit({
            "type": "item.completed",
            "item": {"id": "msg_1", "type": "agent_message", "text": f"BYTES={len(prompt.encode('utf-8'))} HEAD={head} TAIL={tail}"},
        })
        emit({"type": "turn.completed", "usage": {"input_tokens": 500, "cached_input_tokens": 0, "output_tokens": 20}})
        return 0

    print(f"Unknown scenario: {scenario}", file=sys.stderr, flush=True)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
