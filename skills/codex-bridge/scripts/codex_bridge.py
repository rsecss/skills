#!/usr/bin/env python3
"""Bidirectional bridge between AI coding agents and local Codex CLI / Desktop sessions.

Strictly uses official Codex CLI subcommands (`codex queue`, `codex exec`,
`codex exec resume`) for sending messages and performs read-only inspection on
`$CODEX_HOME` (`session_index.jsonl` and `sessions/**/rollout-*.jsonl`).
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import platform
import queue
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
ROLLOUT_ID_RE = re.compile(
    r"([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})\.jsonl$"
)
QUEUED_MSG_ID_RE = re.compile(
    r"Queued message\s+([0-9a-fA-F-]{36})\s+for thread\s+([0-9a-fA-F-]{36})",
    re.IGNORECASE,
)
PWSH_WRAPPER_RE = re.compile(
    r'^\s*(?:"[^"]*(?:pwsh|powershell)(?:\.exe)?"|\S*(?:pwsh|powershell)(?:\.exe)?)\s+'
    r'(?:-\w+\s+)*?-(?:Command|c)\s+(.*)$',
    re.IGNORECASE,
)

SENTINEL_PREFIX = "CODEX_BRIDGE_RESULT "
DEFAULT_MAX_RUNTIME_SEC = 3600.0
DEFAULT_IDLE_TIMEOUT_SEC = 900.0
DEFAULT_STALL_WARN_SEC = 300.0
DEFAULT_HEARTBEAT_INTERVAL_SEC = 60.0
PRESET_SANDBOX_MAP = {
    "review": "read-only",
    "edit": "workspace-write",
}
# Items known to have no external mutating side effects; any other item.type
# (including command_execution, file_change, mcp_tool_call, collab_tool_call,
# or unknown future types) is treated conservatively as side-effecting.
NON_MUTATING_ITEM_TYPES = frozenset({
    "agent_message",
    "reasoning",
    "todo_list",
    "web_search",
    "error",
})

# Keep the Windows Job Object handle alive for the lifetime of this process.
_JOB_HANDLE: Any = None


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _local_hms() -> str:
    return datetime.now().strftime("%H:%M:%S")


def _truncate_text(text: str, max_len: int) -> str:
    clean = " ".join(str(text).split())
    if len(clean) <= max_len:
        return clean
    return clean[: max(0, max_len - 3)] + "..."


def emit_heartbeat(msg: str) -> None:
    """Emit a single-line flushed heartbeat to stderr (capped at 200 chars)."""
    prefix = f"[codex-bridge {_local_hms()}] "
    budget = max(20, 200 - len(prefix))
    line = prefix + _truncate_text(msg, budget)
    try:
        sys.stderr.write(line + "\n")
        sys.stderr.flush()
    except Exception:
        pass


def bind_windows_job_object() -> bool:
    """Bind current process to a Windows Job Object with KILL_ON_JOB_CLOSE.

    Ensures spawned `codex.exe` and descendants terminate if this bridge process
    is killed (e.g. via `manage_task kill`), preventing orphan writer locks.
    """
    global _JOB_HANDLE
    if os.name != "nt":
        return False
    if _JOB_HANDLE is not None:
        return True
    try:
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
        JobObjectExtendedLimitInformation = 9

        class IO_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("ReadOperationCount", ctypes.c_uint64),
                ("WriteOperationCount", ctypes.c_uint64),
                ("OtherOperationCount", ctypes.c_uint64),
                ("ReadTransferCount", ctypes.c_uint64),
                ("WriteTransferCount", ctypes.c_uint64),
                ("OtherTransferCount", ctypes.c_uint64),
            ]

        class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_int64),
                ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
                ("IoInfo", IO_COUNTERS),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        kernel32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
        kernel32.SetInformationJobObject.restype = wintypes.BOOL
        kernel32.SetInformationJobObject.argtypes = [
            wintypes.HANDLE,
            ctypes.c_int,
            wintypes.LPVOID,
            wintypes.DWORD,
        ]
        kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
        kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

        job = kernel32.CreateJobObjectW(None, None)
        if not job:
            emit_heartbeat(f"warn job_object create failed err={ctypes.get_last_error()}")
            return False

        info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not kernel32.SetInformationJobObject(
            job,
            JobObjectExtendedLimitInformation,
            ctypes.byref(info),
            ctypes.sizeof(info),
        ):
            err = ctypes.get_last_error()
            kernel32.CloseHandle(job)
            emit_heartbeat(f"warn job_object setinfo failed err={err}")
            return False

        if not kernel32.AssignProcessToJobObject(job, kernel32.GetCurrentProcess()):
            err = ctypes.get_last_error()
            kernel32.CloseHandle(job)
            emit_heartbeat(f"warn job_object assign failed err={err}")
            return False

        _JOB_HANDLE = job
        return True
    except Exception as exc:
        emit_heartbeat(f"warn job_object unavailable: {exc}")
        return False


def configure_stdio_utf8() -> None:
    """Force UTF-8 on stdio streams so Windows PowerShell 5.1 never mangles CJK."""
    for stream_name in ("stdin", "stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def get_codex_home() -> Path:
    env_home = os.environ.get("CODEX_HOME")
    if env_home:
        return Path(env_home).expanduser()
    return Path.home() / ".codex"


def _windows_target_triple() -> tuple[str, str]:
    machine = platform.machine().lower()
    if machine in ("arm64", "aarch64"):
        return "aarch64-pc-windows-msvc", "@openai/codex-win32-arm64"
    return "x86_64-pc-windows-msvc", "@openai/codex-win32-x64"


def _resolve_npm_native_codex(shim_path: Path) -> list[str] | None:
    """Resolve an npm `codex.cmd`/`codex.ps1` shim directly to native `codex.exe` or `node codex.js`.

    Bypassing `.cmd` avoids cmd.exe OEM codepage corruption and `& | ^ %` quoting bugs on Windows.
    """
    base_dir = shim_path.parent
    triple, pkg_name = _windows_target_triple()
    pkg_rel = Path(*pkg_name.split("/"))
    candidates = [
        base_dir / "node_modules" / "@openai" / "codex" / "node_modules" / pkg_rel / "vendor" / triple / "bin" / "codex.exe",
        base_dir / "node_modules" / pkg_rel / "vendor" / triple / "bin" / "codex.exe",
        base_dir / "node_modules" / "@openai" / "codex" / "vendor" / triple / "bin" / "codex.exe",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return [str(candidate)]

    codex_js = base_dir / "node_modules" / "@openai" / "codex" / "bin" / "codex.js"
    if codex_js.is_file():
        local_node = base_dir / "node.exe"
        node_bin = str(local_node) if local_node.is_file() else shutil.which("node")
        if node_bin:
            return [node_bin, str(codex_js)]
    return None


def _find_appx_codex() -> str | None:
    """Dynamically locate Codex Desktop's bundled `codex.exe` without hardcoding version numbers."""
    if os.name != "nt":
        return None
    ps_script = (
        "$pkg = Get-AppxPackage *Codex* -ErrorAction SilentlyContinue | Select-Object -First 1; "
        "if ($pkg -and $pkg.InstallLocation) { "
        "  $exe = Join-Path $pkg.InstallLocation 'app\\resources\\codex.exe'; "
        "  if (Test-Path $exe) { Write-Output $exe } "
        "}"
    )
    try:
        proc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-Command", ps_script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
        )
        if proc.returncode == 0:
            for line in proc.stdout.splitlines():
                path = line.strip()
                if path and Path(path).is_file():
                    return path
    except Exception:
        pass
    return None


