#!/usr/bin/env python3
"""Offline unit tests for codex_bridge.py Phase 1."""

from __future__ import annotations

import getpass
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_DIR / "scripts"
FAKE_CODEX = Path(__file__).resolve().parent / "fake_codex.py"
WRAPPER_CMD = SKILL_DIR / "codex-bridge.cmd"

sys.path.insert(0, str(SCRIPTS_DIR))
import codex_bridge as cb


class CodexBridgePhase1Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp.name)
        self.msg_file = self.tmp_path / "msg.md"
        self.msg_file.write_text("你好 Codex，请审查。", encoding="utf-8")
        self.res_file = self.tmp_path / "res.json"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _run_stream(
        self,
        scenario: str,
        *,
        message: str = "hello",
        max_runtime: float = 15.0,
        idle_timeout: float = 10.0,
        stall_warn_sec: float = 5.0,
        heartbeat_interval: float = 0.0,
    ) -> tuple[dict, str]:
        env_patch = {"FAKE_CODEX_SCENARIO": scenario}
        stderr_lines: list[str] = []

        def fake_hb(msg: str) -> None:
            stderr_lines.append(msg)

        with mock.patch.dict(os.environ, env_patch, clear=False), mock.patch.object(
            cb, "emit_heartbeat", side_effect=fake_hb
        ):
            res = cb._run_codex_exec_stream(
                cmd=[sys.executable, str(FAKE_CODEX), "exec", "--json", "-"],
                message=message,
                cwd=str(self.tmp_path),
                mode_label="exec_new",
                initial_session_id=None,
                max_runtime_sec=max_runtime,
                idle_timeout_sec=idle_timeout,
                stall_warn_sec=stall_warn_sec,
                heartbeat_interval_sec=heartbeat_interval,
                sandbox_label="read-only",
            )
        return res, "\n".join(stderr_lines)

    def test_normal_completion_and_summary(self) -> None:
        res, hb = self._run_stream("ok", message="测试消息")
        self.assertEqual(res["status"], "completed")
        self.assertEqual(res["terminal_event"], "turn.completed")
        self.assertEqual(res["session_id"], "11111111-2222-3333-4444-555555555555")
        self.assertIn("PROMPT_LEN=4", res["reply"])
        self.assertEqual(len(res["summary"]["commands"]), 1)
        self.assertEqual(res["summary"]["commands"][0]["exit_code"], 0)
        self.assertEqual(res["summary"]["changed_files"][0]["path"], "src/demo.py")
        self.assertIn("thread.started session_id=11111111", hb)
        self.assertIn("turn.completed", hb)

    def test_turn_failed(self) -> None:
        res, _ = self._run_stream("turn_failed")
        self.assertEqual(res["status"], "turn_failed")
        self.assertEqual(res["terminal_event"], "turn.failed")
        self.assertIn("rate limit", res["terminal_error"])
        cb._attach_decision_fields(res)
        self.assertFalse(res["side_effects_observed"])
        self.assertTrue(res["can_auto_retry"])
        self.assertFalse(res["do_not_resend"])
        self.assertEqual(res["recommended_action"], "retry_once")

    def test_turn_failed_after_side_effect_forbids_auto_retry(self) -> None:
        res, _ = self._run_stream("turn_failed_after_side_effect")
        self.assertEqual(res["status"], "turn_failed")
        cb._attach_decision_fields(res)
        self.assertTrue(res["side_effects_observed"])
        self.assertFalse(res["can_auto_retry"])
        self.assertFalse(res["do_not_resend"])
        self.assertEqual(res["recommended_action"], "ask_user")

    def test_eof_with_in_flight_cmd_forbids_auto_retry(self) -> None:
        res, _ = self._run_stream("eof_with_in_flight_cmd")
        self.assertEqual(res["status"], "incomplete_stream")
        cb._attach_decision_fields(res)
        self.assertTrue(res["side_effects_observed"])
        self.assertFalse(res["can_auto_retry"])
        self.assertEqual(res["recommended_action"], "ask_user")

    def test_mcp_and_unknown_tool_calls_forbid_auto_retry(self) -> None:
        for scen in (
            "turn_failed_after_mcp_call",
            "turn_failed_after_unknown_item",
            "turn_failed_after_missing_item_type",
        ):
            res, _ = self._run_stream(scen)
            self.assertEqual(res["status"], "turn_failed", scen)
            self.assertEqual(len(res["summary"]["tool_calls"]), 1, scen)
            cb._attach_decision_fields(res)
            self.assertTrue(res["side_effects_observed"], scen)
            self.assertFalse(res["can_auto_retry"], scen)
            self.assertEqual(res["recommended_action"], "ask_user", scen)

    def test_queue_path_emits_boolean_job_object_in_result_and_sentinel(self) -> None:
        fake_proc = subprocess.CompletedProcess(
            args=["codex", "queue"],
            returncode=0,
            stdout="Queued message 22222222-3333-4444-5555-666666666666 for thread 11111111-2222-3333-4444-555555555555",
            stderr="",
        )
        hb_lines: list[str] = []
        with mock.patch.object(cb, "bind_windows_job_object", return_value=True), mock.patch.object(
            cb, "emit_heartbeat", side_effect=lambda m: hb_lines.append(m)
        ), mock.patch.object(cb.subprocess, "run", return_value=fake_proc):
            res = cb._send_via_queue(
                codex_cmd=["codex"],
                session_id="11111111-2222-3333-4444-555555555555",
                message="hi",
                resume_flag=False,
                rollout_path=None,
                lines_before=0,
                prev_turn_id=None,
                consumers={"desktop_running": True, "daemon_running": False},
                wait=False,
                timeout_sec=60.0,
                poll_interval_sec=1.0,
            )
        self.assertIs(res["job_object"], True)
        self.assertTrue(any("mode=queue job_object=true" in ln for ln in hb_lines))
        buf: list[str] = []
        with mock.patch("builtins.print", side_effect=lambda s, **kw: buf.append(s)):
            cb._emit_turn_output(res, self.res_file, as_json=False)
        sentinel = json.loads(buf[0][len(cb.SENTINEL_PREFIX):])
        self.assertIs(sentinel["job_object"], True)

    def test_job_object_degraded_reporting(self) -> None:
        with mock.patch.object(cb, "bind_windows_job_object", return_value=False):
            res, hb = self._run_stream("ok")
        self.assertFalse(res["job_object"])
        self.assertIn("job_object=false", hb)
        buf: list[str] = []
        with mock.patch("builtins.print", side_effect=lambda s, **kw: buf.append(s)):
            cb._emit_turn_output(res, self.res_file, as_json=False)
        sentinel = json.loads(buf[0][len(cb.SENTINEL_PREFIX):])
        self.assertFalse(sentinel["job_object"])

    def test_queue_subprocess_timeout_is_queue_uncertain_do_not_resend(self) -> None:
        with mock.patch.object(
            cb.subprocess,
            "run",
            side_effect=subprocess.TimeoutExpired(cmd=["codex", "queue"], timeout=30, output="", stderr="slow"),
        ):
            res = cb._send_via_queue(
                codex_cmd=["codex"],
                session_id="11111111-2222-3333-4444-555555555555",
                message="hi",
                resume_flag=True,
                rollout_path=None,
                lines_before=0,
                prev_turn_id=None,
                consumers={"desktop_running": False, "daemon_running": True},
                wait=True,
                timeout_sec=60.0,
                poll_interval_sec=1.0,
            )
        self.assertEqual(res["status"], "queue_uncertain")
        cb._attach_decision_fields(res)
        self.assertTrue(res["do_not_resend"])
        self.assertFalse(res["can_auto_retry"])
        self.assertEqual(res["recommended_action"], "ask_user")
        self.assertEqual(cb._exit_code_for_status(res["status"]), 2)

    def test_pwsh_wrapper_stripped_in_heartbeat_label(self) -> None:
        wrapped = (
            '"C:\\Users\\alice\\AppData\\Local\\Microsoft\\WindowsApps\\'
            'Microsoft.PowerShell_8wekyb3d8bbwe\\pwsh.exe" -NoProfile -Command '
            '"python -m unittest discover -s tests -v"'
        )
        label = cb._format_item_label({"type": "command_execution", "command": wrapped})
        self.assertIn("python -m unittest discover -s tests -v", label)
        self.assertNotIn("WindowsApps", label)

    def test_no_hardcoded_personal_paths_in_skill(self) -> None:
        files = [
            SKILL_DIR / "SKILL.md",
            SKILL_DIR / "codex-bridge.cmd",
            SKILL_DIR / "codex-bridge",
            SKILL_DIR / "references" / "protocol.md",
            SKILL_DIR / "references" / "hosts.md",
            SKILL_DIR / "scripts" / "codex_bridge.py",
            SKILL_DIR / "tests" / "fake_codex.py",
            SKILL_DIR / "tests" / "test_codex_bridge.py",
        ]
        user = getpass.getuser()
        generic_users = {"root", "user", "admin", "runner", "vscode", "alice", "bob", "test"}
        user_pat = (
            re.compile(r"(?:[A-Za-z]:\\Users\\|/Users/|/home/)" + re.escape(user) + r"(?:\\|/|\b)", re.IGNORECASE)
            if user and user.lower() not in generic_users
            else None
        )
        for fpath in files:
            self.assertTrue(fpath.is_file(), f"Missing skill file: {fpath}")
            content = fpath.read_text(encoding="utf-8")
            if user_pat is not None:
                self.assertIsNone(
                    user_pat.search(content),
                    f"Hardcoded current user path leaked in {fpath.name}",
                )
        # SKILL.md must stay portable and host-agnostic (host-specific tool params live in references/hosts.md).
        skill_md = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"[A-Za-z]:\\", skill_md), "Hardcoded Windows drive path in SKILL.md")
        self.assertIsNone(re.search(r"/(?:Users|home)/[^/\s]+", skill_md), "Hardcoded POSIX home path in SKILL.md")
        for agy_only_token in ("BypassSandbox", "NotificationTimeoutSeconds", "manage_task", "run_command", "IsDaemon"):
            self.assertNotIn(
                agy_only_token,
                skill_md,
                f"Host-specific token {agy_only_token!r} belongs in references/hosts.md, not SKILL.md",
            )

    def test_non_fatal_error_then_turn_completed_is_completed(self) -> None:
        res, _ = self._run_stream("error_then_completed")
        self.assertEqual(res["status"], "completed")
        self.assertEqual(res["terminal_event"], "turn.completed")
        self.assertIsNone(res["terminal_error"])
        self.assertEqual(res["reply"], "recovered ok")
        self.assertEqual(len(res["summary"]["stream_errors"]), 1)

    def test_stream_error_without_completion(self) -> None:
        res, _ = self._run_stream("stream_error")
        self.assertEqual(res["status"], "stream_error")
        self.assertEqual(res["terminal_event"], "error")

    def test_eof_without_terminal_event_is_incomplete_stream(self) -> None:
        res, _ = self._run_stream("incomplete_eof")
        self.assertEqual(res["status"], "incomplete_stream")
        self.assertIsNone(res["terminal_event"])
        self.assertEqual(res["reply"], "partial reply")

    def test_turn_completed_with_nonzero_exit_is_not_completed(self) -> None:
        res, _ = self._run_stream("completed_nonzero_exit")
        self.assertEqual(res["status"], "incomplete_stream")
        self.assertEqual(res["returncode"], 1)

    def test_max_runtime_preserves_session_id(self) -> None:
        res, _ = self._run_stream("hang_after_thread", max_runtime=1.2, idle_timeout=10.0)
        self.assertEqual(res["status"], "timeout")
        self.assertEqual(res["session_id"], "11111111-2222-3333-4444-555555555555")
        self.assertEqual(res["reply"], "working...")
        self.assertEqual(cb._exit_code_for_status(res["status"]), 3)

    def test_idle_timeout_and_suspected_stalled_tick_verdict(self) -> None:
        res, hb = self._run_stream(
            "hang_after_thread",
            max_runtime=15.0,
            idle_timeout=1.6,
            stall_warn_sec=0.6,
            heartbeat_interval=0.4,
        )
        self.assertEqual(res["status"], "stalled")
        self.assertEqual(res["session_id"], "11111111-2222-3333-4444-555555555555")
        self.assertIn("tick verdict=suspected_stalled", hb)
        self.assertEqual(cb._exit_code_for_status(res["status"]), 3)

    def test_in_flight_command_pauses_idle_timeout_and_ticks_healthy(self) -> None:
        res, hb = self._run_stream(
            "in_flight_cmd",
            max_runtime=15.0,
            idle_timeout=1.0,
            stall_warn_sec=0.4,
            heartbeat_interval=0.5,
        )
        self.assertEqual(res["status"], "completed")
        self.assertEqual(res["reply"], "build done")
        self.assertIn("tick verdict=healthy", hb)
        self.assertIn("in_flight=command_execution", hb)
        self.assertNotIn("verdict=suspected_stalled", hb)

    def test_heavy_stderr_no_deadlock_and_tail_capped(self) -> None:
        res, _ = self._run_stream("heavy_stderr")
        self.assertEqual(res["status"], "completed")
        self.assertEqual(res["reply"], "survived stderr flood")
        self.assertLessEqual(len(res["stderr_tail"]), 2048)
        self.assertIn("stderr-noise-line-3999", res["stderr_tail"])

    def test_large_cjk_stdin_over_64kb(self) -> None:
        head = "HEAD_中文头标记_999"
        tail = "TAIL_中文尾标记_888"
        big = head + ("中英混排测试行ABC1234567890。\n" * 2400) + tail
        self.assertGreater(len(big.encode("utf-8")), 80000)
        res, _ = self._run_stream("large_cjk_stdin", message=big)
        self.assertEqual(res["status"], "completed")
        self.assertIn(head, res["reply"])
        self.assertIn(tail, res["reply"])

    def test_active_writer_lock_detection(self) -> None:
        res, _ = self._run_stream("active_writer_lock")
        self.assertEqual(res["status"], "active_writer_lock")
        cb._attach_decision_fields(res)
        self.assertEqual(res["recommended_action"], "switch_to_auto")
        self.assertFalse(res["do_not_resend"])

    def test_decision_fields_matrix(self) -> None:
        for st, dnr, retry, act in [
            ("completed", False, False, "continue"),
            ("turn_failed", False, True, "retry_once"),
            ("stream_error", False, True, "retry_once"),
            ("incomplete_stream", False, True, "retry_once"),
            ("queued_pending", True, False, "wait_queue"),
            ("queued_no_consumer", True, False, "wait_queue"),
            ("queued", True, False, "wait_queue"),
            ("active_writer_lock", False, False, "switch_to_auto"),
            ("stalled", False, False, "ask_user"),
            ("timeout", False, False, "ask_user"),
            ("turn_aborted", False, False, "ask_user"),
        ]:
            p = {"status": st}
            cb._attach_decision_fields(p)
            self.assertEqual((p["do_not_resend"], p["can_auto_retry"], p["recommended_action"]), (dnr, retry, act), st)

    def test_preset_and_preflight_checks(self) -> None:
        self.assertEqual(cb._resolve_effective_sandbox("review", None), "read-only")
        self.assertEqual(cb._resolve_effective_sandbox("edit", None), "workspace-write")
        self.assertEqual(cb._resolve_effective_sandbox("review", "read-only"), "read-only")
        with self.assertRaises(RuntimeError):
            cb._resolve_effective_sandbox("review", "workspace-write")

        empty_msg = self.tmp_path / "empty.md"
        empty_msg.write_text("   \n\t ", encoding="utf-8")
        ns_empty = cb.argparse.Namespace(message_file=str(empty_msg), stdin=False, message=None)
        with self.assertRaises(RuntimeError):
            cb._read_message_arg(ns_empty)

        ns_missing = cb.argparse.Namespace(message_file=str(self.tmp_path / "missing.md"), stdin=False, message=None)
        with self.assertRaises(RuntimeError):
            cb._read_message_arg(ns_missing)

    def test_atomic_result_file_and_sentinel(self) -> None:
        payload = {"status": "completed", "session_id": "abc", "reply": "完整中文回复"}
        buf: list[str] = []
        with mock.patch("builtins.print", side_effect=lambda s, **kw: buf.append(s)):
            rc = cb._emit_turn_output(payload, self.res_file, as_json=False)
        self.assertEqual(rc, 0)
        self.assertTrue(self.res_file.is_file())
        # Ensure no stray temp files left behind
        tmp_leftovers = list(self.tmp_path.glob("*.tmp.*"))
        self.assertEqual(tmp_leftovers, [])
        written = json.loads(self.res_file.read_text(encoding="utf-8"))
        self.assertEqual(written["reply"], "完整中文回复")
        self.assertEqual(written["recommended_action"], "continue")
        self.assertEqual(len(buf), 1)
        self.assertTrue(buf[0].startswith(cb.SENTINEL_PREFIX))
        sentinel = json.loads(buf[0][len(cb.SENTINEL_PREFIX):])
        self.assertEqual(sentinel["result_file"], str(self.res_file))
        self.assertEqual(sentinel["status"], "completed")

    def test_wrapper_cmd_end_to_end_with_fake_codex(self) -> None:
        if os.name != "nt":
            self.skipTest("Windows .cmd wrapper test")
        # Invoke wrapper with invalid --message-file to check UTF-8, sentinel & exit code 1
        proc = subprocess.run(
            [
                str(WRAPPER_CMD),
                "start",
                "--cwd",
                str(self.tmp_path),
                "--preset",
                "review",
                "--message-file",
                str(self.tmp_path / "does_not_exist.md"),
                "--result-file",
                str(self.res_file),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
        )
        self.assertEqual(proc.returncode, 1)
        lines = [ln for ln in proc.stdout.splitlines() if ln.startswith(cb.SENTINEL_PREFIX)]
        self.assertEqual(len(lines), 1)
        sentinel = json.loads(lines[0][len(cb.SENTINEL_PREFIX):])
        self.assertEqual(sentinel["status"], "error")
        self.assertTrue(self.res_file.is_file())

    def _write_fake_rollout(
        self,
        codex_home: Path,
        session_id: str,
        cwd: Path,
        user_text: str,
        agent_text: str,
        mtime: float,
    ) -> Path:
        rdir = codex_home / "sessions" / "2026" / "12" / "02"
        rdir.mkdir(parents=True, exist_ok=True)
        rpath = rdir / f"rollout-2026-12-02T10-00-00-{session_id}.jsonl"
        records = [
            {
                "type": "session_meta",
                "payload": {
                    "id": session_id,
                    "cwd": str(cwd),
                    "originator": "codex_exec",
                    "thread_source": "user",
                },
            },
            {
                "type": "event_msg",
                "payload": {
                    "type": "task_started",
                    "turn_id": "turn-1",
                    "turn_attribution": {"turn_trigger": "exec"},
                },
            },
            {
                "type": "event_msg",
                "payload": {
                    "type": "item_completed",
                    "item": {"type": "UserMessage", "content": [{"text": user_text}]},
                },
            },
            {
                "type": "event_msg",
                "payload": {
                    "type": "task_complete",
                    "turn_id": "turn-1",
                    "last_agent_message": agent_text,
                    "duration_ms": 120,
                },
            },
        ]
        rpath.write_text(
            "\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n",
            encoding="utf-8",
        )
        os.utime(rpath, (mtime, mtime))
        return rpath

    def test_list_and_inspect_cwd_filter(self) -> None:
        codex_home = self.tmp_path / "codex_home"
        proj_a = self.tmp_path / "project-a"
        proj_a_sub = proj_a / "sub"
        proj_b = self.tmp_path / "project-b"
        proj_a.mkdir()
        proj_a_sub.mkdir()
        proj_b.mkdir()

        sid_a_old = "aaaaaaaa-1111-2222-3333-444444444441"
        sid_a_new = "aaaaaaaa-1111-2222-3333-444444444442"
        sid_a_sub = "aaaaaaaa-1111-2222-3333-444444444443"
        sid_b_newest = "bbbbbbbb-1111-2222-3333-444444444444"

        self._write_fake_rollout(codex_home, sid_a_old, proj_a, "alpha topic", "alpha reply", 1700000100.0)
        self._write_fake_rollout(codex_home, sid_a_new, proj_a, "beta topic", "beta reply", 1700000200.0)
        self._write_fake_rollout(codex_home, sid_a_sub, proj_a_sub, "beta topic", "sub reply", 1700000250.0)
        self._write_fake_rollout(codex_home, sid_b_newest, proj_b, "beta topic", "proj b reply", 1700000300.0)

        # Exact normalized match: excludes subdirectory and sibling project,
        # and skips full rollout parsing for non-matching cwds via header peek.
        proj_a_with_slash = str(proj_a) + os.sep
        if os.name == "nt":
            proj_a_with_slash = proj_a_with_slash.upper()
        with mock.patch.object(cb, "parse_rollout_file", wraps=cb.parse_rollout_file) as spy_parse:
            found_a = cb.discover_sessions(codex_home, limit=10, cwd=proj_a_with_slash)
        self.assertEqual([s["session_id"] for s in found_a], [sid_a_new, sid_a_old])
        self.assertEqual(spy_parse.call_count, 2)

        # Combined cwd + query filter.
        found_a_alpha = cb.discover_sessions(codex_home, limit=10, query="alpha", cwd=str(proj_a))
        self.assertEqual([s["session_id"] for s in found_a_alpha], [sid_a_old])

        # Unmatched cwd returns empty list without full-parsing unrelated rollouts.
        with mock.patch.object(cb, "parse_rollout_file", wraps=cb.parse_rollout_file) as spy_empty:
            empty = cb.discover_sessions(codex_home, limit=10, cwd=str(self.tmp_path / "other"))
        self.assertEqual(empty, [])
        self.assertEqual(spy_empty.call_count, 0)

        # resolve_thread("latest", cwd=proj_a) selects proj_a's newest, not proj_b's globally newer session.
        resolved_latest = cb.resolve_thread(codex_home, "latest", cwd=str(proj_a))
        self.assertEqual(resolved_latest["session_id"], sid_a_new)

        # resolve_thread(keyword, cwd=proj_a) scopes keyword matching to proj_a.
        resolved_kw = cb.resolve_thread(codex_home, "beta", cwd=str(proj_a))
        self.assertEqual(resolved_kw["session_id"], sid_a_new)

        # resolve_thread(UUID, cwd=...) enforces cwd match consistently (including uppercase UUIDs).
        resolved_uuid_ok = cb.resolve_thread(codex_home, sid_a_old, cwd=str(proj_a))
        self.assertEqual(resolved_uuid_ok["session_id"], sid_a_old)
        resolved_uuid_upper = cb.resolve_thread(codex_home, sid_a_old.upper(), cwd=str(proj_a))
        self.assertEqual(resolved_uuid_upper["session_id"], sid_a_old)
        with self.assertRaises(RuntimeError) as ctx_uuid_mismatch:
            cb.resolve_thread(codex_home, sid_b_newest, cwd=str(proj_a))
        self.assertIn("does not match --cwd", str(ctx_uuid_mismatch.exception))
        with self.assertRaises(RuntimeError) as ctx_uuid_upper_mismatch:
            cb.resolve_thread(codex_home, sid_b_newest.upper(), cwd=str(proj_a))
        self.assertIn("does not match --cwd", str(ctx_uuid_upper_mismatch.exception))

        # Leading/trailing spaces in paths are preserved rather than stripped by _normalize_cwd.
        leading_spaced = " " + str(proj_a)
        self.assertNotEqual(cb._normalize_cwd(leading_spaced), cb._normalize_cwd(str(proj_a)))
        self.assertEqual(cb.discover_sessions(codex_home, limit=10, cwd=leading_spaced), [])
        with self.assertRaises(RuntimeError):
            cb.resolve_thread(codex_home, sid_a_old, cwd=leading_spaced)
        if os.name != "nt":
            # Windows Win32 path resolution strips trailing spaces by OS design; POSIX preserves them.
            trailing_spaced = str(proj_a) + " "
            self.assertNotEqual(cb._normalize_cwd(trailing_spaced), cb._normalize_cwd(str(proj_a)))
            self.assertEqual(cb.discover_sessions(codex_home, limit=10, cwd=trailing_spaced), [])
            with self.assertRaises(RuntimeError):
                cb.resolve_thread(codex_home, sid_a_old, cwd=trailing_spaced)

        # Blank --cwd is rejected instead of silently disabling filtering.
        for bad_cwd in ("", "   "):
            with self.assertRaises(RuntimeError):
                cb.discover_sessions(codex_home, limit=10, cwd=bad_cwd)
            with self.assertRaises(RuntimeError):
                cb.resolve_thread(codex_home, "latest", cwd=bad_cwd)
            with self.assertRaises(RuntimeError):
                cb.resolve_thread(codex_home, sid_a_new, cwd=bad_cwd)

        with self.assertRaises(RuntimeError) as ctx_latest:
            cb.resolve_thread(codex_home, "latest", cwd=str(self.tmp_path / "other"))
        self.assertIn("for cwd", str(ctx_latest.exception))

        with self.assertRaises(RuntimeError) as ctx_kw:
            cb.resolve_thread(codex_home, "alpha", cwd=str(proj_b))
        self.assertIn("for cwd", str(ctx_kw.exception))

        # CLI list/inspect end-to-end with CODEX_HOME and relative "." cwd.
        env = {**os.environ, "CODEX_HOME": str(codex_home)}
        list_proc = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "codex_bridge.py"), "list", "--cwd", ".", "--json"],
            cwd=str(proj_a),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=15,
        )
        self.assertEqual(list_proc.returncode, 0, list_proc.stderr)
        list_data = json.loads(list_proc.stdout)
        self.assertEqual([s["session_id"] for s in list_data["sessions"]], [sid_a_new, sid_a_old])

        insp_proc = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "codex_bridge.py"), "inspect", "--cwd", ".", "--thread", "latest", "--json"],
            cwd=str(proj_a),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=15,
        )
        self.assertEqual(insp_proc.returncode, 0, insp_proc.stderr)
        insp_data = json.loads(insp_proc.stdout)
        self.assertEqual(insp_data["session_id"], sid_a_new)

        insp_mismatch = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "codex_bridge.py"), "inspect", "--cwd", ".", "--thread", sid_b_newest, "--json"],
            cwd=str(proj_a),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=15,
        )
        self.assertEqual(insp_mismatch.returncode, 1)
        self.assertIn("does not match --cwd", insp_mismatch.stderr)

        list_blank = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "codex_bridge.py"), "list", "--cwd", "   ", "--json"],
            cwd=str(proj_a),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=15,
        )
        self.assertEqual(list_blank.returncode, 1)
        self.assertIn("non-empty", list_blank.stderr)

    def test_queue_routing_rejects_preset_and_sandbox_fail_closed(self) -> None:
        sid = "11111111-2222-3333-4444-555555555555"
        fake_resolved = {
            "session_id": sid,
            "thread_name": "active-session",
            "rollout_path": None,
            "parsed": None,
        }
        base_args = {
            "thread": sid,
            "message": "check this",
            "message_file": None,
            "stdin": False,
            "model": None,
            "resume": False,
            "no_wait": True,
            "allow_aborted": False,
            "prefer": "auto",
            "max_runtime": 60.0,
            "timeout": None,
            "idle_timeout": 30.0,
            "stall_warn_sec": 10.0,
            "heartbeat_interval": 5.0,
            "poll_interval": 1.0,
            "result_file": str(self.res_file),
            "json": True,
        }

        cases = [
            ("explicit_queue_preset", "queue", "review", None, {"desktop_running": False, "daemon_running": False}, None),
            ("auto_desktop_preset", "auto", "review", None, {"desktop_running": True, "daemon_running": False}, None),
            ("auto_daemon_sandbox", "auto", None, "read-only", {"desktop_running": False, "daemon_running": True}, None),
            (
                "auto_lock_fallback_preset",
                "auto",
                "review",
                None,
                {"desktop_running": False, "daemon_running": False},
                {"status": "active_writer_lock", "session_id": sid, "job_object": True},
            ),
        ]

        for label, mode, preset, sandbox, consumers, exec_res in cases:
            ns = cb.argparse.Namespace(**base_args, mode=mode, preset=preset, sandbox=sandbox)
            with mock.patch.object(cb, "locate_codex_binary", return_value={"cmd": ["codex"]}), mock.patch.object(
                cb, "get_codex_home", return_value=self.tmp_path
            ), mock.patch.object(cb, "resolve_thread", return_value=fake_resolved), mock.patch.object(
                cb, "detect_runtime_consumers", return_value=consumers
            ), mock.patch.object(
                cb, "_send_via_exec_resume", return_value=exec_res or {"status": "completed"}
            ), mock.patch.object(
                cb, "_send_via_queue"
            ) as mock_queue:
                with self.assertRaises(RuntimeError, msg=label) as ctx:
                    cb.cmd_send(ns)
                self.assertIn("cannot override", str(ctx.exception))
                mock_queue.assert_not_called()

        # Omitting --preset and --sandbox allows queue routing cleanly.
        ns_ok = cb.argparse.Namespace(**base_args, mode="auto", preset=None, sandbox=None)
        with mock.patch.object(cb, "locate_codex_binary", return_value={"cmd": ["codex"]}), mock.patch.object(
            cb, "get_codex_home", return_value=self.tmp_path
        ), mock.patch.object(cb, "resolve_thread", return_value=fake_resolved), mock.patch.object(
            cb, "detect_runtime_consumers", return_value={"desktop_running": True, "daemon_running": False}
        ), mock.patch.object(
            cb, "_send_via_queue", return_value={"status": "queued", "session_id": sid, "job_object": True}
        ) as mock_queue, mock.patch("builtins.print"):
            rc = cb.cmd_send(ns_ok)
        self.assertEqual(rc, 0)
        mock_queue.assert_called_once()


if __name__ == "__main__":
    unittest.main()
