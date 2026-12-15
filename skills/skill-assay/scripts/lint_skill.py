#!/usr/bin/env python3
"""Deterministic static linter for portable Agent Skills (Python 3.8+ stdlib).

Validates Agent Skills specification compliance, progressive-disclosure hygiene,
portability across repository hosts (Antigravity, Claude Code, Cursor, Codex,
OpenCode, Pi), and basic security guardrails.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

# Specification and repository thresholds (agentskills.io + skill-assay).
MAX_NAME_LENGTH = 64
MAX_DESCRIPTION_LENGTH = 1024
MIN_DESCRIPTION_LENGTH = 20
MAX_COMPATIBILITY_LENGTH = 500
MAX_SKILL_BODY_LINES = 500
LONG_REFERENCE_LINES = 100
TOC_SCAN_LINES = 40

SPEC_KEYS = frozenset(
    {
        "name",
        "description",
        "license",
        "compatibility",
        "metadata",
        "allowed-tools",
    }
)

# Extensions recognized across the six hosts tracked in this repository.
KNOWN_HOST_EXTENSION_KEYS = frozenset(
    {
        "disable-model-invocation",
        "user-invocable",
        "context",
        "agent",
        "model",
        "argument-hint",
        "hooks",
    }
)

VALID_NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
TOP_LEVEL_KEY_RE = re.compile(r"^([A-Za-z0-9_-]+)\s*:(.*)$")
FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})\s*([A-Za-z0-9_+-]*)")
MD_LINK_RE = re.compile(r"(!?)\[[^\]]*\]\(([^)]+)\)")
TOC_HEADING_RE = re.compile(
    r"^\s*#{1,3}\s+(?:table\s+of\s+contents|contents|toc|目录)\b", re.IGNORECASE
)
TOC_ANCHOR_RE = re.compile(r"^\s*[-*]\s+\[[^\]]+\]\(#[^)]+\)")

TEXT_SUFFIXES = frozenset(
    {
        ".md",
        ".py",
        ".sh",
        ".json",
        ".yaml",
        ".yml",
        ".txt",
        ".toml",
        ".csv",
        ".js",
        ".ts",
        ".mjs",
    }
)
LF_REQUIRED_SUFFIXES = frozenset({".md", ".py", ".sh", ".json", ".yaml", ".yml"})
WINDOWS_FENCE_LANGS = frozenset({"powershell", "pwsh", "ps1", "bat", "cmd", "dos"})

PERSONAL_PATH_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    (
        "Windows user directory path",
        re.compile(r"(?<![A-Za-z0-9_])[A-Za-z]:[/\\]Users[/\\](?!<)[A-Za-z0-9._-]+"),
    ),
    (
        "macOS user directory path",
        re.compile(r"(?<![A-Za-z0-9_:])/Users/(?!<)[A-Za-z0-9._-]+"),
    ),
    (
        "Linux user directory path",
        re.compile(r"(?<![A-Za-z0-9_:])/home/(?!<)[A-Za-z0-9._-]+"),
    ),
    (
        "Windows drive path",
        re.compile(r"(?<![A-Za-z0-9_])[A-Za-z]:\\(?!<)[A-Za-z0-9._-]"),
    ),
)

SECRET_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("Anthropic API key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}\b")),
    ("OpenAI-style secret key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}\b")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("AWS access key ID", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    (
        "Private key block",
        re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----"),
    ),
)

WINDOWS_REL_PATH_RE = re.compile(
    r"(?:(?<=[\s(`'\"])|^)(?:\.\\)?(?:scripts|references|assets|evals)\\[A-Za-z0-9._\\-]+"
)
INLINE_SCRIPT_REF_RE = re.compile(
    r"(?:(?<=[\s(`'\"])|^)"
    r"(?:(?:\.[/\\])(scripts[/\\][A-Za-z0-9._/-]+)"
    r"|(scripts[/\\][A-Za-z0-9._/-]+\.[A-Za-z0-9]{1,6}))"
)

EPHEMERAL_DIR_RE = re.compile(r"^(?:iteration-\d+|.+-workspace)$", re.IGNORECASE)


@dataclass
class Finding:
    severity: str  # "ERROR" | "WARN"
    rule: str
    path: str
    line: Optional[int]
    message: str
    hint: str


def _rel_posix(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def _unquote_yaml_scalar(raw: str) -> str:
    value = raw.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        inner = value[1:-1]
        if value[0] == '"':
            inner = (
                inner.replace('\\"', '"')
                .replace("\\n", "\n")
                .replace("\\\\", "\\")
            )
        else:
            inner = inner.replace("''", "'")
        return inner
    return value


def parse_frontmatter(
    lines: Sequence[str],
) -> Tuple[Optional[Dict[str, Tuple[str, int, bool]]], int, List[Finding]]:
    """Parse top-level YAML frontmatter keys using stdlib only.

    Returns (fields_map, body_start_line_1based, findings).
    Each entry in fields_map is (value, line_number, is_multiline).
    """
    findings: List[Finding] = []
    if not lines or lines[0].strip() != "---":
        findings.append(
            Finding(
                severity="ERROR",
                rule="frontmatter-missing",
                path="SKILL.md",
                line=1,
                message="SKILL.md must start with YAML frontmatter delimited by '---' on line 1.",
                hint="Add a YAML header with required `name` and `description` fields at line 1.",
            )
        )
        return None, 1, findings

    closing_idx: Optional[int] = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            closing_idx = idx
            break

    if closing_idx is None:
        findings.append(
            Finding(
                severity="ERROR",
                rule="frontmatter-unclosed",
                path="SKILL.md",
                line=1,
                message="YAML frontmatter opening '---' is never closed.",
                hint="Add a closing '---' line after the frontmatter fields.",
            )
        )
        return None, 1, findings

    fields: Dict[str, Tuple[str, int, bool]] = {}
    i = 1
    while i < closing_idx:
        line = lines[i]
        line_no = i + 1
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            i += 1
            continue

        if "\t" in line[: len(line) - len(line.lstrip(" \t"))]:
            findings.append(
                Finding(
                    severity="ERROR",
                    rule="frontmatter-tabs",
                    path="SKILL.md",
                    line=line_no,
                    message="Tab indentation is invalid in YAML frontmatter.",
                    hint="Replace leading tabs with spaces in the YAML frontmatter.",
                )
            )
            i += 1
            continue

        # Skip indented child lines belonging to nested mappings/lists.
        if line[0].isspace():
            i += 1
            continue

        match = TOP_LEVEL_KEY_RE.match(line)
        if not match:
            findings.append(
                Finding(
                    severity="ERROR",
                    rule="frontmatter-syntax",
                    path="SKILL.md",
                    line=line_no,
                    message=f"Malformed frontmatter line: {stripped!r}",
                    hint="Use valid `key: value` YAML syntax at the top level.",
                )
            )
            i += 1
            continue

        key = match.group(1)
        rest = match.group(2).strip()
        if rest in ("|", "|-", "|+", ">", ">-", ">+"):
            block_lines: List[str] = []
            j = i + 1
            while j < closing_idx:
                next_line = lines[j]
                if next_line.strip() == "" or next_line[0].isspace():
                    block_lines.append(next_line.strip())
                    j += 1
                else:
                    break
            non_empty = [ln for ln in block_lines if ln]
            joiner = "\n" if rest.startswith("|") else " "
            value = joiner.join(non_empty).strip()
            fields[key] = (value, line_no, "\n" in value)
            i = j
            continue

        if rest == "":
            # Nested mapping or list block; preserve raw child summary and advance.
            child_lines: List[str] = []
            j = i + 1
            while j < closing_idx:
                next_line = lines[j]
                if next_line.strip() == "" or next_line[0].isspace():
                    if next_line.strip():
                        child_lines.append(next_line.strip())
                    j += 1
                else:
                    break
            fields[key] = ("\n".join(child_lines), line_no, len(child_lines) > 1)
            i = j
            continue

        value = _unquote_yaml_scalar(rest)
        fields[key] = (value, line_no, "\n" in value)
        i += 1

    return fields, closing_idx + 2, findings


def _iter_unquoted_md_lines(lines: Sequence[str], skip_langs: Iterable[str] = ()) -> Iterable[Tuple[int, str]]:
    """Yield (1-based line_no, line) outside fenced code blocks (or all code blocks)."""
    in_fence = False
    fence_marker = ""
    fence_lang = ""
    skip_set = frozenset(lang.lower() for lang in skip_langs)
    skip_all_fences = not skip_set

    for idx, line in enumerate(lines, start=1):
        fence_match = FENCE_RE.match(line)
        if fence_match:
            marker = fence_match.group(1)
            lang = fence_match.group(2).lower()
            if not in_fence:
                in_fence = True
                fence_marker = marker[0] * len(marker)
                fence_lang = lang
                continue
            if line.strip().startswith(fence_marker[0] * len(fence_marker)) and not lang:
                in_fence = False
                fence_marker = ""
                fence_lang = ""
                continue

        if in_fence:
            if skip_all_fences or fence_lang in skip_set:
                continue
        yield idx, line


def _extract_relative_md_links(lines: Sequence[str]) -> List[Tuple[int, str]]:
    """Extract (line_no, relative_target_path) links outside fenced code blocks."""
    links: List[Tuple[int, str]] = []
    for line_no, line in _iter_unquoted_md_lines(lines):
        # Strip inline code spans so literal examples like `[x](y)` do not count.
        scrubbed = re.sub(r"`[^`]*`", "", line)
        for match in MD_LINK_RE.finditer(scrubbed):
            raw_target = match.group(2).strip()
            if not raw_target:
                continue
            # Strip optional Markdown link title: (path "title")
            target = raw_target.split()[0].strip("<>")
            if (
                target.startswith("#")
                or target.startswith("<")
                or re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", target)
                or "<" in target
                or ">" in target
            ):
                continue
            path_part = target.split("#", 1)[0].split("?", 1)[0]
            if path_part:
                links.append((line_no, path_part))
    return links


def _check_text_file_hygiene(
    file_path: Path, skill_dir: Path, findings: List[Finding]
) -> Optional[Tuple[str, List[str]]]:
    rel = _rel_posix(file_path, skill_dir)
    try:
        raw = file_path.read_bytes()
    except OSError as exc:
        findings.append(
            Finding(
                severity="ERROR",
                rule="file-unreadable",
                path=rel,
                line=None,
                message=f"Could not read file: {exc}",
                hint="Verify file permissions and path integrity.",
            )
        )
        return None

    has_bom = raw.startswith(b"\xef\xbb\xbf")
    if has_bom:
        findings.append(
            Finding(
                severity="WARN",
                rule="utf8-bom",
                path=rel,
                line=1,
                message="File contains a UTF-8 BOM.",
                hint="Re-save as UTF-8 without BOM to avoid YAML and shell parser issues.",
            )
        )
        raw = raw[3:]

    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        findings.append(
            Finding(
                severity="ERROR",
                rule="invalid-utf8",
                path=rel,
                line=None,
                message=f"File is not valid UTF-8 ({exc}).",
                hint="Convert the file to UTF-8 encoding.",
            )
        )
        return None

    suffix = file_path.suffix.lower()
    if suffix in LF_REQUIRED_SUFFIXES:
        if "\r\n" in text:
            findings.append(
                Finding(
                    severity="WARN",
                    rule="line-ending-crlf",
                    path=rel,
                    line=None,
                    message="File uses CRLF line endings instead of LF.",
                    hint="Convert line endings to LF for cross-platform compatibility.",
                )
            )
        if text and not text.endswith("\n"):
            findings.append(
                Finding(
                    severity="WARN",
                    rule="missing-final-newline",
                    path=rel,
                    line=len(text.splitlines()),
                    message="File is missing a trailing newline.",
                    hint="Add a single LF newline at the end of the file.",
                )
            )

    lines = text.splitlines()
    for line_no, line in enumerate(lines, start=1):
        for label, pattern in PERSONAL_PATH_PATTERNS:
            if pattern.search(line):
                findings.append(
                    Finding(
                        severity="ERROR",
                        rule="hardcoded-personal-path",
                        path=rel,
                        line=line_no,
                        message=f"Detected {label} in portable skill file.",
                        hint="Replace machine-specific paths with relative paths or placeholders like <SKILL_DIR> / <WORKSPACE_DIR>.",
                    )
                )
                break

        for label, pattern in SECRET_PATTERNS:
            if pattern.search(line):
                findings.append(
                    Finding(
                        severity="ERROR",
                        rule="hardcoded-secret",
                        path=rel,
                        line=line_no,
                        message=f"Detected potential hardcoded {label}.",
                        hint="Remove credentials from the skill package and pass secrets via environment variables at runtime.",
                    )
                )
                break

    if suffix == ".md":
        for line_no, line in _iter_unquoted_md_lines(lines, skip_langs=WINDOWS_FENCE_LANGS):
            if WINDOWS_REL_PATH_RE.search(line):
                findings.append(
                    Finding(
                        severity="WARN",
                        rule="windows-backslash-path",
                        path=rel,
                        line=line_no,
                        message="Relative skill path uses Windows backslashes ('\\').",
                        hint="Use POSIX forward slashes ('/') so paths work on macOS, Linux, and Windows.",
                    )
                )

    return text, lines


def lint_skill_dir(skill_dir: Path, include_tests: bool = False) -> List[Finding]:
    findings: List[Finding] = []
    if not skill_dir.exists() or not skill_dir.is_dir():
        findings.append(
            Finding(
                severity="ERROR",
                rule="invalid-skill-dir",
                path=skill_dir.as_posix(),
                line=None,
                message=f"Skill directory does not exist or is not a directory: {skill_dir}",
                hint="Pass a valid skill directory containing SKILL.md.",
            )
        )
        return findings

    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        findings.append(
            Finding(
                severity="ERROR",
                rule="missing-skill-md",
                path="SKILL.md",
                line=None,
                message="Required SKILL.md file is missing in the skill root.",
                hint="Create SKILL.md with YAML frontmatter (`name`, `description`) and instructions.",
            )
        )
        return findings

    skill_parsed = _check_text_file_hygiene(skill_md, skill_dir, findings)
    if skill_parsed is None:
        return findings

    _, skill_lines = skill_parsed
    if len(skill_lines) > MAX_SKILL_BODY_LINES:
        findings.append(
            Finding(
                severity="WARN",
                rule="body-too-long",
                path="SKILL.md",
                line=len(skill_lines),
                message=f"SKILL.md has {len(skill_lines)} lines (recommended <= {MAX_SKILL_BODY_LINES}).",
                hint="Keep SKILL.md concise and move branch-only details into one-hop files under references/.",
            )
        )

    fields, _, fm_findings = parse_frontmatter(skill_lines)
    findings.extend(fm_findings)

    if fields is not None:
        _validate_frontmatter_fields(fields, skill_dir, findings)

    # Validate relative Markdown links in SKILL.md.
    skill_dir_resolved = skill_dir.resolve()
    for line_no, target in _extract_relative_md_links(skill_lines):
        resolved = (skill_dir / target).resolve()
        try:
            resolved.relative_to(skill_dir_resolved)
            within_skill = True
        except ValueError:
            within_skill = False

        if not within_skill:
            findings.append(
                Finding(
                    severity="ERROR",
                    rule="link-escapes-skill",
                    path="SKILL.md",
                    line=line_no,
                    message=f"Relative link '{target}' points outside the skill directory.",
                    hint="Keep bundled resources self-contained inside the skill directory.",
                )
            )
        elif not resolved.exists():
            findings.append(
                Finding(
                    severity="ERROR",
                    rule="broken-relative-link",
                    path="SKILL.md",
                    line=line_no,
                    message=f"Relative link '{target}' does not exist.",
                    hint="Fix the path or create the missing bundled file.",
                )
            )

    # Validate inline script references (e.g., `scripts/check.py` or `scripts\check.py`)
    # outside fenced code blocks so missing bundled scripts are caught even when not Markdown links.
    seen_script_refs = set()
    for line_no, line in _iter_unquoted_md_lines(skill_lines):
        # Skip Markdown link targets already validated above and placeholder paths.
        no_md_links = MD_LINK_RE.sub("", line)
        for match in INLINE_SCRIPT_REF_RE.finditer(no_md_links):
            raw_ref = match.group(1) or match.group(2)
            norm_ref = raw_ref.replace("\\", "/").rstrip(".,;:)")
            if not norm_ref or norm_ref.endswith("/") or "<" in norm_ref or ">" in norm_ref:
                continue
            if norm_ref in seen_script_refs:
                continue
            seen_script_refs.add(norm_ref)
            resolved = (skill_dir / norm_ref).resolve()
            try:
                resolved.relative_to(skill_dir_resolved)
                within_skill = True
            except ValueError:
                within_skill = False
            if within_skill and not resolved.exists():
                findings.append(
                    Finding(
                        severity="ERROR",
                        rule="missing-referenced-script",
                        path="SKILL.md",
                        line=line_no,
                        message=f"Referenced bundled script '{norm_ref}' does not exist.",
                        hint="Create the missing script under scripts/ or fix the referenced path in SKILL.md.",
                    )
                )

    # Scan remaining files inside the skill directory.
    refs_dir = skill_dir / "references"
    for item in sorted(skill_dir.rglob("*")):
        rel_parts = item.relative_to(skill_dir).parts
        if any(part.startswith(".") or part == "__pycache__" for part in rel_parts):
            continue
        if not include_tests and rel_parts and rel_parts[0] == "tests":
            continue

        if item.is_dir():
            if EPHEMERAL_DIR_RE.match(item.name):
                findings.append(
                    Finding(
                        severity="WARN",
                        rule="ephemeral-eval-artifact",
                        path=_rel_posix(item, skill_dir),
                        line=None,
                        message=f"Ephemeral eval workspace directory '{item.name}' is inside the skill folder.",
                        hint="Store iteration logs and run outputs in an external scratch directory (<SCRATCH_DIR>).",
                    )
                )
            continue

        if item == skill_md:
            continue

        if item.suffix.lower() == ".jsonl":
            findings.append(
                Finding(
                    severity="WARN",
                    rule="ephemeral-eval-artifact",
                    path=_rel_posix(item, skill_dir),
                    line=None,
                    message="Trace file (*.jsonl) found inside the distributable skill directory.",
                    hint="Move ephemeral run traces to an external scratch workspace.",
                )
            )

        if item.suffix.lower() not in TEXT_SUFFIXES:
            continue

        parsed = _check_text_file_hygiene(item, skill_dir, findings)
        if parsed is None:
            continue
        _, ref_lines = parsed

        # Progressive-disclosure checks specific to references/*.md.
        if refs_dir.is_dir() and item.suffix.lower() == ".md":
            try:
                item.relative_to(refs_dir)
                in_refs = True
            except ValueError:
                in_refs = False
            if in_refs:
                _check_reference_doc(item, ref_lines, refs_dir, skill_dir, findings)

    return findings


def _validate_frontmatter_fields(
    fields: Dict[str, Tuple[str, int, bool]],
    skill_dir: Path,
    findings: List[Finding],
) -> None:
    if "name" not in fields or not fields["name"][0].strip():
        findings.append(
            Finding(
                severity="ERROR",
                rule="name-missing",
                path="SKILL.md",
                line=fields["name"][1] if "name" in fields else 1,
                message="Required frontmatter field 'name' is missing or empty.",
                hint=f"Set `name: {skill_dir.name}` in YAML frontmatter.",
            )
        )
    else:
        name_val, name_line, _ = fields["name"]
        if len(name_val) > MAX_NAME_LENGTH:
            findings.append(
                Finding(
                    severity="ERROR",
                    rule="name-too-long",
                    path="SKILL.md",
                    line=name_line,
                    message=f"Frontmatter `name` is {len(name_val)} chars (max {MAX_NAME_LENGTH}).",
                    hint="Shorten `name` to <= 64 lowercase hyphenated characters.",
                )
            )
        if not VALID_NAME_RE.match(name_val):
            findings.append(
                Finding(
                    severity="ERROR",
                    rule="name-invalid",
                    path="SKILL.md",
                    line=name_line,
                    message=f"Frontmatter `name` '{name_val}' must be lowercase alphanumeric with single hyphens.",
                    hint="Use pattern `a-z`, `0-9`, and single `-` (no uppercase, leading/trailing `-`, or `--`).",
                )
            )
        if name_val != skill_dir.name:
            findings.append(
                Finding(
                    severity="ERROR",
                    rule="name-dir-mismatch",
                    path="SKILL.md",
                    line=name_line,
                    message=f"Frontmatter `name` '{name_val}' does not match parent directory '{skill_dir.name}'.",
                    hint=f"Rename the directory to '{name_val}' or update `name` to '{skill_dir.name}'.",
                )
            )

    if "description" not in fields or not fields["description"][0].strip():
        findings.append(
            Finding(
                severity="ERROR",
                rule="description-missing",
                path="SKILL.md",
                line=fields["description"][1] if "description" in fields else 1,
                message="Required frontmatter field 'description' is missing or empty.",
                hint="Describe both what the skill does and when to trigger it (1-1024 chars).",
            )
        )
    else:
        desc_val, desc_line, is_multiline = fields["description"]
        if len(desc_val) > MAX_DESCRIPTION_LENGTH:
            findings.append(
                Finding(
                    severity="ERROR",
                    rule="description-too-long",
                    path="SKILL.md",
                    line=desc_line,
                    message=f"Frontmatter `description` is {len(desc_val)} chars (max {MAX_DESCRIPTION_LENGTH}).",
                    hint="Trim `description` under 1024 chars and front-load core intent words.",
                )
            )
        elif len(desc_val) < MIN_DESCRIPTION_LENGTH:
            findings.append(
                Finding(
                    severity="WARN",
                    rule="description-too-short",
                    path="SKILL.md",
                    line=desc_line,
                    message=f"Frontmatter `description` is very short ({len(desc_val)} chars).",
                    hint="Include both the core capability and concrete trigger conditions so routing is reliable.",
                )
            )
        if is_multiline:
            findings.append(
                Finding(
                    severity="WARN",
                    rule="description-multiline",
                    path="SKILL.md",
                    line=desc_line,
                    message="Frontmatter `description` spans multiple lines.",
                    hint="Prefer a concise single-line imperative description with key triggers front-loaded.",
                )
            )

    if "compatibility" in fields:
        compat_val, compat_line, _ = fields["compatibility"]
        if len(compat_val) > MAX_COMPATIBILITY_LENGTH:
            findings.append(
                Finding(
                    severity="ERROR",
                    rule="compatibility-too-long",
                    path="SKILL.md",
                    line=compat_line,
                    message=f"Frontmatter `compatibility` is {len(compat_val)} chars (max {MAX_COMPATIBILITY_LENGTH}).",
                    hint="Keep `compatibility` <= 500 characters.",
                )
            )

    if "allowed-tools" in fields:
        _, tools_line, _ = fields["allowed-tools"]
        findings.append(
            Finding(
                severity="WARN",
                rule="allowed-tools-audit",
                path="SKILL.md",
                line=tools_line,
                message="`allowed-tools` is experimental and pre-approves tools on supporting hosts.",
                hint="Verify least-privilege tool scope and do not rely on `allowed-tools` as a cross-host security boundary.",
            )
        )

    for key, (_, key_line, _) in fields.items():
        if key not in SPEC_KEYS and key not in KNOWN_HOST_EXTENSION_KEYS:
            findings.append(
                Finding(
                    severity="WARN",
                    rule="unknown-frontmatter-key",
                    path="SKILL.md",
                    line=key_line,
                    message=f"Unrecognized frontmatter key '{key}'.",
                    hint="Stick to Agent Skills spec fields or verified host extensions (see references/host-portability.md).",
                )
            )


def _check_reference_doc(
    ref_file: Path,
    ref_lines: Sequence[str],
    refs_dir: Path,
    skill_dir: Path,
    findings: List[Finding],
) -> None:
    rel = _rel_posix(ref_file, skill_dir)
    if len(ref_lines) > LONG_REFERENCE_LINES:
        head = ref_lines[:TOC_SCAN_LINES]
        has_toc = any(TOC_HEADING_RE.match(ln) for ln in head) or (
            sum(1 for ln in head if TOC_ANCHOR_RE.match(ln)) >= 2
        )
        if not has_toc:
            findings.append(
                Finding(
                    severity="WARN",
                    rule="long-reference-missing-toc",
                    path=rel,
                    line=1,
                    message=f"Reference file has {len(ref_lines)} lines (>{LONG_REFERENCE_LINES}) without a top TOC.",
                    hint="Add a `## Contents` section with anchor links near the top so agents can jump directly.",
                )
            )

    refs_resolved = refs_dir.resolve()
    for line_no, target in _extract_relative_md_links(ref_lines):
        resolved = (ref_file.parent / target).resolve()
        if resolved.suffix.lower() == ".md" and resolved != ref_file.resolve():
            try:
                resolved.relative_to(refs_resolved)
                chains_into_refs = True
            except ValueError:
                chains_into_refs = False
            if chains_into_refs:
                findings.append(
                    Finding(
                        severity="WARN",
                        rule="chained-reference-link",
                        path=rel,
                        line=line_no,
                        message=f"Reference doc links to another reference doc '{target}' (exceeds one-hop depth).",
                        hint="Link all reference docs directly from SKILL.md instead of chaining references.",
                    )
                )


def _format_human_report(
    results: Sequence[Tuple[Path, List[Finding]]], strict: bool
) -> Tuple[str, int]:
    lines: List[str] = []
    exit_code = 0

    for skill_dir, findings in results:
        errors = [f for f in findings if f.severity == "ERROR"]
        warnings = [f for f in findings if f.severity == "WARN"]
        failed = bool(errors) or (strict and bool(warnings))
        if failed:
            exit_code = 1
        status = "FAIL" if failed else "PASS"
        lines.append(
            f"LINT {status}: {skill_dir.as_posix()} (errors={len(errors)}, warnings={len(warnings)})"
        )
        for f in findings:
            loc = f"{f.path}:{f.line}" if f.line is not None else f.path
            lines.append(f"  [{f.severity:<5}] {f.rule} ({loc}): {f.message}")
            lines.append(f"          HINT: {f.hint}")

    return "\n".join(lines), exit_code


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Static validator and portability linter for Agent Skills."
    )
    parser.add_argument(
        "skill_dirs",
        nargs="+",
        help="Path(s) to one or more skill directories containing SKILL.md.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Treat warnings as failures (exit code 1).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit machine-readable JSON output.",
    )
    parser.add_argument(
        "--include-tests",
        action="store_true",
        help="Also scan tests/ subdirectories for portability and secret hygiene.",
    )
    args = parser.parse_args(argv)

    results: List[Tuple[Path, List[Finding]]] = []
    for raw_dir in args.skill_dirs:
        path = Path(raw_dir)
        findings = lint_skill_dir(path, include_tests=args.include_tests)
        results.append((path, findings))

    if args.as_json:
        payload = []
        exit_code = 0
        for skill_dir, findings in results:
            errors = sum(1 for f in findings if f.severity == "ERROR")
            warnings = sum(1 for f in findings if f.severity == "WARN")
            failed = errors > 0 or (args.strict and warnings > 0)
            if failed:
                exit_code = 1
            payload.append(
                {
                    "skill_dir": skill_dir.as_posix(),
                    "passed": not failed,
                    "errors": errors,
                    "warnings": warnings,
                    "findings": [asdict(f) for f in findings],
                }
            )
        print(json.dumps(payload if len(payload) > 1 else payload[0], indent=2))
        return exit_code

    report, exit_code = _format_human_report(results, strict=args.strict)
    print(report)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