def locate_codex_binary(prefer: str = "auto", probe_all: bool = False) -> dict[str, Any]:
    """Resolve Codex CLI invocation command and metadata."""
    env_bin = os.environ.get("CODEX_BIN")
    if env_bin and Path(env_bin).is_file():
        return {
            "source": "env:CODEX_BIN",
            "cmd": [env_bin],
            "raw_path": env_bin,
        }

    path_hit: dict[str, Any] | None = None
    which_codex = shutil.which("codex")
    if which_codex:
        shim = Path(which_codex)
        if os.name == "nt" and shim.suffix.lower() in (".cmd", ".bat", ".ps1", ""):
            native = _resolve_npm_native_codex(shim)
            if native:
                path_hit = {
                    "source": "path:native",
                    "cmd": native,
                    "raw_path": str(shim),
                }
        if path_hit is None:
            path_hit = {
                "source": "path",
                "cmd": [str(shim)],
                "raw_path": str(shim),
            }

    need_appx = probe_all or prefer == "appx" or path_hit is None
    appx_exe = _find_appx_codex() if need_appx else None
    appx_hit = (
        {
            "source": "appx:desktop",
            "cmd": [appx_exe],
            "raw_path": appx_exe,
        }
        if appx_exe
        else None
    )

    chosen: dict[str, Any] | None = None
    if prefer == "appx":
        chosen = appx_hit or path_hit
    elif prefer == "path":
        chosen = path_hit or appx_hit
    else:
        chosen = path_hit or appx_hit

    if not chosen:
        raise RuntimeError(
            "Codex CLI not found in PATH or WindowsApps Codex Desktop package. "
            "Install @openai/codex or Codex Desktop, or set CODEX_BIN."
        )

    version = ""
    if probe_all:
        try:
            proc = subprocess.run(
                [*chosen["cmd"], "--version"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
            )
            if proc.returncode == 0:
                version = proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else ""
        except Exception:
            pass

    return {
        "source": chosen["source"],
        "cmd": chosen["cmd"],
        "raw_path": chosen["raw_path"],
        "version": version,
        "path_available": path_hit is not None,
        "appx_available": appx_hit is not None,
        "appx_path": appx_exe,
    }


def detect_runtime_consumers(codex_cmd: list[str]) -> dict[str, Any]:
    """Detect whether Codex Desktop GUI or local app-server daemon is running."""
    desktop_procs: list[dict[str, Any]] = []
    if os.name == "nt":
        ps_script = (
            "Get-Process -ErrorAction SilentlyContinue | Where-Object { "
            "  $p = $_.Path; "
            "  $isDaemon = ($p -and ($p -like '*app-server-daemon*' -or $p -like '*node_modules*@openai*')); "
            "  (-not $isDaemon) -and ( "
            "    ($p -and $p -like '*OpenAI.Codex*') -or "
            "    ($_.ProcessName -ceq 'Codex' -and $_.MainWindowTitle) "
            "  ) "
            "} | ForEach-Object { "
            "  [PSCustomObject]@{ name=$_.ProcessName; pid=$_.Id; title=$_.MainWindowTitle; path=$_.Path } "
            "} | ConvertTo-Json -Compress"
        )
        try:
            proc = subprocess.run(
                ["powershell.exe", "-NoProfile", "-Command", ps_script],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
            )
            raw = proc.stdout.strip()
            if proc.returncode == 0 and raw:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    desktop_procs = [parsed]
                elif isinstance(parsed, list):
                    desktop_procs = parsed
        except Exception:
            pass

    daemon_running = False
    daemon_info: dict[str, Any] | None = None
    try:
        proc = subprocess.run(
            [*codex_cmd, "app-server", "daemon", "version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=8,
        )
        if proc.returncode == 0:
            for line in reversed(proc.stdout.splitlines()):
                line = line.strip()
                if line.startswith("{") and line.endswith("}"):
                    info = json.loads(line)
                    daemon_info = info
                    daemon_running = info.get("status") == "running"
                    break
    except Exception:
        pass

    return {
        "desktop_running": len(desktop_procs) > 0,
        "desktop_processes": desktop_procs,
        "daemon_running": daemon_running,
        "daemon_info": daemon_info,
    }


def _extract_content_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    parts: list[str] = []
    for chunk in content:
        if isinstance(chunk, dict):
            text = chunk.get("text")
            if isinstance(text, str) and text:
                parts.append(text)
    return "\n".join(parts)


def _is_subagent_meta(meta: dict[str, Any]) -> bool:
    return bool(
        meta.get("parent_thread_id")
        or (meta.get("thread_source") not in (None, "", "user"))
        or (isinstance(meta.get("source"), dict) and "subagent" in meta["source"])
    )


def _extract_session_meta(obj: dict[str, Any]) -> dict[str, Any] | None:
    if obj.get("type") != "session_meta":
        return None
    payload = obj.get("payload")
    if not isinstance(payload, dict):
        return None
    return {
        "session_id": payload.get("id") or payload.get("session_id"),
        "cwd": payload.get("cwd"),
        "originator": payload.get("originator"),
        "source": payload.get("source"),
        "thread_source": payload.get("thread_source"),
        "parent_thread_id": payload.get("parent_thread_id"),
        "cli_version": payload.get("cli_version"),
        "created_at": payload.get("timestamp") or obj.get("timestamp"),
    }


def _peek_rollout_meta(rollout_path: Path, max_lines: int = 20) -> dict[str, Any] | None:
    """Fast header-only read of session_meta so cwd/subagent filters skip non-matching rollouts."""
    try:
        with rollout_path.open("r", encoding="utf-8", errors="replace") as fh:
            for idx, raw_line in enumerate(fh):
                if idx >= max_lines:
                    break
                raw_line = raw_line.strip()
                if not raw_line:
                    continue
                try:
                    obj = json.loads(raw_line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(obj, dict):
                    continue
                meta = _extract_session_meta(obj)
                if meta is not None:
                    return {"meta": meta, "is_subagent": _is_subagent_meta(meta)}
    except OSError:
        return None
    return None


def parse_rollout_file(rollout_path: Path) -> dict[str, Any]:
    """Read-only summary and turn history extraction from a rollout JSONL file."""
    meta: dict[str, Any] = {}
    turns: list[dict[str, Any]] = []
    turns_by_id: dict[str, dict[str, Any]] = {}
    last_turn_id: str | None = None
    last_status = "unknown"
    last_turn_trigger: str | None = None
    line_count = 0

    with rollout_path.open("r", encoding="utf-8", errors="replace") as fh:
        for raw_line in fh:
            line_count += 1
            raw_line = raw_line.strip()
            if not raw_line:
                continue
            try:
                obj = json.loads(raw_line)
            except json.JSONDecodeError:
                continue

            rec_type = obj.get("type")
            payload = obj.get("payload")
            if not isinstance(payload, dict):
                continue

            if rec_type == "session_meta" and not meta:
                extracted = _extract_session_meta(obj)
                if extracted is not None:
                    meta = extracted
            elif rec_type == "event_msg":
                ev_type = payload.get("type")
                turn_id = payload.get("turn_id")
                if ev_type == "task_started":
                    attr = payload.get("turn_attribution") or {}
                    trigger = attr.get("turn_trigger") if isinstance(attr, dict) else None
                    tid = turn_id or (attr.get("turn_id") if isinstance(attr, dict) else None)
                    if tid:
                        last_turn_id = tid
                        last_turn_trigger = trigger
                        last_status = "in_progress"
                        turn = turns_by_id.get(tid)
                        if turn is None:
                            turn = {
                                "turn_id": tid,
                                "turn_trigger": trigger,
                                "started_at": obj.get("timestamp"),
                                "completed_at": None,
                                "status": "in_progress",
                                "user_messages": [],
                                "agent_message": None,
                                "duration_ms": None,
                            }
                            turns_by_id[tid] = turn
                            turns.append(turn)
                elif ev_type == "item_completed":
                    item = payload.get("item")
                    if not isinstance(item, dict):
                        continue
                    item_type = item.get("type")
                    tid = turn_id or last_turn_id
                    if tid and tid not in turns_by_id:
                        turn = {
                            "turn_id": tid,
                            "turn_trigger": last_turn_trigger,
                            "started_at": obj.get("timestamp"),
                            "completed_at": None,
                            "status": "in_progress",
                            "user_messages": [],
                            "agent_message": None,
                            "duration_ms": None,
                        }
                        turns_by_id[tid] = turn
                        turns.append(turn)
                    turn = turns_by_id.get(tid) if tid else None
                    if turn is not None:
                        if item_type == "UserMessage":
                            txt = _extract_content_text(item.get("content")).strip()
                            if txt:
                                turn["user_messages"].append(txt)
                        elif item_type == "AgentMessage":
                            phase = item.get("phase")
                            txt = _extract_content_text(item.get("content")).strip()
                            if txt and (phase == "final_answer" or not turn["agent_message"]):
                                turn["agent_message"] = txt
                elif ev_type == "task_complete":
                    tid = turn_id or last_turn_id
                    last_status = "task_complete"
                    if tid:
                        last_turn_id = tid
                    turn = turns_by_id.get(tid) if tid else (turns[-1] if turns else None)
                    if turn is not None:
                        turn["status"] = "task_complete"
                        turn["completed_at"] = obj.get("timestamp")
                        turn["duration_ms"] = payload.get("duration_ms")
                        last_msg = payload.get("last_agent_message")
                        if isinstance(last_msg, str) and last_msg.strip():
                            turn["agent_message"] = last_msg.strip()
                elif ev_type == "turn_aborted":
                    tid = turn_id or last_turn_id
                    last_status = "turn_aborted"
                    turn = turns_by_id.get(tid) if tid else (turns[-1] if turns else None)
                    if turn is not None:
                        turn["status"] = "turn_aborted"
                        turn["completed_at"] = obj.get("timestamp")
            elif rec_type == "response_item":
                if (
                    payload.get("type") == "message"
                    and payload.get("role") == "assistant"
                    and payload.get("phase") == "final_answer"
                ):
                    txt = _extract_content_text(payload.get("content")).strip()
                    if txt and turns and not turns[-1].get("agent_message"):
                        turns[-1]["agent_message"] = txt

    stat = rollout_path.stat()
    mtime_iso = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat().replace("+00:00", "Z")
    is_subagent = _is_subagent_meta(meta)

    return {
        "meta": meta,
        "rollout_path": str(rollout_path),
        "line_count": line_count,
        "mtime": mtime_iso,
        "is_subagent": is_subagent,
        "last_turn_id": last_turn_id,
        "last_turn_trigger": last_turn_trigger,
        "last_status": last_status,
        "turns": turns,
    }


def _read_session_index(codex_home: Path) -> dict[str, dict[str, Any]]:
    """Load session_index.jsonl deduplicated by session id (latest entry wins)."""
    index_path = codex_home / "session_index.jsonl"
    by_id: dict[str, dict[str, Any]] = {}
    if not index_path.is_file():
        return by_id
    with index_path.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            sid = rec.get("id")
            if isinstance(sid, str) and sid:
                prev = by_id.get(sid)
                if prev is None or str(rec.get("updated_at", "")) >= str(prev.get("updated_at", "")):
                    by_id[sid] = rec
    return by_id


def _scan_rollout_files(codex_home: Path) -> dict[str, Path]:
    sessions_dir = codex_home / "sessions"
    result: dict[str, Path] = {}
    if not sessions_dir.is_dir():
        return result
    for path in sessions_dir.rglob("rollout-*.jsonl"):
        m = ROLLOUT_ID_RE.search(path.name)
        if not m:
            continue
        sid = m.group(1).lower()
        prev = result.get(sid)
        if prev is None or path.stat().st_mtime > prev.stat().st_mtime:
            result[sid] = path
    return result


def find_rollout_for_session(codex_home: Path, session_id: str) -> Path | None:
    sessions_dir = codex_home / "sessions"
    if not sessions_dir.is_dir():
        return None
    target_lower = session_id.lower()
    matches = list(sessions_dir.rglob(f"rollout-*-{target_lower}.jsonl"))
    if not matches:
        matches = [
            p
            for p in sessions_dir.rglob("rollout-*.jsonl")
            if (m := ROLLOUT_ID_RE.search(p.name)) and m.group(1).lower() == target_lower
        ]
    if not matches:
        return None
    matches.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return matches[0]


def _normalize_cwd(raw_cwd: str) -> str:
    """Normalize a working directory path for cross-platform exact matching."""
    text = str(raw_cwd)
    if not text.strip() or "\x00" in text:
        raise RuntimeError("--cwd must be a non-empty valid directory path.")
    expanded = Path(text).expanduser()
    try:
        resolved = expanded.resolve(strict=False)
    except (OSError, RuntimeError, ValueError) as exc:
        raise RuntimeError(f"Invalid --cwd path {raw_cwd!r}: {exc}") from exc
    return os.path.normcase(os.path.normpath(str(resolved)))


def _try_normalize_session_cwd(raw_cwd: Any) -> str | None:
    if not isinstance(raw_cwd, str) or not raw_cwd.strip():
        return None
    try:
        return _normalize_cwd(raw_cwd)
    except RuntimeError:
        return None


def discover_sessions(
    codex_home: Path,
    limit: int = 15,
    query: str | None = None,
    cwd: str | None = None,
    include_subagents: bool = False,
) -> list[dict[str, Any]]:
    """Merge session_index.jsonl and rollout files into a ranked session list."""
    target_cwd = _normalize_cwd(cwd) if cwd is not None else None
    index_map = _read_session_index(codex_home)
    rollout_map = _scan_rollout_files(codex_home)

    all_ids = set(index_map.keys()) | set(rollout_map.keys())
    preliminary: list[tuple[str, str, dict[str, Any] | None, Path | None]] = []
    for sid in all_ids:
        idx = index_map.get(sid)
        rpath = rollout_map.get(sid.lower())
        sort_ts = ""
        if rpath and rpath.is_file():
            sort_ts = datetime.fromtimestamp(rpath.stat().st_mtime, tz=timezone.utc).isoformat().replace("+00:00", "Z")
        if idx and str(idx.get("updated_at", "")) > sort_ts:
            sort_ts = str(idx["updated_at"])
        preliminary.append((sort_ts, sid, idx, rpath))

    preliminary.sort(key=lambda item: item[0], reverse=True)

    # Cap full JSONL parsing when scanning large histories unless filtering by query or cwd
    scan_cap = len(preliminary) if (query or target_cwd is not None) else max(limit * 4, 60)
    results: list[dict[str, Any]] = []
    q_lower = query.lower().strip() if query else None

    for sort_ts, sid, idx, rpath in preliminary[:scan_cap]:
        thread_name = (idx.get("thread_name") if idx else None) or ""
        if q_lower:
            name_hit = q_lower in thread_name.lower() or q_lower in sid.lower()
        else:
            name_hit = True

        has_rollout = bool(rpath and rpath.is_file())
        if target_cwd is not None:
            if not has_rollout:
                continue
            assert rpath is not None
            peek = _peek_rollout_meta(rpath)
            if peek is not None:
                if peek["is_subagent"] and not include_subagents:
                    continue
                if _try_normalize_session_cwd(peek["meta"].get("cwd")) != target_cwd:
                    continue

        parsed = parse_rollout_file(rpath) if (has_rollout and rpath is not None) else None
        if parsed and parsed["is_subagent"] and not include_subagents:
            continue
        if not parsed and thread_name.lower() == "guardian review" and not include_subagents:
            continue

        session_cwd = parsed["meta"].get("cwd") if parsed else None
        if target_cwd is not None and _try_normalize_session_cwd(session_cwd) != target_cwd:
            continue

        turns = parsed["turns"] if parsed else []
        last_user = ""
        last_agent = ""
        if turns:
            if turns[-1]["user_messages"]:
                last_user = turns[-1]["user_messages"][-1]
            if turns[-1]["agent_message"]:
                last_agent = turns[-1]["agent_message"]

        if q_lower and not name_hit:
            cwd_str = str((parsed["meta"].get("cwd") if parsed else "") or "")
            haystack = f"{cwd_str}\n{last_user}\n{last_agent}".lower()
            if q_lower not in haystack:
                continue

        results.append(
            {
                "session_id": sid,
                "thread_name": thread_name or "(headless / unnamed)",
                "updated_at": sort_ts,
                "in_session_index": idx is not None,
                "rollout_path": str(rpath) if rpath else None,
                "cwd": parsed["meta"].get("cwd") if parsed else None,
                "thread_source": parsed["meta"].get("thread_source") if parsed else None,
                "is_subagent": parsed["is_subagent"] if parsed else False,
                "last_status": parsed["last_status"] if parsed else "no_rollout",
                "last_turn_id": parsed["last_turn_id"] if parsed else None,
                "last_turn_trigger": parsed["last_turn_trigger"] if parsed else None,
                "line_count": parsed["line_count"] if parsed else 0,
                "turn_count": len(turns),
                "last_user_preview": last_user[:120],
                "last_agent_preview": last_agent[:120],
            }
        )
        if len(results) >= limit:
            break

    return results


def resolve_thread(
    codex_home: Path,
    thread_spec: str,
    allow_aborted: bool = False,
    cwd: str | None = None,
) -> dict[str, Any]:
    """Resolve a thread selector: UUID, 'latest', exact thread_name, or keyword."""
    spec = thread_spec.strip()
    target_cwd = _normalize_cwd(cwd) if cwd is not None else None
    if UUID_RE.match(spec):
        spec_lower = spec.lower()
        index_map = _read_session_index(codex_home)
        idx = index_map.get(spec) or index_map.get(spec_lower)
        if idx is None:
            for k, v in index_map.items():
                if k.lower() == spec_lower:
                    idx = v
                    break
        rpath = find_rollout_for_session(codex_home, spec)
        parsed = parse_rollout_file(rpath) if rpath else None
        if target_cwd is not None:
            session_cwd = parsed["meta"].get("cwd") if parsed else None
            if _try_normalize_session_cwd(session_cwd) != target_cwd:
                raise RuntimeError(
                    f"Session {spec} does not match --cwd {cwd!r} "
                    f"(session cwd: {session_cwd or 'unknown'})."
                )
        canonical_id = (
            (parsed["meta"].get("session_id") if parsed else None)
            or (idx.get("id") if idx else None)
            or spec_lower
        )
        return {
            "session_id": canonical_id,
            "thread_name": (idx.get("thread_name") if idx else None) or "(headless / unnamed)",
            "rollout_path": str(rpath) if rpath else None,
            "parsed": parsed,
        }

    if spec.lower() in ("latest", "last", "recent"):
        sessions = discover_sessions(codex_home, limit=20, cwd=cwd, include_subagents=False)
        for sess in sessions:
            if not allow_aborted and sess["last_status"] == "turn_aborted":
                continue
            rpath = Path(sess["rollout_path"]) if sess["rollout_path"] else None
            return {
                "session_id": sess["session_id"],
                "thread_name": sess["thread_name"],
                "rollout_path": sess["rollout_path"],
                "parsed": parse_rollout_file(rpath) if rpath and rpath.is_file() else None,
            }
        cwd_hint = f" for cwd {cwd!r}" if cwd else ""
        raise RuntimeError(
            f"No eligible recent user session found{cwd_hint} (try --allow-aborted or pass an explicit UUID)."
        )

    matches = discover_sessions(codex_home, limit=15, query=spec, cwd=cwd, include_subagents=False)
    if not matches:
        cwd_hint = f" for cwd {cwd!r}" if cwd else ""
        raise RuntimeError(f"No session matched selector: {spec!r}{cwd_hint}")

    exact = [m for m in matches if m["thread_name"].lower() == spec.lower()]
    pool = exact if exact else matches
    if not allow_aborted:
        non_aborted = [m for m in pool if m["last_status"] != "turn_aborted"]
        if non_aborted:
            pool = non_aborted

    chosen = pool[0]
    rpath = Path(chosen["rollout_path"]) if chosen["rollout_path"] else None
    return {
        "session_id": chosen["session_id"],
        "thread_name": chosen["thread_name"],
        "rollout_path": chosen["rollout_path"],
        "parsed": parse_rollout_file(rpath) if rpath and rpath.is_file() else None,
        "ambiguous_candidates": [
            {"session_id": m["session_id"], "thread_name": m["thread_name"], "updated_at": m["updated_at"]}
            for m in pool[:5]
        ]
        if len(pool) > 1
        else [],
    }


def wait_for_rollout_turn(
    rollout_path: Path,
    after_line: int,
    previous_turn_id: str | None,
    timeout_sec: float = 180.0,
    poll_interval_sec: float = 1.0,
) -> dict[str, Any]:
    """Poll newly appended rollout JSONL lines until a new turn completes or aborts."""
    deadline = time.monotonic() + timeout_sec
    latest_agent_fallback: str | None = None
    observed_turn_id: str | None = None
    observed_trigger: str | None = None

    while True:
        if rollout_path.is_file():
            with rollout_path.open("r", encoding="utf-8", errors="replace") as fh:
                all_lines = fh.readlines()
            new_lines = all_lines[after_line:] if len(all_lines) > after_line else []

            latest_agent_fallback = None
            observed_turn_id = None
            observed_trigger = None

            for raw_line in new_lines:
                raw_line = raw_line.strip()
                if not raw_line:
                    continue
                try:
                    obj = json.loads(raw_line)
                except json.JSONDecodeError:
                    continue

                rec_type = obj.get("type")
                payload = obj.get("payload")
                if not isinstance(payload, dict):
                    continue

                if rec_type == "event_msg":
                    ev_type = payload.get("type")
                    tid = payload.get("turn_id")
                    if ev_type == "task_started":
                        attr = payload.get("turn_attribution") or {}
                        t = tid or (attr.get("turn_id") if isinstance(attr, dict) else None)
                        if t and t != previous_turn_id:
                            observed_turn_id = t
                            observed_trigger = attr.get("turn_trigger") if isinstance(attr, dict) else None
                    elif ev_type == "item_completed":
                        item = payload.get("item")
                        if isinstance(item, dict) and item.get("type") == "AgentMessage":
                            txt = _extract_content_text(item.get("content")).strip()
                            if txt and (item.get("phase") == "final_answer" or not latest_agent_fallback):
                                latest_agent_fallback = txt
                    elif ev_type == "task_complete":
                        if tid and tid == previous_turn_id:
                            continue
                        last_msg = payload.get("last_agent_message")
                        reply = (
                            last_msg.strip()
                            if isinstance(last_msg, str) and last_msg.strip()
                            else (latest_agent_fallback or "")
                        )
                        return {
                            "status": "completed",
                            "turn_id": tid or observed_turn_id,
                            "turn_trigger": observed_trigger,
                            "reply": reply,
                            "duration_ms": payload.get("duration_ms"),
                            "lines_before": after_line,
                            "lines_after": len(all_lines),
                        }
                    elif ev_type == "turn_aborted":
                        if tid and tid == previous_turn_id:
                            continue
                        return {
                            "status": "turn_aborted",
                            "turn_id": tid or observed_turn_id,
                            "turn_trigger": observed_trigger,
                            "reply": latest_agent_fallback or "",
                            "lines_before": after_line,
                            "lines_after": len(all_lines),
                        }
                elif rec_type == "response_item":
                    if (
                        payload.get("type") == "message"
                        and payload.get("role") == "assistant"
                        and payload.get("phase") == "final_answer"
                    ):
                        txt = _extract_content_text(payload.get("content")).strip()
                        if txt and not latest_agent_fallback:
                            latest_agent_fallback = txt

        if time.monotonic() >= deadline:
            current_lines = 0
            if rollout_path.is_file():
                with rollout_path.open("r", encoding="utf-8", errors="replace") as fh:
                    current_lines = sum(1 for _ in fh)
            return {
                "status": "timeout",
                "turn_id": observed_turn_id,
                "turn_trigger": observed_trigger,
                "reply": latest_agent_fallback or "",
                "lines_before": after_line,
                "lines_after": current_lines,
            }
        time.sleep(poll_interval_sec)


def _read_message_arg(args: argparse.Namespace) -> str:
    if getattr(args, "message_file", None):
        msg_path = Path(args.message_file).expanduser()
        if not msg_path.is_file():
            raise RuntimeError(f"Message file not found: {msg_path}")
        content = msg_path.read_text(encoding="utf-8")
        if not content.strip():
            raise RuntimeError(f"Message file is empty: {msg_path}")
        return content
    if getattr(args, "stdin", False):
        content = sys.stdin.read()
        if not content.strip():
            raise RuntimeError("Message from stdin must not be empty.")
        return content
    if getattr(args, "message", None) is not None:
        content = args.message
        if not content.strip():
            raise RuntimeError("Message must not be empty.")
        return content
    raise RuntimeError("Provide one of --message, --message-file, or --stdin.")


def _resolve_effective_sandbox(preset: str | None, sandbox: str | None) -> str | None:
    if preset:
        mapped = PRESET_SANDBOX_MAP.get(preset)
        if not mapped:
            raise RuntimeError(f"Unsupported --preset value: {preset!r}")
        if sandbox and sandbox != mapped:
            raise RuntimeError(
                f"Conflicting --preset {preset!r} (maps to {mapped!r}) and --sandbox {sandbox!r}."
            )
        return mapped
    return sandbox


def _ensure_queue_sandbox_safe(
    sandbox: str | None, preset: str | None, route_reason: str
) -> None:
    if sandbox is None:
        return
    flag_desc = (
        f"--preset {preset!r} (sandbox {sandbox!r})"
        if preset
        else f"--sandbox {sandbox!r}"
    )
    raise RuntimeError(
        f"Cannot enforce {flag_desc} when routing via `codex queue` ({route_reason}): "
        "`codex queue` inherits the active consumer session's sandbox and cannot override it. "
        "Omit --preset/--sandbox to accept the active session's permissions, or use "
        "`--mode exec` on an unlocked session (or `start --preset review` for a fresh read-only thread)."
    )


def _resolve_max_runtime(args: argparse.Namespace) -> float:
    legacy_timeout = getattr(args, "timeout", None)
    if legacy_timeout is not None:
        val = float(legacy_timeout)
    else:
        val = float(getattr(args, "max_runtime", DEFAULT_MAX_RUNTIME_SEC))
    if val <= 0:
        raise RuntimeError("--max-runtime / --timeout must be > 0.")
    return val


def _resolve_result_file(raw_path: str | None) -> Path:
    if raw_path:
        path = Path(raw_path).expanduser().resolve()
    else:
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        path = Path(tempfile.gettempdir()) / "codex-bridge" / f"{ts}-{os.getpid()}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    # Fail fast if the result directory is not writable.
    probe = path.with_name(f".{path.name}.probe.{os.getpid()}")
    try:
        probe.write_text("", encoding="utf-8")
    finally:
        try:
            probe.unlink(missing_ok=True)
        except Exception:
            pass
    return path


def _write_result_atomic(result_path: Path, payload: dict[str, Any]) -> None:
    result_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = result_path.with_name(f".{result_path.name}.tmp.{os.getpid()}")
    data = json.dumps(payload, ensure_ascii=False, indent=2)
    with tmp_path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp_path, result_path)


def _attach_decision_fields(payload: dict[str, Any]) -> dict[str, Any]:
    status = str(payload.get("status") or "error")
    summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    has_side_effects = bool(
        summary.get("commands")
        or summary.get("changed_files")
        or summary.get("tool_calls")
        or summary.get("in_flight_at_exit")
    )

    if status == "completed":
        do_not_resend = False
        can_auto_retry = False
        recommended_action = "continue"
    elif status in ("turn_failed", "stream_error", "incomplete_stream"):
        do_not_resend = False
        if has_side_effects:
            can_auto_retry = False
            recommended_action = "ask_user"
        else:
            can_auto_retry = True
            recommended_action = "retry_once"
    elif status in ("queued", "queued_pending", "queued_no_consumer", "queued_no_rollout"):
        do_not_resend = True
        can_auto_retry = False
        recommended_action = "wait_queue"
    elif status == "queue_uncertain":
        do_not_resend = True
        can_auto_retry = False
        recommended_action = "ask_user"
    elif status == "active_writer_lock":
        do_not_resend = False
        can_auto_retry = False
        recommended_action = "switch_to_auto"
    else:
        do_not_resend = False
        can_auto_retry = False
        recommended_action = "ask_user"

    payload["side_effects_observed"] = has_side_effects
    payload["do_not_resend"] = do_not_resend
    payload["can_auto_retry"] = can_auto_retry
    payload["recommended_action"] = recommended_action
    return payload


def _exit_code_for_status(status: str) -> int:
    if status in ("completed", "queued"):
        return 0
    if status in ("stalled", "timeout"):
        return 3
    if status == "error":
        return 1
    return 2


def _emit_turn_output(payload: dict[str, Any], result_path: Path, as_json: bool) -> int:
    _attach_decision_fields(payload)
    payload["job_object"] = bool(payload.get("job_object", False))
    payload["result_file"] = str(result_path)
    _write_result_atomic(result_path, payload)

    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2), flush=True)
    else:
        sentinel = {
            "status": payload.get("status"),
            "recommended_action": payload.get("recommended_action"),
            "do_not_resend": payload.get("do_not_resend"),
            "can_auto_retry": payload.get("can_auto_retry"),
            "side_effects_observed": payload.get("side_effects_observed"),
            "job_object": payload["job_object"],
            "session_id": payload.get("session_id"),
            "result_file": str(result_path),
            "reply_preview": _truncate_text(payload.get("reply") or "", 300),
        }
        print(
            SENTINEL_PREFIX + json.dumps(sentinel, ensure_ascii=False, separators=(",", ":")),
            flush=True,
        )
    return _exit_code_for_status(str(payload.get("status") or "error"))


