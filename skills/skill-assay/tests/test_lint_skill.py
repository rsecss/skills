"""Offline unit tests for scripts/lint_skill.py."""

from __future__ import annotations

import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPT_PATH = SKILL_DIR / "scripts" / "lint_skill.py"


def _load_linter():
    spec = importlib.util.spec_from_file_location("skill_assay_lint_skill", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


LINT = _load_linter()


def _write_lf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


class LintSkillTests(unittest.TestCase):
    def test_self_skill_passes_strict(self) -> None:
        findings = LINT.lint_skill_dir(SKILL_DIR)
        self.assertEqual(findings, [], f"Unexpected findings on self: {findings}")

    def test_valid_minimal_skill_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sdir = Path(tmp) / "demo-skill"
            _write_lf(
                sdir / "SKILL.md",
                "---\n"
                "name: demo-skill\n"
                "description: Validate demo specs. Use when auditing demo configurations.\n"
                "---\n\n"
                "# Demo Skill\n\n"
                "Run checks and report status.\n",
            )
            findings = LINT.lint_skill_dir(sdir)
            self.assertEqual(findings, [])

    def test_detects_name_directory_mismatch_and_invalid_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sdir = Path(tmp) / "skills-assay"
            _write_lf(
                sdir / "SKILL.md",
                "---\n"
                "name: Skill--Assay\n"
                "description: Assay agent skills with isolated tests.\n"
                "---\n\n"
                "# Body\n",
            )
            rules = {f.rule for f in LINT.lint_skill_dir(sdir)}
            self.assertIn("name-invalid", rules)
            self.assertIn("name-dir-mismatch", rules)

    def test_detects_missing_and_overlong_description(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sdir = Path(tmp) / "too-long-desc"
            long_desc = "x" * 1025
            _write_lf(
                sdir / "SKILL.md",
                f"---\nname: too-long-desc\ndescription: {long_desc}\n---\n\n# Body\n",
            )
            rules = {f.rule for f in LINT.lint_skill_dir(sdir)}
            self.assertIn("description-too-long", rules)

    def test_detects_broken_and_escaping_relative_links(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sdir = Path(tmp) / "link-check"
            _write_lf(
                sdir / "SKILL.md",
                "---\n"
                "name: link-check\n"
                "description: Check relative links in skills cleanly.\n"
                "---\n\n"
                "See [missing](./references/missing.md) and [outside](../../outside.md).\n",
            )
            rules = {f.rule for f in LINT.lint_skill_dir(sdir)}
            self.assertIn("broken-relative-link", rules)
            self.assertIn("link-escapes-skill", rules)

    def test_detects_chained_reference_and_missing_toc(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sdir = Path(tmp) / "ref-hygiene"
            _write_lf(
                sdir / "SKILL.md",
                "---\n"
                "name: ref-hygiene\n"
                "description: Check reference document depth and TOC rules.\n"
                "---\n\n"
                "See [guide](./references/guide.md).\n",
            )
            long_ref = "# Guide\n\nSee [next](./other.md).\n" + ("line\n" * 105)
            _write_lf(sdir / "references" / "guide.md", long_ref)
            _write_lf(sdir / "references" / "other.md", "# Other\n")
            rules = {f.rule for f in LINT.lint_skill_dir(sdir)}
            self.assertIn("long-reference-missing-toc", rules)
            self.assertIn("chained-reference-link", rules)

    def test_detects_personal_paths_secrets_and_backslash_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sdir = Path(tmp) / "sec-hygiene"
            fake_unix_home = "/Us" + "ers/alice/work"
            fake_win_drive = "E:" + "\\private\\repo"
            fake_token = "ghp_" + ("A" * 24)
            _write_lf(
                sdir / "SKILL.md",
                "---\n"
                "name: sec-hygiene\n"
                "description: Verify security and portability checks.\n"
                "---\n\n"
                f"Home: {fake_unix_home}\n"
                f"Drive: {fake_win_drive}\n"
                f"Token: {fake_token}\n"
                "Script: `scripts\\run.py`\n",
            )
            rules = {f.rule for f in LINT.lint_skill_dir(sdir)}
            self.assertIn("hardcoded-personal-path", rules)
            self.assertIn("hardcoded-secret", rules)
            self.assertIn("windows-backslash-path", rules)

    def test_powershell_fence_does_not_trigger_backslash_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sdir = Path(tmp) / "ps-example"
            _write_lf(
                sdir / "SKILL.md",
                "---\n"
                "name: ps-example\n"
                "description: Verify PowerShell code fences are exempt from backslash warning.\n"
                "---\n\n"
                "```powershell\n"
                "New-Item -Path '<HOST_DIR>\\skill' -Target '<REPO_DIR>\\scripts\\run.py'\n"
                "```\n",
            )
            rules = {f.rule for f in LINT.lint_skill_dir(sdir)}
            self.assertNotIn("windows-backslash-path", rules)

    def test_detects_unknown_key_allowed_tools_and_ephemeral_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sdir = Path(tmp) / "meta-check"
            _write_lf(
                sdir / "SKILL.md",
                "---\n"
                "name: meta-check\n"
                "description: Check host extensions and ephemeral eval outputs.\n"
                "allowed-tools: Bash Read\n"
                "allowedTools: Bash\n"
                "---\n\n"
                "# Meta Check\n",
            )
            _write_lf(sdir / "iteration-1" / "trace.jsonl", "{}\n")
            rules = {f.rule for f in LINT.lint_skill_dir(sdir)}
            self.assertIn("allowed-tools-audit", rules)
            self.assertIn("unknown-frontmatter-key", rules)
            self.assertIn("ephemeral-eval-artifact", rules)

    def test_cli_json_and_strict_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sdir = Path(tmp) / "warn-only"
            _write_lf(
                sdir / "SKILL.md",
                "---\n"
                "name: warn-only\n"
                "description: Short desc.\n"
                "---\n\n"
                "# Warn Only\n",
            )
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc_default = LINT.main([str(sdir), "--json"])
            self.assertEqual(rc_default, 0)
            parsed = json.loads(buf.getvalue())
            self.assertTrue(parsed["passed"])
            self.assertEqual(parsed["errors"], 0)
            self.assertGreaterEqual(parsed["warnings"], 1)

            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                rc_strict = LINT.main([str(sdir), "--strict"])
            self.assertEqual(rc_strict, 1)

    def test_yaml_folded_vs_literal_description(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folded_dir = Path(tmp) / "folded-desc"
            _write_lf(
                folded_dir / "SKILL.md",
                "---\n"
                "name: folded-desc\n"
                "description: >\n"
                "  Validate folded YAML descriptions cleanly.\n"
                "  Use when checking single-line folded strings.\n"
                "---\n\n"
                "# Folded\n",
            )
            self.assertEqual(LINT.lint_skill_dir(folded_dir), [])

            literal_dir = Path(tmp) / "literal-desc"
            _write_lf(
                literal_dir / "SKILL.md",
                "---\n"
                "name: literal-desc\n"
                "description: |\n"
                "  First line of literal description.\n"
                "  Second line keeps newline.\n"
                "---\n\n"
                "# Literal\n",
            )
            rules = {f.rule for f in LINT.lint_skill_dir(literal_dir)}
            self.assertIn("description-multiline", rules)

    def test_detects_missing_inline_script_reference(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sdir = Path(tmp) / "script-ref"
            _write_lf(
                sdir / "SKILL.md",
                "---\n"
                "name: script-ref\n"
                "description: Validate bundled script references cleanly.\n"
                "---\n\n"
                "Run `scripts/missing.py` and `scripts\\also_missing.py` and `./scripts/present`.\n"
                "Verify scripts/hooks do not fail-open in prose.\n",
            )
            _write_lf(sdir / "scripts" / "present", "#!/usr/bin/env sh\n")
            findings = LINT.lint_skill_dir(sdir)
            missing = [f for f in findings if f.rule == "missing-referenced-script"]
            self.assertEqual(len(missing), 2)
            self.assertTrue(any("scripts/missing.py" in f.message for f in missing))
            self.assertTrue(any("scripts/also_missing.py" in f.message for f in missing))
            self.assertFalse(any("scripts/present" in f.message for f in missing))
            self.assertFalse(any("scripts/hooks" in f.message for f in missing))


if __name__ == "__main__":
    unittest.main()