def _terminate_process(proc: subprocess.Popen[str]) -> None:
    if proc.poll() is not None:
        return
    if os.name != "nt" and hasattr(os, "killpg"):
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except Exception:
            try:
                proc.terminate()
            except Exception:
                pass
        try:
            proc.wait(timeout=5.0)
            return
        except subprocess.TimeoutExpired:
            pass
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        try:
            proc.wait(timeout=5.0)
        except Exception:
            pass
        return

    try:
        proc.terminate()
    except Exception:
        pass
    try:
        proc.wait(timeout=5.0)
        return
    except subprocess.TimeoutExpired:
        pass
    try:
        proc.kill()
    except Exception:
        pass
    try:
        proc.wait(timeout=5.0)
    except Exception:
        pass


def _clean_command_preview(cmd_text: str) -> str:
    """Strip Windows pwsh/powershell -Command wrapper so heartbeats show the inner command."""
    s = " ".join(str(cmd_text).split())
    m = PWSH_WRAPPER_RE.match(s)
    if m:
        inner = m.group(1).strip()
        if len(inner) >= 2 and inner[0] == inner[-1] and inner[0] in ('"', "'"):
            inner = inner[1:-1].strip()
        if inner:
            s = inner
    return _truncate_text(s, 80)


def _format_item_label(item: dict[str, Any]) -> str:
    itype = str(item.get("type") or "item")
    if itype == "command_execution":
        cmd_text = _clean_command_preview(str(item.get("command") or ""))
        return f'command_execution "{cmd_text}"'
    if itype == "mcp_tool_call":
        srv = str(item.get("server") or "")
        tool = str(item.get("tool") or "")
        return f"mcp_tool_call {srv}.{tool}".strip(".")
    if itype == "web_search":
        q = _truncate_text(str(item.get("query") or ""), 60)
        return f'web_search "{q}"'
    if itype == "collab_tool_call":
        return f"collab_tool_call {item.get('tool') or ''}".strip()
    return itype


def _run_codex_exec_stream(
    cmd: list[str],
    message: str,
    cwd: str | None,
    mode_label: str,
    initial_session_id: str | None,
    max_runtime_sec: float,
    idle_timeout_sec: float,
    stall_warn_sec: float,
    heartbeat_interval_sec: float,
    sandbox_label: str | None = None,
) -> dict[str, Any]:
    """Run `codex exec` / `codex exec resume` with 3-thread streaming, heartbeats, and bounded timeouts."""
    job_bound = bind_windows_job_object()

    start_desc = f"start mode={mode_label} job_object={'true' if job_bound else 'false'}"
    if cwd:
        start_desc += f" cwd={cwd}"
    if sandbox_label:
        start_desc += f" sandbox={sandbox_label}"
    if initial_session_id:
        start_desc += f" session_id={initial_session_id}"
    emit_heartbeat(start_desc)

    popen_kwargs: dict[str, Any] = {}
    if os.name != "nt":
        popen_kwargs["start_new_session"] = True

    proc = subprocess.Popen(
        cmd,
        cwd=cwd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        **popen_kwargs,
    )

    stdout_q: queue.Queue[tuple[str, str | None]] = queue.Queue()
    stderr_chunks: list[str] = []
    stderr_lock = threading.Lock()
    stderr_total_chars = 0
    STDERR_BUF_LIMIT = 16384

    def _feed_stdin() -> None:
        try:
            assert proc.stdin is not None
            proc.stdin.write(message)
            proc.stdin.flush()
        except Exception:
            pass
        finally:
            try:
                if proc.stdin is not None:
                    proc.stdin.close()
            except Exception:
                pass

    def _drain_stderr() -> None:
        nonlocal stderr_total_chars
        assert proc.stderr is not None
        try:
            for line in proc.stderr:
                with stderr_lock:
                    stderr_chunks.append(line)
                    stderr_total_chars += len(line)
                    while stderr_total_chars > STDERR_BUF_LIMIT and len(stderr_chunks) > 1:
                        dropped = stderr_chunks.pop(0)
                        stderr_total_chars -= len(dropped)
        except Exception:
            pass

    def _read_stdout() -> None:
        assert proc.stdout is not None
        try:
            for line in proc.stdout:
                stdout_q.put(("line", line))
        except Exception:
            pass
        finally:
            stdout_q.put(("eof", None))

    t_in = threading.Thread(target=_feed_stdin, name="codex-stdin", daemon=True)
    t_err = threading.Thread(target=_drain_stderr, name="codex-stderr", daemon=True)
    t_out = threading.Thread(target=_read_stdout, name="codex-stdout", daemon=True)
    t_in.start()
    t_err.start()
    t_out.start()

    started_mono = time.monotonic()
    last_event_mono = started_mono
    last_event_at = _utc_now_iso()
    last_tick_mono = started_mono

    session_id = initial_session_id
    in_flight: dict[str, dict[str, Any]] = {}
    commands: list[dict[str, Any]] = []
    changed_files: list[dict[str, Any]] = []
    tool_calls: list[dict[str, Any]] = []
    item_errors: list[str] = []
    reply_parts: list[str] = []
    non_json_lines: list[str] = []
    stream_errors: list[str] = []
    usage: dict[str, Any] | None = None
    terminal_event: str | None = None
    terminal_error: str | None = None
    timed_out_status: str | None = None

    eof_seen = False
    while not eof_seen:
        now = time.monotonic()
        elapsed = now - started_mono
        idle = now - last_event_mono

        if max_runtime_sec > 0 and elapsed >= max_runtime_sec:
            timed_out_status = "timeout"
            emit_heartbeat(f"timeout max_runtime={int(max_runtime_sec)}s elapsed={int(elapsed)}s")
            _terminate_process(proc)
            break

        if idle_timeout_sec > 0 and not in_flight and idle >= idle_timeout_sec:
            timed_out_status = "stalled"
            emit_heartbeat(f"stalled idle_timeout={int(idle_timeout_sec)}s idle={int(idle)}s")
            _terminate_process(proc)
            break

        if heartbeat_interval_sec > 0 and (now - last_tick_mono) >= heartbeat_interval_sec:
            last_tick_mono = now
            verdict = "healthy" if (in_flight or idle < stall_warn_sec) else "suspected_stalled"
            if in_flight:
                first_item = next(iter(in_flight.values()))
                in_flight_age = int(now - first_item["started_mono"])
                in_flight_desc = f"{first_item['label']} ({in_flight_age}s)"
                if len(in_flight) > 1:
                    in_flight_desc += f" +{len(in_flight) - 1}"
            else:
                in_flight_desc = "none"
            emit_heartbeat(
                f"tick verdict={verdict} elapsed={int(elapsed)}s idle={int(idle)}s in_flight={in_flight_desc}"
            )

        wait_slice = 0.5
        if heartbeat_interval_sec > 0:
            wait_slice = min(wait_slice, max(0.05, heartbeat_interval_sec - (now - last_tick_mono)))

        try:
            kind, raw_line = stdout_q.get(timeout=wait_slice)
        except queue.Empty:
            continue

        if kind == "eof":
            eof_seen = True
            break

        assert raw_line is not None
        stripped = raw_line.strip()
        if not stripped:
            continue
        if not stripped.startswith("{"):
            if len(non_json_lines) < 50:
                non_json_lines.append(stripped)
            continue

        try:
            ev = json.loads(stripped)
        except json.JSONDecodeError:
            if len(non_json_lines) < 50:
                non_json_lines.append(stripped)
            continue

        last_event_mono = time.monotonic()
        last_event_at = _utc_now_iso()
        ev_type = ev.get("type")

        if ev_type == "thread.started":
            tid = ev.get("thread_id")
            if isinstance(tid, str) and tid:
                session_id = tid
                emit_heartbeat(f"thread.started session_id={session_id}")
        elif ev_type == "turn.started":
            emit_heartbeat("turn.started")
        elif ev_type == "item.started":
            item = ev.get("item")
            if isinstance(item, dict):
                item_id = str(item.get("id") or f"anon-{len(in_flight)}")
                label = _format_item_label(item)
                in_flight[item_id] = {
                    "type": str(item.get("type") or ""),
                    "label": label,
                    "started_mono": last_event_mono,
                }
                emit_heartbeat(f"item.started {label}")
        elif ev_type == "item.updated":
            item = ev.get("item")
            if isinstance(item, dict):
                item_id = str(item.get("id") or "")
                if item_id and item_id not in in_flight:
                    in_flight[item_id] = {
                        "type": str(item.get("type") or ""),
                        "label": _format_item_label(item),
                        "started_mono": last_event_mono,
                    }
        elif ev_type == "item.completed":
            item = ev.get("item")
            if isinstance(item, dict):
                item_id = str(item.get("id") or "")
                started_entry = in_flight.pop(item_id, None) if item_id else None
                item_dur = int(last_event_mono - started_entry["started_mono"]) if started_entry else None
                itype = item.get("type")
                if itype == "agent_message" and isinstance(item.get("text"), str):
                    reply_parts.append(item["text"])
                    emit_heartbeat(f"item.completed agent_message chars={len(item['text'])}")
                elif itype == "command_execution":
                    cmd_str = str(item.get("command") or "")
                    exit_code = item.get("exit_code")
                    c_status = item.get("status")
                    commands.append(
                        {
                            "command": _truncate_text(cmd_str, 160),
                            "exit_code": exit_code,
                            "status": c_status,
                        }
                    )
                    dur_s = f" ({item_dur}s)" if item_dur is not None else ""
                    emit_heartbeat(
                        f"item.completed command_execution exit={exit_code} status={c_status}{dur_s}"
                    )
                elif itype == "file_change":
                    changes = item.get("changes") or []
                    f_status = item.get("status")
                    descs: list[str] = []
                    for ch in changes:
                        if isinstance(ch, dict):
                            p = str(ch.get("path") or "")
                            k = str(ch.get("kind") or "")
                            changed_files.append({"path": p, "kind": k, "status": f_status})
                            if len(descs) < 3:
                                descs.append(f"{k} {p}".strip())
                    more = f" (+{len(changes) - 3})" if len(changes) > 3 else ""
                    emit_heartbeat(
                        f"item.completed file_change {'; '.join(descs)}{more} status={f_status}"
                    )
                elif itype == "error" and isinstance(item.get("message"), str):
                    item_errors.append(item["message"])
                    emit_heartbeat(f"item.error {item['message']}")
                elif itype in ("mcp_tool_call", "collab_tool_call"):
                    tool_calls.append(
                        {
                            "type": itype,
                            "label": _format_item_label(item),
                            "status": item.get("status"),
                        }
                    )
                    emit_heartbeat(f"item.completed {_format_item_label(item)}")
                elif itype == "web_search":
                    emit_heartbeat(f"item.completed {_format_item_label(item)}")
                elif itype not in NON_MUTATING_ITEM_TYPES:
                    # Fail-closed: unknown or missing item types are recorded as potential side effects.
                    tool_calls.append(
                        {
                            "type": str(itype or "unknown"),
                            "label": _format_item_label(item),
                            "status": item.get("status"),
                        }
                    )
                    emit_heartbeat(f"item.completed {_format_item_label(item)}")
        elif ev_type == "turn.completed":
            terminal_event = "turn.completed"
            terminal_error = None
            if isinstance(ev.get("usage"), dict):
                usage = ev["usage"]
            u = usage or {}
            emit_heartbeat(
                f"turn.completed in={u.get('input_tokens', 0)} "
                f"cached={u.get('cached_input_tokens', 0)} out={u.get('output_tokens', 0)}"
            )
        elif ev_type == "turn.failed":
            terminal_event = "turn.failed"
            err_obj = ev.get("error")
            if isinstance(err_obj, dict) and isinstance(err_obj.get("message"), str):
                terminal_error = err_obj["message"]
            else:
                terminal_error = str(err_obj or "turn.failed")
            emit_heartbeat(f"turn.failed {terminal_error}")
        elif ev_type == "error":
            msg = ev.get("message")
            err_str = msg if isinstance(msg, str) else str(ev)
            stream_errors.append(err_str)
            if terminal_event is None:
                terminal_error = err_str
            emit_heartbeat(f"stream.error {err_str}")

    if timed_out_status is None:
        try:
            proc.wait(timeout=15.0)
        except subprocess.TimeoutExpired:
            _terminate_process(proc)

    t_in.join(timeout=2.0)
    t_err.join(timeout=2.0)
    t_out.join(timeout=2.0)
    for pipe in (proc.stdin, proc.stdout, proc.stderr):
        if pipe is not None:
            try:
                pipe.close()
            except Exception:
                pass

    with stderr_lock:
        stderr_full = "".join(stderr_chunks)
    stderr_tail = stderr_full[-2048:].strip()
    combined_diag = "\n".join(non_json_lines) + "\n" + stderr_full
    elapsed_sec = round(time.monotonic() - started_mono, 2)
    returncode = proc.returncode if proc.returncode is not None else -1

    if "already has an active writer" in combined_diag.lower():
        status = "active_writer_lock"
    elif timed_out_status is not None:
        status = timed_out_status
    elif terminal_event == "turn.completed" and returncode == 0:
        status = "completed"
    elif terminal_event == "turn.failed":
        status = "turn_failed"
    elif stream_errors and terminal_event != "turn.completed":
        status = "stream_error"
        terminal_event = terminal_event or "error"
    else:
        status = "incomplete_stream"

    return {
        "status": status,
        "terminal_event": terminal_event,
        "terminal_error": terminal_error,
        "session_id": session_id,
        "reply": "\n".join(reply_parts).strip(),
        "usage": usage,
        "elapsed_sec": elapsed_sec,
        "last_event_at": last_event_at,
        "summary": {
            "commands": commands,
            "changed_files": changed_files,
            "tool_calls": tool_calls,
            "item_errors": item_errors,
            "stream_errors": stream_errors,
            "in_flight_at_exit": [v["label"] for v in in_flight.values()],
        },
        "job_object": job_bound,
        "returncode": returncode,
        "stderr_tail": stderr_tail,
    }


def _send_via_queue(
    codex_cmd: list[str],
    session_id: str,
    message: str,
    resume_flag: bool,
    rollout_path: Path | None,
    lines_before: int,
    prev_turn_id: str | None,
    consumers: dict[str, Any],
    wait: bool,
    timeout_sec: float,
    poll_interval_sec: float,
) -> dict[str, Any]:
    job_bound = bind_windows_job_object()
    emit_heartbeat(
        f"start mode=queue job_object={'true' if job_bound else 'false'} session_id={session_id}"
    )
    cmd = [*codex_cmd, "queue", "--thread", session_id, "--message", message]
    if resume_flag:
        cmd.append("--resume")

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
    except subprocess.TimeoutExpired as exc:
        out_s = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
        err_s = (exc.stderr or "") if isinstance(exc.stderr, str) else ""
        combined_timeout = f"{out_s}\n{err_s}".strip()
        return {
            "status": "queue_uncertain",
            "terminal_event": None,
            "mode_used": "queue",
            "session_id": session_id,
            "queued_message_id": None,
            "rollout_path": str(rollout_path) if rollout_path else None,
            "lines_before": lines_before,
            "job_object": job_bound,
            "hint": (
                "`codex queue` timed out after 30s; the message may already have been persisted. "
                "DO NOT resend automatically; inspect the session or wait for completion."
            ),
            "stderr_tail": combined_timeout[-2048:],
        }
    combined = f"{proc.stdout}\n{proc.stderr}".strip()
    if proc.returncode != 0:
        return {
            "status": "queue_error",
            "terminal_event": None,
            "mode_used": "queue",
            "session_id": session_id,
            "job_object": job_bound,
            "returncode": proc.returncode,
            "stderr_tail": combined[-2048:],
        }

    queued_match = QUEUED_MSG_ID_RE.search(combined)
    queued_id = queued_match.group(1) if queued_match else None
    resume_warning = "could not resume thread" in combined.lower()

    if not wait:
        return {
            "status": "queued",
            "terminal_event": None,
            "mode_used": "queue",
            "session_id": session_id,
            "queued_message_id": queued_id,
            "resume_warning": resume_warning,
            "lines_before": lines_before,
            "last_turn_id": prev_turn_id,
            "rollout_path": str(rollout_path) if rollout_path else None,
            "job_object": job_bound,
            "stderr_tail": combined[-2048:],
        }

    if rollout_path is None:
        return {
            "status": "queued_no_rollout",
            "terminal_event": None,
            "mode_used": "queue",
            "session_id": session_id,
            "queued_message_id": queued_id,
            "job_object": job_bound,
            "stderr_tail": combined[-2048:],
        }

    # Avoid hanging for timeout_sec if --resume failed and Desktop GUI is not open to drain it.
    if resume_warning and not consumers["desktop_running"]:
        return {
            "status": "queued_no_consumer",
            "terminal_event": None,
            "mode_used": "queue",
            "session_id": session_id,
            "queued_message_id": queued_id,
            "resume_warning": True,
            "rollout_path": str(rollout_path),
            "lines_before": lines_before,
            "job_object": job_bound,
            "hint": (
                "Message was queued (DO NOT resend), but resuming the thread failed and Codex Desktop is not running. "
                "Open the thread in Codex Desktop, ensure `codex app-server daemon start` is healthy, "
                "or run `wait --thread <ID>` once a consumer drains it."
            ),
            "stderr_tail": combined[-2048:],
        }

    poll_result = wait_for_rollout_turn(
        rollout_path=rollout_path,
        after_line=lines_before,
        previous_turn_id=prev_turn_id,
        timeout_sec=timeout_sec,
        poll_interval_sec=poll_interval_sec,
    )
    mapped_status = poll_result.get("status")
    terminal_event = None
    if mapped_status == "completed":
        terminal_event = "task_complete"
    elif mapped_status == "turn_aborted":
        terminal_event = "turn_aborted"
    elif mapped_status == "timeout":
        # Message is already queued; mark queued_pending so caller never resends.
        mapped_status = "queued_pending"

    out = {
        **poll_result,
        "status": mapped_status,
        "terminal_event": terminal_event,
        "mode_used": "queue",
        "session_id": session_id,
        "queued_message_id": queued_id,
        "resume_warning": resume_warning,
        "rollout_path": str(rollout_path),
        "job_object": job_bound,
    }
    if mapped_status != "completed":
        out["stderr_tail"] = combined[-2048:]
    return out


def _send_via_exec_resume(
    codex_cmd: list[str],
    session_id: str,
    message: str,
    rollout_path: Path | None,
    lines_before: int,
    max_runtime_sec: float,
    idle_timeout_sec: float,
    stall_warn_sec: float,
    heartbeat_interval_sec: float,
    model: str | None = None,
    sandbox: str | None = None,
    session_cwd: str | None = None,
) -> dict[str, Any]:
    cmd = [*codex_cmd, "exec", "resume", "--skip-git-repo-check", "--json"]
    if model:
        cmd.extend(["-m", model])
    if sandbox:
        cmd.extend(["-c", f'sandbox_mode="{sandbox}"'])
    cmd.extend([session_id, "-"])

    effective_cwd = (
        session_cwd if (session_cwd and Path(session_cwd).is_dir()) else os.getcwd()
    )

    stream_res = _run_codex_exec_stream(
        cmd=cmd,
        message=message,
        cwd=effective_cwd,
        mode_label="exec_resume",
        initial_session_id=session_id,
        max_runtime_sec=max_runtime_sec,
        idle_timeout_sec=idle_timeout_sec,
        stall_warn_sec=stall_warn_sec,
        heartbeat_interval_sec=heartbeat_interval_sec,
        sandbox_label=sandbox,
    )

    if stream_res["status"] == "active_writer_lock":
        return {
            **stream_res,
            "mode_used": "exec",
            "session_id": session_id,
        }

    lines_after = lines_before
    turn_id = None
    turn_trigger = "exec"
    reply = stream_res["reply"]

    if rollout_path and rollout_path.is_file():
        try:
            rollout_info = parse_rollout_file(rollout_path)
            lines_after = rollout_info["line_count"]
            turn_id = rollout_info["last_turn_id"]
            turn_trigger = rollout_info["last_turn_trigger"] or turn_trigger
            if not reply and rollout_info["turns"] and stream_res["status"] == "completed":
                reply = rollout_info["turns"][-1].get("agent_message") or ""
        except Exception:
            pass

    return {
        **stream_res,
        "mode_used": "exec",
        "session_id": stream_res.get("session_id") or session_id,
        "cwd": effective_cwd,
        "turn_id": turn_id,
        "turn_trigger": turn_trigger,
        "reply": reply,
        "lines_before": lines_before,
        "lines_after": lines_after,
        "rollout_path": str(rollout_path) if rollout_path else None,
    }


def emit(data: Any, as_json: bool) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2), flush=True)


def cmd_locate(args: argparse.Namespace) -> int:
    info = locate_codex_binary(prefer=args.prefer, probe_all=True)
    consumers = detect_runtime_consumers(info["cmd"])
    codex_home = get_codex_home()
    payload = {
        **info,
        **consumers,
        "codex_home": str(codex_home),
        "session_index_exists": (codex_home / "session_index.jsonl").is_file(),
    }
    emit(payload, args.json)
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    codex_home = get_codex_home()
    sessions = discover_sessions(
        codex_home=codex_home,
        limit=args.limit,
        query=args.query,
        cwd=args.cwd,
        include_subagents=args.include_subagents,
    )
    if args.json:
        print(json.dumps({"count": len(sessions), "sessions": sessions}, ensure_ascii=False, indent=2), flush=True)
    else:
        for idx, s in enumerate(sessions, 1):
            print(
                f"{idx}. [{s['last_status']}] {s['session_id']} | {s['thread_name']} | "
                f"updated={s['updated_at']} | cwd={s['cwd'] or '-'}"
            )
            if s["last_agent_preview"]:
                print(f"   last_agent: {s['last_agent_preview']}")
    return 0


def cmd_inspect(args: argparse.Namespace) -> int:
    codex_home = get_codex_home()
    resolved = resolve_thread(codex_home, args.thread, allow_aborted=True, cwd=args.cwd)
    parsed = resolved["parsed"]
    turns = parsed["turns"][-args.turns :] if (parsed and args.turns > 0) else []
    payload = {
        "session_id": resolved["session_id"],
        "thread_name": resolved["thread_name"],
        "rollout_path": resolved["rollout_path"],
        "cwd": parsed["meta"].get("cwd") if parsed else None,
        "originator": parsed["meta"].get("originator") if parsed else None,
        "source": parsed["meta"].get("source") if parsed else None,
        "thread_source": parsed["meta"].get("thread_source") if parsed else None,
        "line_count": parsed["line_count"] if parsed else 0,
        "last_turn_id": parsed["last_turn_id"] if parsed else None,
        "last_turn_trigger": parsed["last_turn_trigger"] if parsed else None,
        "last_status": parsed["last_status"] if parsed else "no_rollout",
        "total_turns": len(parsed["turns"]) if parsed else 0,
        "recent_turns": turns,
        "ambiguous_candidates": resolved.get("ambiguous_candidates", []),
    }
    emit(payload, args.json)
    return 0


def cmd_start(args: argparse.Namespace) -> int:
    result_path = _resolve_result_file(args.result_file)
    message = _read_message_arg(args)
    sandbox = _resolve_effective_sandbox(args.preset, args.sandbox)
    max_runtime = _resolve_max_runtime(args)

    cwd_path = Path(args.cwd).expanduser().resolve() if args.cwd else Path.cwd()
    if not cwd_path.is_dir():
        raise RuntimeError(f"Working directory does not exist: {cwd_path}")
    cwd = str(cwd_path)

    info = locate_codex_binary(prefer=args.prefer)
    codex_home = get_codex_home()

    cmd = [*info["cmd"], "exec", "--skip-git-repo-check", "--json", "-C", cwd]
    if args.model:
        cmd.extend(["-m", args.model])
    if sandbox:
        cmd.extend(["-s", sandbox])
    cmd.append("-")

    stream_res = _run_codex_exec_stream(
        cmd=cmd,
        message=message,
        cwd=cwd,
        mode_label="exec_new",
        initial_session_id=None,
        max_runtime_sec=max_runtime,
        idle_timeout_sec=args.idle_timeout,
        stall_warn_sec=args.stall_warn_sec,
        heartbeat_interval_sec=args.heartbeat_interval,
        sandbox_label=sandbox,
    )
    sid = stream_res.get("session_id")
    rpath = find_rollout_for_session(codex_home, sid) if sid else None

    payload = {
        **stream_res,
        "mode_used": "exec_new",
        "cwd": cwd,
        "sandbox": sandbox,
        "rollout_path": str(rpath) if rpath else None,
    }
    return _emit_turn_output(payload, result_path, args.json)


def cmd_send(args: argparse.Namespace) -> int:
    result_path = _resolve_result_file(args.result_file)
    message = _read_message_arg(args)
    sandbox = _resolve_effective_sandbox(args.preset, args.sandbox)
    max_runtime = _resolve_max_runtime(args)

    info = locate_codex_binary(prefer=args.prefer)
    codex_home = get_codex_home()

    resolved = resolve_thread(codex_home, args.thread, allow_aborted=args.allow_aborted)
    session_id = resolved["session_id"]
    rollout_path = Path(resolved["rollout_path"]) if resolved["rollout_path"] else None
    parsed = resolved["parsed"]
    lines_before = parsed["line_count"] if parsed else 0
    prev_turn_id = parsed["last_turn_id"] if parsed else None
    session_cwd = parsed["meta"].get("cwd") if parsed else None

    mode = args.mode
    if mode == "exec":
        result = _send_via_exec_resume(
            codex_cmd=info["cmd"],
            session_id=session_id,
            message=message,
            rollout_path=rollout_path,
            lines_before=lines_before,
            max_runtime_sec=max_runtime,
            idle_timeout_sec=args.idle_timeout,
            stall_warn_sec=args.stall_warn_sec,
            heartbeat_interval_sec=args.heartbeat_interval,
            model=args.model,
            sandbox=sandbox,
            session_cwd=session_cwd,
        )
    elif mode == "queue":
        _ensure_queue_sandbox_safe(sandbox, args.preset, "mode=queue")
        consumers = detect_runtime_consumers(info["cmd"])
        result = _send_via_queue(
            codex_cmd=info["cmd"],
            session_id=session_id,
            message=message,
            resume_flag=args.resume,
            rollout_path=rollout_path,
            lines_before=lines_before,
            prev_turn_id=prev_turn_id,
            consumers=consumers,
            wait=not args.no_wait,
            timeout_sec=max_runtime,
            poll_interval_sec=args.poll_interval,
        )
    else:
        consumers = detect_runtime_consumers(info["cmd"])
        # Phase 1 keeps existing auto consumer check (Phase 2 upgrades to exec-originator Exec-First).
        if consumers["desktop_running"]:
            _ensure_queue_sandbox_safe(sandbox, args.preset, "active Codex Desktop consumer")
            result = _send_via_queue(
                codex_cmd=info["cmd"],
                session_id=session_id,
                message=message,
                resume_flag=(args.resume or consumers["daemon_running"]),
                rollout_path=rollout_path,
                lines_before=lines_before,
                prev_turn_id=prev_turn_id,
                consumers=consumers,
                wait=not args.no_wait,
                timeout_sec=max_runtime,
                poll_interval_sec=args.poll_interval,
            )
        elif consumers["daemon_running"]:
            _ensure_queue_sandbox_safe(sandbox, args.preset, "active Codex daemon consumer")
            result = _send_via_queue(
                codex_cmd=info["cmd"],
                session_id=session_id,
                message=message,
                resume_flag=True,
                rollout_path=rollout_path,
                lines_before=lines_before,
                prev_turn_id=prev_turn_id,
                consumers=consumers,
                wait=not args.no_wait,
                timeout_sec=max_runtime,
                poll_interval_sec=args.poll_interval,
            )
        else:
            result = _send_via_exec_resume(
                codex_cmd=info["cmd"],
                session_id=session_id,
                message=message,
                rollout_path=rollout_path,
                lines_before=lines_before,
                max_runtime_sec=max_runtime,
                idle_timeout_sec=args.idle_timeout,
                stall_warn_sec=args.stall_warn_sec,
                heartbeat_interval_sec=args.heartbeat_interval,
                model=args.model,
                sandbox=sandbox,
                session_cwd=session_cwd,
            )
            if result.get("status") == "active_writer_lock":
                _ensure_queue_sandbox_safe(sandbox, args.preset, "exec fallback after active_writer_lock")
                result = _send_via_queue(
                    codex_cmd=info["cmd"],
                    session_id=session_id,
                    message=message,
                    resume_flag=args.resume,
                    rollout_path=rollout_path,
                    lines_before=lines_before,
                    prev_turn_id=prev_turn_id,
                    consumers=consumers,
                    wait=not args.no_wait,
                    timeout_sec=max_runtime,
                    poll_interval_sec=args.poll_interval,
                )
                result["fallback_from"] = "exec_active_writer_lock"

    result["thread_name"] = resolved["thread_name"]
    return _emit_turn_output(result, result_path, args.json)


def cmd_wait(args: argparse.Namespace) -> int:
    result_path = _resolve_result_file(args.result_file)
    max_runtime = _resolve_max_runtime(args)

    codex_home = get_codex_home()
    resolved = resolve_thread(codex_home, args.thread, allow_aborted=True)
    if not resolved["rollout_path"]:
        raise RuntimeError(f"Rollout file not found for session {resolved['session_id']}")
    rpath = Path(resolved["rollout_path"])
    parsed = resolved["parsed"]
    after_line = args.after_line if args.after_line is not None else (parsed["line_count"] if parsed else 0)
    if args.after_turn is not None:
        prev_turn = args.after_turn
    elif args.after_line is not None:
        # Caller supplied an explicit pre-send line checkpoint; do not read a newly started turn as previous_turn_id.
        prev_turn = None
    else:
        prev_turn = parsed["last_turn_id"] if parsed else None

    result = wait_for_rollout_turn(
        rollout_path=rpath,
        after_line=after_line,
        previous_turn_id=prev_turn,
        timeout_sec=max_runtime,
        poll_interval_sec=args.poll_interval,
    )
    terminal_event = None
    if result.get("status") == "completed":
        terminal_event = "task_complete"
    elif result.get("status") == "turn_aborted":
        terminal_event = "turn_aborted"
    result["terminal_event"] = terminal_event
    result["session_id"] = resolved["session_id"]
    result["thread_name"] = resolved["thread_name"]
    result["rollout_path"] = str(rpath)
    return _emit_turn_output(result, result_path, args.json)


def _add_runtime_options(subparser: argparse.ArgumentParser) -> None:
    subparser.add_argument(
        "--max-runtime",
        type=float,
        default=DEFAULT_MAX_RUNTIME_SEC,
        help="Hard wall-clock runtime cap in seconds (default: 3600).",
    )
    subparser.add_argument(
        "--idle-timeout",
        type=float,
        default=DEFAULT_IDLE_TIMEOUT_SEC,
        help="Exit as 'stalled' after this many seconds with no events and no in-flight item (default: 900).",
    )
    subparser.add_argument(
        "--stall-warn-sec",
        type=float,
        default=DEFAULT_STALL_WARN_SEC,
        help="Tick verdict flips to 'suspected_stalled' after this many idle seconds with no in-flight item (default: 300).",
    )
    subparser.add_argument(
        "--heartbeat-interval",
        type=float,
        default=DEFAULT_HEARTBEAT_INTERVAL_SEC,
        help="Periodic stderr tick interval in seconds; 0 disables ticks (default: 60).",
    )
    subparser.add_argument(
        "--timeout",
        type=float,
        default=None,
        help="Legacy alias for --max-runtime (overrides --max-runtime when provided).",
    )
    subparser.add_argument(
        "--result-file",
        type=str,
        default=None,
        help="Atomically write full structured JSON result to this path.",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Bidirectional dialogue bridge for local Codex CLI and Codex Desktop sessions."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_loc = sub.add_parser("locate", help="Locate Codex CLI binary and detect active Desktop/daemon consumers.")
    p_loc.add_argument("--prefer", choices=["auto", "path", "appx"], default="auto")
    p_loc.add_argument("--json", action="store_true")
    p_loc.set_defaults(func=cmd_locate)

    p_list = sub.add_parser("list", help="List recent Codex sessions (index + headless rollouts).")
    p_list.add_argument("--limit", type=int, default=15)
    p_list.add_argument("--query", type=str, default=None, help="Filter by session id, title, cwd, or preview.")
    p_list.add_argument("--cwd", type=str, default=None, help="Filter sessions by exact normalized working directory.")
    p_list.add_argument("--include-subagents", action="store_true", help="Include guardian_review/subagent threads.")
    p_list.add_argument("--json", action="store_true")
    p_list.set_defaults(func=cmd_list)

    p_insp = sub.add_parser("inspect", help="Inspect a session's rollout metadata and recent turns.")
    p_insp.add_argument("--thread", required=True, help="Session UUID, 'latest', or title keyword.")
    p_insp.add_argument(
        "--cwd",
        type=str,
        default=None,
        help="Scope thread resolution (UUID, 'latest', or keyword) to this exact working directory.",
    )
    p_insp.add_argument("--turns", type=int, default=3, help="Number of recent turns to display.")
    p_insp.add_argument("--json", action="store_true")
    p_insp.set_defaults(func=cmd_inspect)

    p_start = sub.add_parser("start", help="Start a fresh headless Codex session and return Turn 1 reply.")
    p_start.add_argument("--cwd", type=str, default=None, help="Working directory for the new Codex session.")
    p_start.add_argument("--message", type=str, default=None)
    p_start.add_argument("--message-file", type=str, default=None)
    p_start.add_argument("--stdin", action="store_true")
    p_start.add_argument("--model", type=str, default=None)
    p_start.add_argument("--preset", choices=sorted(PRESET_SANDBOX_MAP.keys()), default=None)
    p_start.add_argument("--sandbox", choices=["read-only", "workspace-write", "danger-full-access"], default=None)
    p_start.add_argument("--prefer", choices=["auto", "path", "appx"], default="auto")
    _add_runtime_options(p_start)
    p_start.add_argument("--json", action="store_true")
    p_start.set_defaults(func=cmd_start)

    p_send = sub.add_parser("send", help="Send a follow-up message to an existing session and read the reply.")
    p_send.add_argument("--thread", required=True, help="Session UUID, 'latest', or title keyword.")
    p_send.add_argument("--message", type=str, default=None)
    p_send.add_argument("--message-file", type=str, default=None)
    p_send.add_argument("--stdin", action="store_true")
    p_send.add_argument("--mode", choices=["auto", "queue", "exec"], default="auto")
    p_send.add_argument("--model", type=str, default=None, help="Optional model override for exec resume mode.")
    p_send.add_argument(
        "--preset",
        choices=sorted(PRESET_SANDBOX_MAP.keys()),
        default=None,
        help="Optional sandbox preset for exec resume mode (rejected on queue routing).",
    )
    p_send.add_argument(
        "--sandbox",
        choices=["read-only", "workspace-write", "danger-full-access"],
        default=None,
        help="Optional sandbox override on exec resume via `-c sandbox_mode=...` (rejected on queue routing).",
    )
    p_send.add_argument("--resume", action="store_true", help="Pass --resume to `codex queue` (for daemon/remote).")
    p_send.add_argument("--no-wait", action="store_true", help="Return immediately after queueing without polling.")
    p_send.add_argument("--allow-aborted", action="store_true", help="Allow selecting a session whose last turn aborted.")
    p_send.add_argument("--prefer", choices=["auto", "path", "appx"], default="auto")
    _add_runtime_options(p_send)
    p_send.add_argument("--poll-interval", type=float, default=1.0)
    p_send.add_argument("--json", action="store_true")
    p_send.set_defaults(func=cmd_send)

    p_wait = sub.add_parser("wait", help="Poll a session rollout file until the next turn completes.")
    p_wait.add_argument("--thread", required=True, help="Session UUID, 'latest', or title keyword.")
    p_wait.add_argument("--after-line", type=int, default=None)
    p_wait.add_argument("--after-turn", type=str, default=None)
    _add_runtime_options(p_wait)
    p_wait.add_argument("--poll-interval", type=float, default=1.0)
    p_wait.add_argument("--json", action="store_true")
    p_wait.set_defaults(func=cmd_wait)

    return parser


def main() -> int:
    configure_stdio_utf8()
    parser = build_parser()
    args = parser.parse_args()
    try:
        return args.func(args)
    except Exception as exc:
        err: dict[str, Any] = {"status": "error", "error": str(exc)}
        _attach_decision_fields(err)
        raw_rf = getattr(args, "result_file", None)
        if raw_rf:
            try:
                rf = Path(raw_rf).expanduser().resolve()
                err["result_file"] = str(rf)
                _write_result_atomic(rf, err)
            except Exception:
                pass
        if getattr(args, "json", False) or args.command in ("locate", "list", "inspect"):
            print(json.dumps(err, ensure_ascii=False, indent=2), file=sys.stderr, flush=True)
        else:
            emit_heartbeat(f"error {exc}")
            sentinel = {
                "status": "error",
                "recommended_action": "ask_user",
                "do_not_resend": False,
                "can_auto_retry": False,
                "side_effects_observed": False,
                "job_object": _JOB_HANDLE is not None,
                "session_id": None,
                "result_file": err.get("result_file"),
                "error": _truncate_text(str(exc), 300),
            }
            print(
                SENTINEL_PREFIX + json.dumps(sentinel, ensure_ascii=False, separators=(",", ":")),
                flush=True,
            )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
