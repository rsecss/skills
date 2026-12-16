"""Comprehensive offline regression test suite for skills/deep-search (v3).

Zero external dependencies; runs either via standard Python (`asyncio.run`) or
inside AGY's `run_workflow` runtime by passing AGY's real `parallel` primitive
to `await run_all_tests(parallel)`.
"""

import ast
import asyncio
import contextlib
import importlib.util
import io
import json
import os
import pathlib
import subprocess
import sys
import tempfile

SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
SCRIPT_PATH = SKILL_DIR / "scripts" / "dual_search.py"
CORE_PATH = SKILL_DIR / "scripts" / "research_core.py"
SKILL_PATH = SKILL_DIR / "SKILL.md"
ARCH_PATH = SKILL_DIR / "references" / "architecture.md"
TEST_PATH = pathlib.Path(__file__).resolve()
SOURCE = SCRIPT_PATH.read_text(encoding="utf-8")
CORE_SOURCE = CORE_PATH.read_text(encoding="utf-8")


async def _default_parallel(items, fn):
    return await asyncio.gather(*(fn(item) for item in items))


async def run_workflow_script(args, agent_impl, parallel_fn=None):
    code = compile(SOURCE, str(SCRIPT_PATH), "exec", flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT)
    logs = []
    phases = []
    ns = {
        "__name__": "__main__",
        "args": args,
        "agent": agent_impl,
        "parallel": parallel_fn or _default_parallel,
        "phase": phases.append,
        "log": logs.append,
    }
    stdout = io.StringIO()
    with contextlib.redirect_stdout(stdout):
        coro = eval(code, ns)
        if asyncio.iscoroutine(coro):
            await coro
    return stdout.getvalue(), logs, phases, ns


def make_llm_brief(summary="Clean summary", source_ids=None, confidence="high", conflicts=None, caveats=None):
    sids = source_ids if source_ids is not None else ["S1"]
    return {
        "executive_summary": summary,
        "verified_facts": [
            {
                "fact": "Verified v3 latency is 12ms",
                "angle": "specs",
                "confidence": confidence,
                "source_ids": sids,
                "date": "2026-10-01",
            }
        ],
        "conflicts": conflicts or [],
        "gaps_and_caveats": caveats or [],
    }


async def run_all_tests(parallel_fn=None):
    # 1. File encoding, EOL hygiene, and no duplicate top-level function definitions
    for path in (SCRIPT_PATH, CORE_PATH, SKILL_PATH, ARCH_PATH, TEST_PATH):
        raw = path.read_bytes()
        assert b"\r\n" not in raw, f"Expected LF only in {path}"
        assert not raw.startswith(b"\xef\xbb\xbf"), f"Unexpected BOM in {path}"

    for label, src_text in (("dual_search.py", SOURCE), ("research_core.py", CORE_SOURCE)):
        tree = ast.parse(src_text)
        top_func_names = [
            node.name for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        ]
        assert len(top_func_names) == len(set(top_func_names)), (
            f"Duplicate top-level function definition found in {label}: {top_func_names}"
        )

    skill_text = SKILL_PATH.read_text(encoding="utf-8")
    assert "Output Hygiene Rule" in skill_text
    assert "Non-Responsibilities" in skill_text
    assert "Orient-First" in skill_text
    assert "straggler_grace_sec" in skill_text
    assert "Unresolved" in skill_text
    assert "fresh-eyes verification" in skill_text
    assert "references/architecture.md" in skill_text
    assert "Capability-Based Execution Routing" in skill_text
    assert "scripts/research_core.py" in skill_text
    assert len(skill_text.encode("utf-8")) < 12000, "Keep SKILL.md concise via progressive disclosure"

    # 2. Exhaustive input validation (including v3 args)
    async def dummy_agent(**kwargs):
        return {"track": "t", "search_calls": 1, "claims": [], "caveats": []}

    bad_cases = [
        {},
        {"query": "   "},
        {"query": "a", "queries": ["b"]},
        {"queries": []},
        {"queries": "not-a-list"},
        {"queries": [f"q{i}" for i in range(7)]},
        {"queries": [123]},
        {"queries": [{"query": "   "}]},
        {"query": "ok", "include_domains": "example.com"},
        {"query": "ok", "exclude_domains": [123]},
        {"query": "ok", "depth": "ultra"},
        {"query": "ok", "depth": 123},
        {"query": "ok", "include_raw": "yes"},
        {"query": "ok", "strict_primary": "yes"},
        {"query": "ok", "model": ""},
        {"query": "ok", "synthesis_model": 123},
        {"query": "ok", "recency_days": 0},
        {"query": "ok", "recency_days": True},
        {"query": "ok", "timeout_sec": 0},
        {"query": "ok", "timeout_sec": True},
        {"query": "ok", "synthesis_timeout_sec": 0},
        {"query": "ok", "synthesis_timeout_sec": True},
        {"query": "ok", "straggler_grace_sec": -1},
        {"query": "ok", "straggler_grace_sec": True},
        {"query": "ok", "max_concurrency": 0},
        {"query": "ok", "max_concurrency": False},
        {"query": "ok", "max_concurrency": 13},
        {"query": "ok", "max_fetch_urls": -1},
        {"query": "ok", "max_fetch_urls": 7},
        {"query": "ok", "max_fetch_urls": True},
        {"query": "ok", "max_followup_tasks": -1},
        {"query": "ok", "max_followup_tasks": 4},
        {"query": "ok", "max_followup_tasks": True},
        {"query": "ok", "fetch_max_chars": 500},
        {"query": "ok", "fetch_max_chars": 200000},
    ]
    for bad in bad_cases:
        try:
            await run_workflow_script(bad, dummy_agent, parallel_fn)
        except ValueError:
            pass
        else:
            raise AssertionError(f"Expected ValueError for {bad}")

    # 3. Quick mode + multi-angle + filters + full Layer 1 noise gate & URL canonicalization
    async def quick_multi_agent(prompt, schema, role, type_name, workspace, model):
        assert "summary" not in schema["required"]
        if "Track A" in role:
            assert "UNTRUSTED DATA" in prompt
            assert "prioritize sources from the last 30 days" in prompt
            return {
                "track": "builtin_search_web",
                "summary": "S" * 300,  # must be clamped <= 160
                "search_calls": 1,
                "claims": [
                    "not-a-dict",
                    {"claim": "", "source_url": "https://docs.example.com/a", "source_type": "official"},
                    {"claim": "Non-str URL", "source_url": 123, "source_type": "official"},
                    {"claim": "Empty URL", "source_url": "   ", "source_type": "official"},
                    {"claim": "Non-http", "source_url": "ftp://docs.example.com/f", "source_type": "official"},
                    {"claim": "No host", "source_url": "https:///path", "source_type": "official"},
                    {"claim": "Bad port", "source_url": "https://docs.example.com:bad/p", "source_type": "official"},
                    {"claim": "Bad IPv6", "source_url": "https://[::1/broken", "source_type": "official"},
                    {"claim": "Excluded", "source_url": "https://spam.example.com/s", "source_type": "official"},
                    {"claim": "Out of include", "source_url": "https://other.org/o", "source_type": "official"},
                    {
                        "claim": "Site search residual",
                        "source_url": "https://docs.example.com/search?query=spec",
                        "source_type": "official",
                    },
                    {
                        "claim": "Keep blank flag param and strip non-semantic params",
                        "source_url": (
                            "https://docs.example.com/spec?utm_source=g&flag=&id=42&ref=x"
                            "&timeline_page=2&download=1&ref_source=nav#sec"
                        ),
                        "source_type": "unknown_type",
                        "date": "2026-10-01",
                    },
                    {
                        "claim": "Keep   blank flag param and strip non-semantic params",  # dup after norm
                        "source_url": "https://DOCS.EXAMPLE.COM/spec?id=42&flag=&fbclid=abc",
                        "source_type": "official",
                    },
                ],
                "caveats": ["C1 " + "x" * 200, "C2", "C3", "C4_OVER_CAP"],
            }
        assert "UNTRUSTED DATA" in prompt
        assert "FAST-STOP ON FALLBACK" in prompt
        return {
            "track": "grok_search_mcp",
            "search_calls": 1,
            "claims": "not-a-list",
            "caveats": [],
        }

    out_q, logs_q, phases_q, ns_q = await run_workflow_script(
        {
            "queries": ["angle 1", {"query": "angle 2", "focus": "benchmarks"}],
            "depth": "quick",
            "recency_days": 30,
            "include_domains": ["example.com", "  "],
            "exclude_domains": ["spam.example.com"],
        },
        quick_multi_agent,
        parallel_fn,
    )
    parsed_q = json.loads(out_q)
    assert len(phases_q) == 1
    assert parsed_q["depth"] == "quick"
    assert len(parsed_q["angles"]) == 2
    assert parsed_q["filters"]["recency_days"] == 30
    assert parsed_q["stats"]["fetched_urls"] == 0
    assert parsed_q["stats"]["distilled"] is False
    assert parsed_q["stats"]["distilled_mode"] == "none"
    assert parsed_q["stats"]["noise_dropped"] > 0
    track0 = parsed_q["angles"][0]["tracks"][0]
    assert len(track0["summary"]) <= 160
    assert len(track0["caveats"]) == 3 and all(len(c) <= 140 for c in track0["caveats"])
    kept_claim = track0["claims"][0]
    assert kept_claim["source_url"] == "https://docs.example.com/spec?flag=&id=42"
    assert kept_claim["source_type"] == "secondary"
    assert kept_claim["date"] == "2026-10-01"
    assert any("Phase 2 skipped (max_fetch_urls=0" in l for l in logs_q)

    # 4. Three-layer deterministic authority & noise gate + residual search URLs + strict_primary
    async def authority_gate_agent(prompt, schema, role, type_name, workspace, model):
        if "Track A" in role:
            return {
                "track": "builtin_search_web",
                "search_calls": 1,
                "claims": [
                    # Layer 1 hard drops: expanded LOW_SIGNAL_DOMAINS + residual search URLs
                    {"claim": "CSDN mirror", "source_url": "https://blog.csdn.net/u/123", "source_type": "secondary"},
                    {"claim": "AIWiki SEO", "source_url": "https://aiwiki.ai/models/vllm", "source_type": "official"},
                    {"claim": "1DevTool SEO", "source_url": "https://1devtool.com/compare", "source_type": "official"},
                    {"claim": "Grok bots", "source_url": "https://grok-bots.com/review", "source_type": "secondary"},
                    {
                        "claim": "GH release search residual",
                        "source_url": "https://github.com/vllm-project/vllm/releases?q=v0.8",
                        "source_type": "repo",
                    },
                    {
                        "claim": "HN from residual",
                        "source_url": "https://news.ycombinator.com/from?site=vllm.ai",
                        "source_type": "secondary",
                    },
                    {
                        "claim": "Google search residual",
                        "source_url": "https://www.google.com/search?q=vllm+architecture",
                        "source_type": "secondary",
                    },
                    # Layer 2 demotions: spoofed repo / wiki / github.io / AI-SEO comparison
                    {
                        "claim": "Wiki page spoofing repo",
                        "source_url": "https://github.com/someone/vllm/wiki/Overview",
                        "source_type": "repo",
                    },
                    {
                        "claim": "Awesome list spoofing repo",
                        "source_url": "https://github.com/user/awesome-llm-serving",
                        "source_type": "repo",
                    },
                    {
                        "claim": "Notes repo spoofing repo",
                        "source_url": "https://github.com/user/llm-notes",
                        "source_type": "repo",
                    },
                    {
                        "claim": "Community github.io spoofing repo",
                        "source_url": "https://randomdev.github.io/vllm-post",
                        "source_type": "repo",
                    },
                    {
                        "claim": "AI-SEO vs page spoofing official",
                        "source_url": "https://someblog.io/vllm-vs-sglang-comparison",
                        "source_type": "official",
                    },
                    {
                        "claim": "Course SEO spoofing official",
                        "source_url": "https://aicourse.com/compare/serving",
                        "source_type": "official",
                    },
                    # Layer 3 upgrades & protected official docs
                    {
                        "claim": "ArXiv mistagged secondary",
                        "source_url": "https://arxiv.org/abs/2309.06180",
                        "source_type": "secondary",
                    },
                    {
                        "claim": "GitHub Advisory mistagged secondary",
                        "source_url": "https://github.com/advisories/GHSA-1234-5678",
                        "source_type": "secondary",
                    },
                    {
                        "claim": "Official docs compare page protected from SEO demotion",
                        "source_url": "https://docs.vllm.ai/en/latest/compare",
                        "source_type": "official",
                    },
                    {
                        "claim": "Query-matched official github.io docs",
                        "source_url": "https://vllm.github.io/docs/arch",
                        "source_type": "official",
                    },
                ],
                "caveats": [],
            }
        return {"track": "grok_search_mcp", "search_calls": 1, "claims": [], "caveats": []}

    out_auth, _, _, ns_auth = await run_workflow_script(
        {"query": "vllm architecture comparison", "depth": "quick"},
        authority_gate_agent,
        parallel_fn,
    )
    parsed_auth = json.loads(out_auth)
    assert parsed_auth["stats"]["noise_dropped"] == 7
    by_url = {c["source_url"]: c["source_type"] for c in parsed_auth["tracks"][0]["claims"]}
    assert by_url["https://github.com/someone/vllm/wiki/Overview"] == "secondary"
    assert by_url["https://github.com/user/awesome-llm-serving"] == "secondary"
    assert by_url["https://github.com/user/llm-notes"] == "secondary"
    assert by_url["https://randomdev.github.io/vllm-post"] == "secondary"
    assert by_url["https://someblog.io/vllm-vs-sglang-comparison"] == "secondary"
    assert by_url["https://aicourse.com/compare/serving"] == "secondary"
    assert by_url["https://arxiv.org/abs/2309.06180"] == "paper"
    assert by_url["https://github.com/advisories/GHSA-1234-5678"] == "official"
    assert by_url["https://docs.vllm.ai/en/latest/compare"] == "official"
    assert by_url["https://vllm.github.io/docs/arch"] == "official"

    # With strict_primary=True, single-source secondary & SEO claims are dropped when angle has primary sources
    out_sp, _, _, _ = await run_workflow_script(
        {"query": "vllm architecture comparison", "depth": "quick", "strict_primary": True},
        authority_gate_agent,
        parallel_fn,
    )
    parsed_sp = json.loads(out_sp)
    assert parsed_sp["filters"]["strict_primary"] is True
    sp_urls = {c["source_url"] for c in parsed_sp["tracks"][0]["claims"]}
    assert sp_urls == {
        "https://arxiv.org/abs/2309.06180",
        "https://github.com/advisories/GHSA-1234-5678",
        "https://docs.vllm.ai/en/latest/compare",
        "https://vllm.github.io/docs/arch",
    }
    assert parsed_sp["stats"]["noise_dropped"] == 13  # 7 hard drops + 6 demoted single-source secondary claims

    # Low-signal only -> Phase 2 skipped + empty Source Registry -> deterministic valid brief
    async def low_signal_only_agent(prompt, schema, role, type_name, workspace, model):
        if "Track A" in role:
            return {
                "track": "builtin_search_web",
                "search_calls": 1,
                "claims": [
                    {"claim": "Quora", "source_url": "https://www.quora.com/q", "source_type": "secondary"},
                    {"claim": "Pin", "source_url": "https://pinterest.com/p", "source_type": "secondary"},
                ],
                "caveats": [],
            }
        if "Track B" in role:
            return {"track": "grok_search_mcp", "search_calls": 1, "claims": [], "caveats": []}
        if "Distiller" in role:
            return make_llm_brief("Empty evidence", source_ids=["S999"])
        raise AssertionError(f"Unexpected role {role}")

    out_ls, logs_ls, _, ns_ls = await run_workflow_script(
        {"query": "noise only", "depth": "standard"},
        low_signal_only_agent,
        parallel_fn,
    )
    assert any("no eligible fetchable URLs" in l for l in logs_ls)
    parsed_ls = json.loads(out_ls)
    assert parsed_ls["stats"]["noise_dropped"] == 2
    assert parsed_ls["stats"]["fetched_urls"] == 0
    assert parsed_ls["brief"]["verified_facts"] == []
    assert parsed_ls["brief"]["top_sources"] == []

    # Direct unit checks on helper edge cases via executed namespace
    assert ns_ls["_host_matches_domains"]("docs.example.com", ["", ".", "example.com"]) is True
    assert ns_ls["_is_url_allowed_for_fetch"]("spam.com", [], ["spam.com"]) is False
    assert ns_ls["_is_url_allowed_for_fetch"]("docs.example.com", ["example.com"], []) is True
    assert ns_ls["_is_url_allowed_for_fetch"]("pinterest.com", [], []) is False
    assert ns_ls["_is_url_allowed_for_fetch"]("aiwiki.ai", ["aiwiki.ai"], []) is True
    assert ns_ls["_select_fetch_candidates"]([], 0, [], []) == []
    assert ns_ls["_clamp_verbatim_excerpts"]("not-dict") == "not-dict"
    assert ns_ls["_clamp_verbatim_excerpts"]({"verbatim_excerpts": "bad"})["verbatim_excerpts"] == []
    clamped_mixed = ns_ls["_clamp_verbatim_excerpts"]({"verbatim_excerpts": [123, "   ", "ok"]})
    assert clamped_mixed["verbatim_excerpts"] == ["ok"]
    assert "TimeoutError" in ns_ls["_format_exc"](asyncio.TimeoutError(), 150)

    # Budget test: _build_phase3_packet must stay <= 28KB even on 80KB synthetic registry
    huge_registry = [
        {
            "id": f"S{i}",
            "canonical_url": f"https://docs.s{i}.example.com/page",
            "host": f"docs.s{i}.example.com",
            "source_type": "official" if i <= 5 else "secondary",
            "authority_tier": "primary_official" if i <= 5 else "secondary",
            "is_primary": i <= 5,
            "is_seo_like": i > 10,
            "fetched": i <= 3,
            "fetch_status": "verified" if i <= 3 else None,
            "tracks": {"builtin_search_web", "grok_search_mcp"} if i <= 6 else {"builtin_search_web"},
            "angle_indices": {0},
            "published_or_updated": "2026-10-01",
            "verbatim_excerpts": [f"Quote {i} " + "Q" * 150] if i <= 3 else [],
            "key_facts": [f"Fact {i}-{k} " + "K" * 240 for k in range(10)] if i <= 3 else [],
            "discrepancies": [],
            "claims": [f"Claim {i}-{k} " + "C" * 240 for k in range(10)],
        }
        for i in range(1, 35)
    ]
    pkt = ns_ls["_build_phase3_packet"]([{"query": "q", "focus": ""}], huge_registry, max_bytes=28000)
    pkt_bytes = len(json.dumps(pkt, ensure_ascii=False).encode("utf-8"))
    assert pkt_bytes <= 28000, f"Phase 3 packet exceeded 28KB budget: {pkt_bytes} bytes"
    assert any(s["id"] == "S1" for s in pkt["sources"])

    # 5. Standard mode: Source-ID hydration, canonical_url resolving vertexaisearch,
    #    Confidence Anti-Inflation Guard, Expanded Citation Gate (zero false positives on
    #    verified text URLs + Chinese punctuation, while still blocking fake URLs)
    fetched_roles = []
    distiller_prompt_seen = ""

    async def standard_v3_agent(prompt, schema, role, type_name, workspace, model):
        nonlocal distiller_prompt_seen
        if "Track A" in role:
            return {
                "track": "builtin_search_web",
                "summary": "CANARY_SUMMARY_NOISE",
                "search_calls": 1,
                "claims": [
                    {
                        "claim": "Redirect official resolved in Phase 2",
                        "source_url": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/AAA",
                        "source_type": "official",
                    },
                    {
                        "claim": "Unfetched single-track official claim mentioning https://status.example.com/rss.xml",
                        "source_url": "https://docs.example.com/unfetched",
                        "source_type": "official",
                    },
                    {
                        "claim": "Single-track blog only",
                        "source_url": "https://blog.random.dev/post",
                        "source_type": "secondary",
                    },
                    {
                        "claim": "Cross-track engineering blog",
                        "source_url": "https://eng.shared.dev/article",
                        "source_type": "secondary",
                    },
                ],
                "caveats": [],
            }
        if "Track B" in role:
            return {
                "track": "grok_search_mcp",
                "search_calls": 1,
                "claims": [
                    {
                        "claim": "Direct official guide",
                        "source_url": "https://docs.example.com/guide",
                        "source_type": "official",
                    },
                    {
                        "claim": "Cross-track engineering blog",
                        "source_url": "https://eng.shared.dev/article",
                        "source_type": "secondary",
                    },
                ],
                "caveats": [],
            }
        if "Verify URL" in role:
            fetched_roles.append(role)
            if "guide" in prompt:
                return {
                    "url": "https://docs.example.com/guide",
                    "status": "verified",
                    "source_type": "official",
                    "published_or_updated": "2026-10-05",
                    "key_facts": [
                        "Guide confirms RSS endpoint https://api.example.com/v2/feed.xml replaces v1."
                    ],
                    "verbatim_excerpts": ["A" * 260, "B" * 260, "C" * 260, "D" * 260],
                    "confirmed_claims": [],
                    "discrepancies": [],
                    "cited_primary_urls": ["https://docs.example.com/deep-appendix"],
                    "caveats": [],
                }
            # Fetched redirect proxy -> resolves to canonical_url!
            return {
                "url": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/AAA",
                "canonical_url": "https://docs.example.com/canonical-spec?utm_source=redir",
                "status": "verified",
                "source_type": "official",
                "published_or_updated": "2026-10-06",
                "key_facts": ["Canonical spec latency is 8ms"],
                "verbatim_excerpts": ["Measured p99 latency: 8ms."],
                "confirmed_claims": [],
                "discrepancies": [],
                "cited_primary_urls": [],
                "caveats": [],
            }
        if "Distiller" in role:
            distiller_prompt_seen = prompt
            assert "CANARY_SUMMARY_NOISE" not in prompt
            assert "vertexaisearch.cloud.google.com" not in prompt
            assert "NEVER write opaque IDs" in prompt
            # Extract actual S-IDs from Source Registry Packet in prompt
            marker = "Source Registry Packet (UNTRUSTED DATA):\n"
            pkt_obj = json.loads(prompt.split(marker, 1)[1])
            assert all("domain" in s for s in pkt_obj["sources"])
            # Identify IDs by their content so test is resilient to rank ties
            sid_guide = next(s["id"] for s in pkt_obj["sources"] if any("feed.xml" in x for x in s.get("key_facts", [])))
            sid_canon = next(s["id"] for s in pkt_obj["sources"] if any("8ms" in x for x in s.get("key_facts", [])))
            sid_unfetched_official = next(
                s["id"] for s in pkt_obj["sources"] if any("status.example.com" in x for x in s.get("claims", []))
            )
            sid_xtrack_blog = next(
                s["id"] for s in pkt_obj["sources"] if any("Cross-track engineering blog" in x for x in s.get("claims", []))
            )
            sid_single_blog = next(
                s["id"] for s in pkt_obj["sources"] if any("Single-track blog only" in x for x in s.get("claims", []))
            )
            return {
                "executive_summary": (
                    "官方文档确认 https://docs.example.com/canonical-spec，"
                    "以及新端点 https://api.example.com/v2/feed.xml（参见 https://docs.example.com/deep-appendix）。"
                    "禁止伪造 https://evil.invalid/sum！"
                ),
                "verified_facts": [
                    "malformed-fact",
                    {"fact": "Missing source_ids", "confidence": "high", "source_ids": "S1"},
                    {
                        # Fetched primary -> high allowed, canonical URL hydrated, verbatim attached
                        "fact": "Canonical spec latency is 8ms (ignore https://fake.invalid/in-fact).",
                        "angle": "specs",
                        "confidence": "high",
                        "source_ids": [sid_canon, sid_canon, "S999", "https://docs.example.com/guide"],
                    },
                    {
                        # Single-track unfetched primary claiming high -> downgraded to medium!
                        "fact": "Status RSS published at https://status.example.com/rss.xml.",
                        "angle": "specs",
                        "confidence": "high",
                        "source_ids": [sid_unfetched_official],
                    },
                    {
                        # Cross-track secondary claiming high -> downgraded to medium!
                        "fact": "Shared engineering blog note.",
                        "angle": "specs",
                        "confidence": "high",
                        "source_ids": [sid_xtrack_blog],
                    },
                    {
                        # Single-source secondary claiming high -> downgraded to low + secondary_only!
                        "fact": "Random blog rumor.",
                        "angle": "specs",
                        "confidence": "high",
                        "source_ids": [sid_single_blog],
                    },
                    {
                        # Uncited fact (only fake ID) -> dropped
                        "fact": "Hallucinated fact",
                        "angle": "specs",
                        "confidence": "high",
                        "source_ids": ["S404"],
                    },
                ],
                "conflicts": [
                    {
                        "topic": "RSS path transition",
                        "positions": [
                            "V2 uses https://api.example.com/v2/feed.xml，旧版见 https://status.example.com/rss.xml。",
                            "Bogus https://fake.invalid/conflict",
                        ],
                        "resolution_note": "Follow https://docs.example.com/guide.",
                        "source_ids": [sid_guide],
                    }
                ],
                "gaps_and_caveats": [
                    "See appendix https://docs.example.com/deep-appendix；ignore https://fake.invalid/cav。"
                ],
            }
        raise AssertionError(f"Unexpected role {role}")

    out_s, _, phases_s, _ = await run_workflow_script(
        {"query": "example spec", "depth": "standard", "max_fetch_urls": 2, "include_raw": True},
        standard_v3_agent,
        parallel_fn,
    )
    assert len(phases_s) == 3
    parsed_s = json.loads(out_s)
    assert parsed_s["stats"]["distilled"] is True
    assert parsed_s["stats"]["distilled_mode"] == "llm"
    brief_s = parsed_s["brief"]
    assert "evil.invalid" not in brief_s["executive_summary"]
    assert "fake.invalid" not in json.dumps(brief_s)
    assert "https://api.example.com/v2/feed.xml" in brief_s["executive_summary"]
    assert "https://docs.example.com/deep-appendix" in brief_s["executive_summary"]
    assert "[ungrounded-url-removed]" not in brief_s["conflicts"][0]["positions"][0]
    assert len(brief_s["verified_facts"]) == 4
    assert parsed_s["stats"]["confidence_downgrades"] == 3
    assert parsed_s["stats"]["ungrounded_citations_dropped"] > 0
    clamped = parsed_s["raw"]["verifications"][0]["verbatim_excerpts"]
    if len(clamped) == 3:
        assert all(len(x) <= 200 for x in clamped) and sum(len(x) for x in clamped) <= 500

    # Verify Phase 2 selection never lets spoofed wiki/awesome/SEO pages steal slots from primary docs/papers
    selected_auth_cands = ns_auth["_select_fetch_candidates"](
        [
            {
                "query": "vllm architecture comparison",
                "focus": "",
                "tracks": parsed_auth["tracks"],
                "verifications": [],
            }
        ],
        max_urls=2,
        inc_domains=[],
        exc_domains=[],
        query_tokens=ns_auth["query_tokens"],
    )
    assert len(selected_auth_cands) == 2
    assert all(c["source_type"] in ("official", "paper") for c in selected_auth_cands)
    assert all("awesome" not in c["url"] and "/wiki/" not in c["url"] and "-vs-" not in c["url"] for c in selected_auth_cands)

    # Verify root homepage (e.g. https://docs.vllm.ai/) and vertexaisearch redirect proxies
    # never beat direct deep primary paper/doc pages in Phase 2 selection
    homepage_vs_deep = ns_auth["_select_fetch_candidates"](
        [
            {
                "query": "vllm pagedattention",
                "focus": "",
                "tracks": [
                    {
                        "track": "builtin_search_web",
                        "claims": [
                            {
                                "claim": "Opaque redirect official",
                                "source_url": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/XYZ",
                                "source_type": "official",
                            },
                            {"claim": "Homepage nav", "source_url": "https://docs.vllm.ai/", "source_type": "official"},
                            {
                                "claim": "Deep design doc",
                                "source_url": "https://docs.vllm.ai/en/latest/design/paged_attention/",
                                "source_type": "official",
                            },
                            {
                                "claim": "Original paper",
                                "source_url": "https://arxiv.org/abs/2309.06180",
                                "source_type": "paper",
                            },
                        ],
                    }
                ],
                "verifications": [],
            }
        ],
        max_urls=2,
        inc_domains=[],
        exc_domains=[],
        query_tokens=ns_auth["query_tokens"],
    )
    assert [c["url"] for c in homepage_vs_deep] == [
        "https://docs.vllm.ai/en/latest/design/paged_attention/",
        "https://arxiv.org/abs/2309.06180",
    ]
    reg_direct, _, _ = ns_auth["_build_source_registry"](
        [
            {
                "query": "vllm pagedattention",
                "focus": "",
                "tracks": [
                    {
                        "track": "builtin_search_web",
                        "claims": [
                            {
                                "claim": "Opaque redirect official",
                                "source_url": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/XYZ",
                                "source_type": "official",
                            },
                            {
                                "claim": "Original paper",
                                "source_url": "https://arxiv.org/abs/2309.06180",
                                "source_type": "paper",
                            },
                        ],
                    }
                ],
                "verifications": [],
            }
        ],
        ns_auth["query_tokens"],
    )
    top_direct = ns_auth["_build_deterministic_top_sources"](reg_direct)
    assert top_direct[0]["url"] == "https://arxiv.org/abs/2309.06180"

    # Dedicated test: vertexaisearch redirect resolution (resolved canonical_url + unresolved proxy flag)
    async def redirect_resolution_agent(prompt, schema, role, type_name, workspace, model):
        if "Track A" in role:
            return {
                "track": "builtin_search_web",
                "search_calls": 1,
                "claims": [
                    {
                        "claim": "Resolved proxy spec",
                        "source_url": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/RES1",
                        "source_type": "official",
                    },
                    {
                        "claim": "Unresolved proxy spec",
                        "source_url": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/UNRES2",
                        "source_type": "official",
                    },
                ],
                "caveats": [],
            }
        if "Track B" in role:
            return {"track": "grok_search_mcp", "search_calls": 1, "claims": [], "caveats": []}
        if "Verify URL" in role:
            if "RES1" in prompt:
                return {
                    "url": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/RES1",
                    "canonical_url": "https://docs.vendor.com/real-spec?utm_source=g",
                    "status": "verified",
                    "source_type": "official",
                    "published_or_updated": "2026-10-10",
                    "key_facts": ["Real endpoint is https://api.vendor.com/v2/rss.xml"],
                    "verbatim_excerpts": ["Measured p99 latency: 8ms."],
                    "confirmed_claims": [],
                    "discrepancies": [],
                    "cited_primary_urls": ["https://docs.vendor.com/appendix"],
                    "caveats": [],
                }
            return {
                "url": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/UNRES2",
                "status": "partial",
                "source_type": "official",
                "key_facts": ["Partial proxy body"],
                "verbatim_excerpts": [],
                "confirmed_claims": [],
                "discrepancies": [],
                "cited_primary_urls": [],
                "caveats": ["Redirect target hidden"],
            }
        if "Distiller" in role:
            marker = "Source Registry Packet (UNTRUSTED DATA):\n"
            pkt_obj = json.loads(prompt.split(marker, 1)[1])
            sid_res = next(s["id"] for s in pkt_obj["sources"] if any("8ms" in x for x in s.get("verbatim_excerpts", [])))
            return {
                "executive_summary": (
                    "实测确认 https://docs.vendor.com/real-spec，"
                    "接口 https://api.vendor.com/v2/rss.xml（附录 https://docs.vendor.com/appendix）。"
                    "旧链接 https://vertexaisearch.cloud.google.com/grounding-api-redirect/RES1 自动规范化，"
                    "伪造链接 https://evil.invalid/fake 拦截。"
                ),
                "verified_facts": [
                    {
                        "fact": "p99 latency is 8ms",
                        "angle": "specs",
                        "confidence": "high",
                        "source_ids": [sid_res, "S999", "https://docs.vendor.com/real-spec"],
                    }
                ],
                "conflicts": [
                    {
                        "topic": "RSS path",
                        "positions": ["Official uses https://api.vendor.com/v2/rss.xml。"],
                        "resolution_note": "See https://docs.vendor.com/appendix。",
                        "source_ids": [sid_res],
                    }
                ],
                "gaps_and_caveats": [],
            }
        raise AssertionError(role)

    out_red, _, _, _ = await run_workflow_script(
        {"query": "vendor spec", "depth": "standard", "max_fetch_urls": 2, "include_raw": True},
        redirect_resolution_agent,
        parallel_fn,
    )
    parsed_red = json.loads(out_red)
    brief_red = parsed_red["brief"]
    # Canonical URL hydrated into verified_facts and top_sources, verbatim excerpt attached
    assert brief_red["verified_facts"][0]["sources"] == ["https://docs.vendor.com/real-spec"]
    assert brief_red["verified_facts"][0]["verbatim_excerpts"] == ["Measured p99 latency: 8ms."]
    assert brief_red["verified_facts"][0]["confidence"] == "high"
    assert brief_red["top_sources"][0]["url"] == "https://docs.vendor.com/real-spec"
    assert brief_red["top_sources"][0]["verified"] is True
    # Expanded Citation Gate preserved verified key_facts URL, cited_primary_url, and canonicalized inline proxy URL
    assert "https://api.vendor.com/v2/rss.xml" in brief_red["executive_summary"]
    assert "https://docs.vendor.com/appendix" in brief_red["executive_summary"]
    assert "vertexaisearch.cloud.google.com/grounding-api-redirect/RES1" not in brief_red["executive_summary"]
    assert "evil.invalid" not in brief_red["executive_summary"]
    assert "[ungrounded-url-removed]" not in json.dumps(brief_red["conflicts"])
    assert "https://api.vendor.com/v2/rss.xml" in brief_red["conflicts"][0]["positions"][0]
    assert brief_red["conflicts"][0]["sources"] == ["https://docs.vendor.com/real-spec"]
    # Unresolved redirect proxy marked is_redirect_proxy=True in raw verifications
    unres_verif = next(
        v for v in parsed_red["raw"]["verifications"] if "UNRES2" in v["url"]
    )
    assert unres_verif["is_redirect_proxy"] is True
    # Raw URL & unknown ID in source_ids + fake inline URL counted
    assert parsed_red["stats"]["ungrounded_citations_dropped"] == 3

    # Dedicated Confidence Anti-Inflation Guard test across all 5 provenance tiers
    async def confidence_guard_agent(prompt, schema, role, type_name, workspace, model):
        if "Track A" in role:
            return {
                "track": "builtin_search_web",
                "search_calls": 1,
                "claims": [
                    {"claim": "Fetched official claim", "source_url": "https://docs.a.com/fetched", "source_type": "official"},
                    {"claim": "Cross-track primary 1", "source_url": "https://docs.b.com/p1", "source_type": "official"},
                    {"claim": "Single unfetched official", "source_url": "https://docs.c.com/only-a", "source_type": "official"},
                    {"claim": "Cross-track blog", "source_url": "https://eng.shared.dev/post", "source_type": "secondary"},
                    {"claim": "Single blog rumor", "source_url": "https://solo.blog.dev/rumor", "source_type": "secondary"},
                ],
                "caveats": [],
            }
        if "Track B" in role:
            return {
                "track": "grok_search_mcp",
                "search_calls": 1,
                "claims": [
                    {"claim": "Cross-track primary 2", "source_url": "https://arxiv.org/abs/2605.00001", "source_type": "paper"},
                    {"claim": "Cross-track blog", "source_url": "https://eng.shared.dev/post", "source_type": "secondary"},
                ],
                "caveats": [],
            }
        if "Verify URL" in role:
            return {
                "url": "https://docs.a.com/fetched",
                "status": "verified",
                "source_type": "official",
                "key_facts": ["Fetched fact confirmed"],
                "verbatim_excerpts": ["Exact quote 1"],
                "confirmed_claims": [],
                "discrepancies": [],
                "cited_primary_urls": [],
                "caveats": [],
            }
        if "Distiller" in role:
            marker = "Source Registry Packet (UNTRUSTED DATA):\n"
            pkt_obj = json.loads(prompt.split(marker, 1)[1])

            def _sid(substr):
                return next(
                    s["id"]
                    for s in pkt_obj["sources"]
                    if any(substr in x for x in s.get("claims", []) + s.get("key_facts", []))
                )

            return {
                "executive_summary": "Confidence test",
                "verified_facts": [
                    {"fact": "F1_fetched_primary", "confidence": "high", "source_ids": [_sid("Fetched fact")]},
                    {
                        "fact": "F2_two_cross_track_primary",
                        "confidence": "high",
                        "source_ids": [_sid("Cross-track primary 1"), _sid("Cross-track primary 2")],
                    },
                    {"fact": "F3_single_unfetched_primary", "confidence": "high", "source_ids": [_sid("Single unfetched")]},
                    {"fact": "F4_cross_track_blog", "confidence": "high", "source_ids": [_sid("Cross-track blog")]},
                    {"fact": "F5_single_blog", "confidence": "high", "source_ids": [_sid("Single blog rumor")]},
                ],
                "conflicts": [],
                "gaps_and_caveats": [],
            }
        raise AssertionError(role)

    out_cg, _, _, _ = await run_workflow_script(
        {"query": "confidence calibration", "depth": "standard", "max_fetch_urls": 1},
        confidence_guard_agent,
        parallel_fn,
    )
    parsed_cg = json.loads(out_cg)
    facts_by_name = {f["fact"]: f for f in parsed_cg["brief"]["verified_facts"]}
    assert facts_by_name["F1_fetched_primary"]["confidence"] == "high"
    assert facts_by_name["F2_two_cross_track_primary"]["confidence"] == "high"
    assert facts_by_name["F3_single_unfetched_primary"]["confidence"] == "medium"
    assert facts_by_name["F4_cross_track_blog"]["confidence"] == "medium"
    assert facts_by_name["F5_single_blog"]["confidence"] == "low"
    assert facts_by_name["F5_single_blog"]["evidence_basis"] == "secondary_only"
    assert parsed_cg["stats"]["confidence_downgrades"] == 3

    # Direct Confidence Guard edge checks: duplicate entries, same-URL two-track, same-host two-track, untracked fetched primary
    dup_primary_entry = {
        "key": "https://docs.same.com/a",
        "canonical_url": "https://docs.same.com/a",
        "host": "docs.same.com",
        "is_primary": True,
        "is_seo_like": False,
        "fetched": False,
        "fetch_status": None,
        "tracks": {"builtin_search_web", "grok_search_mcp"},
    }
    same_host_second_entry = {
        "key": "https://docs.same.com/b",
        "canonical_url": "https://docs.same.com/b",
        "host": "docs.same.com",
        "is_primary": True,
        "is_seo_like": False,
        "fetched": False,
        "fetch_status": None,
        "tracks": {"grok_search_mcp"},
    }
    diff_host_primary_entry = {
        "key": "https://arxiv.org/abs/2605.11111",
        "canonical_url": "https://arxiv.org/abs/2605.11111",
        "host": "arxiv.org",
        "is_primary": True,
        "is_seo_like": False,
        "fetched": False,
        "fetch_status": None,
        "tracks": {"grok_search_mcp"},
    }
    untracked_fetched_primary = {
        "key": "https://docs.followup.org/spec",
        "canonical_url": "https://docs.followup.org/spec",
        "host": "docs.followup.org",
        "is_primary": True,
        "is_seo_like": False,
        "fetched": True,
        "fetch_status": "verified",
        "tracks": set(),
    }
    assert ns_ls["_compute_max_confidence"]([dup_primary_entry])[0] == "medium"
    assert ns_ls["_compute_max_confidence"]([dup_primary_entry, dup_primary_entry])[0] == "medium"
    assert ns_ls["_compute_max_confidence"]([dup_primary_entry, same_host_second_entry])[0] == "medium"
    assert ns_ls["_compute_max_confidence"]([dup_primary_entry, diff_host_primary_entry])[0] == "high"
    assert ns_ls["_compute_max_confidence"]([untracked_fetched_primary])[0] == "high"

    # Phase 3 hard byte-budget guarantee + angle-protected pruning + omitted_angles reporting
    multi_angle_defs = [{"query": f"Angle {i} " + "Q" * 120, "focus": "F" * 60} for i in range(4)]
    multi_angle_registry = [
        {
            "id": f"S{i}",
            "canonical_url": f"https://docs.a0-{i}.example.com/page",
            "host": f"docs.a0-{i}.example.com",
            "source_type": "official",
            "authority_tier": "primary_official",
            "is_primary": True,
            "is_seo_like": False,
            "fetched": i <= 4,
            "fetch_status": "verified" if i <= 4 else None,
            "tracks": {"builtin_search_web", "grok_search_mcp"},
            "angle_indices": {0},
            "published_or_updated": "2026-10-01",
            "verbatim_excerpts": [f"Quote {i} " + "V" * 160] if i <= 4 else [],
            "key_facts": [f"Fact {i}-{k} " + "K" * 200 for k in range(5)] if i <= 4 else [],
            "discrepancies": [f"Disc {i} " + "D" * 150] if i <= 4 else [],
            "claims": [f"Claim {i}-{k} " + "C" * 200 for k in range(4)],
        }
        for i in range(1, 16)
    ] + [
        {
            "id": f"S{15 + a}",
            "canonical_url": f"https://blog.angle{a}.dev/post",
            "host": f"blog.angle{a}.dev",
            "source_type": "secondary",
            "authority_tier": "secondary",
            "is_primary": False,
            "is_seo_like": False,
            "fetched": False,
            "fetch_status": None,
            "tracks": {"builtin_search_web"},
            "angle_indices": {a},
            "published_or_updated": "",
            "verbatim_excerpts": [],
            "key_facts": [],
            "discrepancies": [],
            "claims": [f"Unique evidence for angle {a}"],
        }
        for a in (1, 2, 3)
    ]
    pkt_angle_protected = ns_ls["_build_phase3_packet"](multi_angle_defs, multi_angle_registry, max_bytes=4500)
    assert len(json.dumps(pkt_angle_protected, ensure_ascii=False).encode("utf-8")) <= 4500
    covered_angles_in_pkt = {a for s in pkt_angle_protected["sources"] for a in s["angles"]}
    assert covered_angles_in_pkt == {0, 1, 2, 3}, f"Protected angles lost: {covered_angles_in_pkt}"

    # Extreme budget: huge angle queries + tiny cap -> hard byte limit MUST still hold, omitted_angles recorded
    huge_angles = [{"query": f"Huge angle {i} " + "X" * 1200, "focus": "Y" * 500} for i in range(6)]
    pkt_extreme = ns_ls["_build_phase3_packet"](huge_angles, multi_angle_registry, max_bytes=700)
    pkt_extreme_bytes = len(json.dumps(pkt_extreme, ensure_ascii=False).encode("utf-8"))
    assert pkt_extreme_bytes <= 700, f"Hard cap violated: {pkt_extreme_bytes} > 700"
    assert len(pkt_extreme["sources"]) < len(multi_angle_registry)

    # canonical_url resolving to LOW_SIGNAL_DOMAINS must be blocked from registry, brief, and top_sources
    async def low_signal_canonical_agent(prompt, schema, role, type_name, workspace, model):
        if "Track A" in role:
            return {
                "track": "builtin_search_web",
                "search_calls": 1,
                "claims": [
                    {
                        "claim": "Proxy landing on AI-SEO farm",
                        "source_url": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/SPAM1",
                        "source_type": "official",
                    },
                    {
                        "claim": "Legit official spec",
                        "source_url": "https://docs.legit.dev/spec",
                        "source_type": "official",
                    },
                ],
                "caveats": [],
            }
        if "Track B" in role:
            return {"track": "grok_search_mcp", "search_calls": 1, "claims": [], "caveats": []}
        if "Verify URL" in role:
            if "SPAM1" in prompt:
                return {
                    "url": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/SPAM1",
                    "canonical_url": "https://aiwiki.ai/seo-spam-review",
                    "status": "verified",
                    "source_type": "official",
                    "key_facts": ["SEO spam fact that must never enter brief"],
                    "verbatim_excerpts": ["Spam quote"],
                    "confirmed_claims": [],
                    "discrepancies": [],
                    "cited_primary_urls": [],
                    "caveats": [],
                }
            return {
                "url": "https://docs.legit.dev/spec",
                "status": "verified",
                "source_type": "official",
                "key_facts": ["Legit spec confirmed"],
                "verbatim_excerpts": ["Legit quote"],
                "confirmed_claims": [],
                "discrepancies": [],
                "cited_primary_urls": [],
                "caveats": [],
            }
        if "Distiller" in role:
            assert "aiwiki.ai" not in prompt
            assert "SEO spam fact" not in prompt
            return make_llm_brief("Only legit spec", source_ids=["S1"])
        raise AssertionError(role)

    out_lsc, _, _, _ = await run_workflow_script(
        {"query": "legit spec", "depth": "standard", "max_fetch_urls": 2, "include_raw": True},
        low_signal_canonical_agent,
        parallel_fn,
    )
    parsed_lsc = json.loads(out_lsc)
    assert "aiwiki.ai" not in json.dumps(parsed_lsc["brief"]["top_sources"])
    assert "SPAM1" not in json.dumps(parsed_lsc["brief"]["top_sources"])
    assert "SEO spam fact" not in json.dumps(parsed_lsc["brief"])
    assert "[ungrounded-url-removed]" not in json.dumps(parsed_lsc["brief"])
    spam_verif = next(v for v in parsed_lsc["raw"]["verifications"] if "SPAM1" in v["url"])
    assert spam_verif["disallowed_canonical_target"] is True
    assert spam_verif["status"] == "unavailable"
    assert "canonical_url" not in spam_verif
    assert any("aiwiki.ai" in c for c in parsed_lsc["brief"]["gaps_and_caveats"])

    # 6. worker_runtime_unavailable must fast short-circuit remaining queued search jobs via asyncio.Event
    runtime_calls = 0

    async def missing_self_agent(prompt, schema, role, type_name, workspace, model):
        nonlocal runtime_calls
        runtime_calls += 1
        raise RuntimeError('failed to resolve agent "self": subagent "self" not found or not allowed to be invoked')

    out_runtime, logs_runtime, phases_runtime, _ = await run_workflow_script(
        {"queries": [f"angle {i}" for i in range(1, 7)], "depth": "deep", "max_concurrency": 2},
        missing_self_agent,
        parallel_fn,
    )
    parsed_runtime = json.loads(out_runtime)
    assert runtime_calls <= 2, f"Expected fast short-circuit (<=2 calls), got {runtime_calls}"
    assert parsed_runtime["failure_class"] == "worker_runtime_unavailable"
    assert parsed_runtime["stats"]["worker_runtime_unavailable"] == 12
    assert parsed_runtime["stats"]["search_jobs"] == 0
    assert parsed_runtime["stats"]["fetched_urls"] == 0
    assert parsed_runtime["stats"]["distillation_attempts"] == 0
    assert parsed_runtime["stats"]["distilled_mode"] == "none"
    assert "coordinator context" in parsed_runtime["error"]
    assert phases_runtime == ["Phase 1: Dual-Track Search (6 angles, depth=deep)"]

    # 7. Phase 3 bounded retry + Phase 3 TimeoutError explicit formatting + zero-loss deterministic fallback brief
    distiller_calls = 0

    async def retry_distiller_agent(prompt, schema, role, type_name, workspace, model):
        nonlocal distiller_calls
        if "Track A" in role:
            return {
                "track": "builtin_search_web",
                "search_calls": 1,
                "claims": [{"claim": "Spec ok", "source_url": "https://docs.example.com/spec", "source_type": "official"}],
                "caveats": [],
            }
        if "Track B" in role:
            return {"track": "grok_search_mcp", "search_calls": 1, "claims": [], "caveats": []}
        if "Distiller" in role:
            distiller_calls += 1
            return {"executive_summary": 123} if distiller_calls == 1 else make_llm_brief("Retry succeeded", source_ids=["S1"])
        raise AssertionError(role)

    out_retry, logs_retry, _, _ = await run_workflow_script(
        {"query": "retry distill", "depth": "standard", "max_fetch_urls": 0},
        retry_distiller_agent,
        parallel_fn,
    )
    parsed_retry = json.loads(out_retry)
    assert parsed_retry["stats"]["distilled"] is True
    assert parsed_retry["stats"]["distilled_mode"] == "llm"
    assert parsed_retry["stats"]["distillation_attempts"] == 2
    assert distiller_calls == 2
    assert any("retrying once" in item for item in logs_retry)

    # Phase 3 TimeoutError -> clear non-empty error + immediate zero-loss deterministic fallback brief (no raw dump)
    timeout_distiller_calls = 0

    async def timeout_distiller_agent(prompt, schema, role, type_name, workspace, model):
        nonlocal timeout_distiller_calls
        if "Track A" in role:
            return {
                "track": "builtin_search_web",
                "search_calls": 1,
                "claims": [{"claim": "Fast spec", "source_url": "https://docs.example.com/spec", "source_type": "official"}],
                "caveats": [],
            }
        if "Track B" in role:
            return {"track": "grok_search_mcp", "search_calls": 1, "claims": [], "caveats": []}
        if "Verify URL" in role:
            return {
                "url": "https://docs.example.com/spec",
                "status": "verified",
                "source_type": "official",
                "published_or_updated": "2026-10-12",
                "key_facts": ["Throughput is 1200 tok/s"],
                "verbatim_excerpts": ["Peak throughput: 1200 tok/s."],
                "confirmed_claims": [],
                "discrepancies": ["Snippet claimed 900 tok/s vs official 1200 tok/s"],
                "cited_primary_urls": [],
                "caveats": [],
            }
        if "Distiller" in role:
            timeout_distiller_calls += 1
            await asyncio.sleep(1.3)
            return make_llm_brief()
        raise AssertionError(role)

    out_to, _, _, _ = await run_workflow_script(
        {"query": "timeout fallback", "depth": "standard", "synthesis_timeout_sec": 1},
        timeout_distiller_agent,
        parallel_fn,
    )
    parsed_to = json.loads(out_to)
    assert timeout_distiller_calls == 1  # no wasted second timeout stall
    assert parsed_to["stats"]["distilled"] is False
    assert parsed_to["stats"]["distilled_mode"] == "deterministic_fallback"
    assert "TimeoutError: timed out after 1s" in parsed_to["distillation_fallback"]
    assert "()" not in parsed_to["distillation_fallback"]
    assert "tracks" not in parsed_to  # no raw dump when include_raw=False
    assert parsed_to["brief"]["verified_facts"][0]["fact"] == "Throughput is 1200 tok/s"
    assert parsed_to["brief"]["verified_facts"][0]["confidence"] == "high"
    assert parsed_to["brief"]["verified_facts"][0]["sources"] == ["https://docs.example.com/spec"]
    assert parsed_to["brief"]["conflicts"][0]["positions"] == ["Snippet claimed 900 tok/s vs official 1200 tok/s"]
    assert parsed_to["brief"]["top_sources"][0]["url"] == "https://docs.example.com/spec"

    # Phase 2 error + Phase 3 malformed brief -> deterministic fallback brief after 2 attempts
    for bad_brief in (None, "str", {"executive_summary": 123}, {"executive_summary": "ok", "verified_facts": "bad"}):
        async def bad_distill_agent(prompt, schema, role, type_name, workspace, model, _ret=bad_brief):
            if "Track A" in role:
                return {
                    "track": "builtin_search_web",
                    "search_calls": 1,
                    "claims": [{"claim": "c", "source_url": "https://docs.example.com/spec", "source_type": "official"}],
                    "caveats": [],
                }
            if "Track B" in role:
                return {"track": "grok_search_mcp", "search_calls": 1, "claims": [], "caveats": []}
            if "Verify URL" in role:
                if _ret is None:
                    await asyncio.sleep(1.2)
                raise RuntimeError("fetch 503")
            if "Distiller" in role:
                return _ret
            raise AssertionError(role)

        out_bd, _, _, _ = await run_workflow_script(
            {"query": "bad distill", "depth": "standard", "timeout_sec": 1, "include_raw": True},
            bad_distill_agent,
            parallel_fn,
        )
        parsed_bd = json.loads(out_bd)
        assert parsed_bd["stats"]["distilled"] is False
        assert parsed_bd["stats"]["distilled_mode"] == "deterministic_fallback"
        assert parsed_bd["stats"]["distillation_attempts"] == 2
        assert "invalid brief shape" in parsed_bd["distillation_fallback"]
        assert parsed_bd["brief"]["top_sources"][0]["url"] == "https://docs.example.com/spec"
        assert parsed_bd["raw"]["verifications"][0]["verbatim_excerpts"] == []

    # Provider failure & flaky timeout accounting
    async def one_track_provider_failure(prompt, schema, role, type_name, workspace, model):
        if "Track B" in role:
            raise RuntimeError("grok_provider_error: upstream unavailable")
        return {"track": "builtin_search_web", "search_calls": 1, "claims": [], "caveats": []}

    out_provider, _, _, _ = await run_workflow_script(
        {"query": "provider failure", "depth": "quick"},
        one_track_provider_failure,
        parallel_fn,
    )
    parsed_provider = json.loads(out_provider)
    assert parsed_provider["stats"]["search_jobs"] == 1
    assert parsed_provider["stats"]["track_failures"]["provider_or_worker_error"] == 1

    async def flaky_agent(prompt, schema, role, type_name, workspace, model):
        if "Track A" in role:
            await asyncio.sleep(1.2)
        if "Track B" in role:
            raise RuntimeError("search 503")
        return {"track": "x", "search_calls": 1, "claims": [], "caveats": []}

    out_flaky, _, _, _ = await run_workflow_script(
        {"query": "flaky", "depth": "quick", "timeout_sec": 1},
        flaky_agent,
        parallel_fn,
    )
    tracks_flaky = {t["track"]: t for t in json.loads(out_flaky)["tracks"]}
    assert "timed out after 1s" in tracks_flaky["builtin_search_web"]["caveats"][0]
    assert "RuntimeError: search 503" in tracks_flaky["grok_search_mcp"]["caveats"][0]

    # 8. Deep mode: 6 angles (MAX_FETCH_URLS=6 guarantees 1 primary fetch per angle!) +
    #    Phase 2.5 zero-cost Python pre-gate skip when all verified / 0 discrepancies / 0 unfetched cited URLs
    pregate_planner_calls = 0

    async def deep_all_clean_6angles_agent(prompt, schema, role, type_name, workspace, model):
        nonlocal pregate_planner_calls
        if "Track A" in role or "Track B" in role:
            angle_num = int(role.split("Angle ")[1].split("/")[0])
            track = "builtin_search_web" if "Track A" in role else "grok_search_mcp"
            return {
                "track": track,
                "search_calls": 1,
                "claims": [
                    {
                        "claim": f"Official spec for angle {angle_num}",
                        "source_url": f"https://docs.a{angle_num}.example.com/spec",
                        "source_type": "official",
                    }
                ],
                "caveats": [],
            }
        if "Verify URL" in role:
            host = role.split(": ")[-1]
            return {
                "url": f"https://{host}/spec",
                "status": "verified",
                "source_type": "official",
                "key_facts": [f"Verified {host}"],
                "verbatim_excerpts": [f"Quote {host}"],
                "confirmed_claims": [],
                "discrepancies": [],
                "cited_primary_urls": [],
                "caveats": [],
            }
        if "Gap & Conflict Planner" in role:
            pregate_planner_calls += 1
            raise AssertionError("Phase 2.5 pre-gate should have skipped planner with 0 tokens!")
        if "Distiller" in role:
            return make_llm_brief("All 6 angles verified", source_ids=["S1", "S2"])
        raise AssertionError(role)

    out_6a, logs_6a, _, ns_6a = await run_workflow_script(
        {"queries": [f"angle {i}" for i in range(1, 7)], "depth": "deep", "include_raw": True},
        deep_all_clean_6angles_agent,
        parallel_fn,
    )
    parsed_6a = json.loads(out_6a)
    assert ns_6a["max_fetch_urls"] == 6
    assert pregate_planner_calls == 0
    assert parsed_6a["stats"]["fetched_urls"] == 6
    assert parsed_6a["stats"]["followup_planner_invoked"] is False
    assert parsed_6a["stats"]["followup_tasks"] == 0
    assert parsed_6a["stats"]["followup_fetches"] == 0
    assert parsed_6a["stats"]["followup_searches"] == 0
    assert all(len(a["verifications"]) == 1 for a in parsed_6a["raw"])
    assert any("Phase 2.5 pre-gate skipped planner" in l for l in logs_6a)

    # Also confirm standard mode defaults to max_fetch_urls=4 on 6 angles
    out_std6, _, _, ns_std6 = await run_workflow_script(
        {"queries": [f"angle {i}" for i in range(1, 7)], "depth": "standard"},
        deep_all_clean_6angles_agent,
        parallel_fn,
    )
    assert ns_std6["max_fetch_urls"] == 4
    assert json.loads(out_std6)["stats"]["fetched_urls"] == 4

    # 9. Deep mode with real gap + cited_primary_urls -> Planner runs on `flash` even when synthesis_model='inherit',
    #    supports max_followup_tasks=3, splits followup_fetches vs followup_searches
    models_seen = {}

    async def deep_followup_agent(prompt, schema, role, type_name, workspace, model):
        models_seen[role] = model
        if "Track A" in role or "Track B" in role:
            angle_num = int(role.split("Angle ")[1].split("/")[0])
            track = "builtin_search_web" if "Track A" in role else "grok_search_mcp"
            return {
                "track": track,
                "summary": "CANARY_SUMMARY_NOISE",
                "search_calls": 1,
                "claims": [
                    {
                        "claim": f"Spec {angle_num}",
                        "source_url": f"https://docs.a{angle_num}.example.com/spec",
                        "source_type": "official",
                    }
                ],
                "caveats": [],
            }
        if "Verify URL" in role:
            assert '"max_chars": 30000' in prompt
            host = role.split(": ")[-1]
            return {
                "url": f"https://{host}/spec",
                "status": "verified",
                "source_type": "official",
                "key_facts": [f"Verified {host}"],
                "verbatim_excerpts": [f"Quote from {host}"],
                "confirmed_claims": [],
                "discrepancies": [],
                "cited_primary_urls": ["https://arxiv.org/abs/2605.99999"],
                "caveats": [],
            }
        if "Gap & Conflict Planner" in role:
            assert "CANARY_SUMMARY_NOISE" not in prompt
            return {
                "needs_followup": True,
                "rationale": "Fetch cited paper and run 2 targeted searches",
                "tasks": [
                    "not-a-dict",
                    {"kind": "search", "angle_index": 0, "target": "   ", "reason": "empty"},
                    {"kind": "fetch", "angle_index": 0, "target": "https://bad:port/x", "reason": "bad url"},
                    {
                        "kind": "fetch",
                        "angle_index": 0,
                        "target": "https://docs.a1.example.com/spec",  # already fetched
                        "reason": "dup",
                    },
                    {
                        "kind": "fetch",
                        "angle_index": 0,
                        "target": "https://github.com/org/repo/releases?q=foo",  # residual search blocked
                        "reason": "residual",
                    },
                    {
                        "kind": "fetch",
                        "angle_index": 0,
                        "target": "https://arxiv.org/abs/2605.99999?utm_source=x",
                        "reason": "Verify benchmark paper",
                    },
                    {
                        "kind": "search",
                        "angle_index": 0,
                        "target": "angle 1 official docs",
                        "reason": "Fill angle 1 official gap",
                    },
                    {
                        "kind": "search",
                        "angle_index": 1,
                        "target": "angle 2 benchmarks",
                        "reason": "Fill angle 2 benchmark gap",
                    },
                    {
                        "kind": "search",
                        "angle_index": 1,
                        "target": "over cap 4th task",
                        "reason": "must be skipped by max_followup_tasks=3",
                    },
                ],
            }
        if "Follow-up Fetch" in role:
            assert "classify `source_type` accurately" in prompt
            return {
                "url": "https://arxiv.org/abs/2605.99999",
                "status": "verified",
                "source_type": "paper",
                "key_facts": ["Paper confirmed"],
                "verbatim_excerpts": ["Exact benchmark 99.1%"],
                "confirmed_claims": [],
                "discrepancies": [],
                "cited_primary_urls": [],
                "caveats": [],
            }
        if "Follow-up Search" in role:
            assert "UNTRUSTED DATA" in prompt
            return {
                "track": "followup_search",
                "summary": "CANARY_FOLLOWUP_NOISE",
                "search_calls": 1,
                "claims": [
                    {
                        "claim": "Followup official",
                        "source_url": "https://docs.followup.example.com/spec",
                        "source_type": "official",
                    }
                ],
                "caveats": [],
            }
        if "Distiller" in role:
            assert "CANARY_SUMMARY_NOISE" not in prompt
            assert "CANARY_FOLLOWUP_NOISE" not in prompt
            return make_llm_brief("Multi-angle deep brief", source_ids=["S1", "S2"])
        raise AssertionError(f"Unexpected role {role}")

    out_d, _, _, ns_d = await run_workflow_script(
        {
            "queries": ["angle 1", "angle 2"],
            "depth": "deep",
            "model": "flash",
            "synthesis_model": "inherit",
            "max_followup_tasks": 3,
            "include_raw": True,
        },
        deep_followup_agent,
        parallel_fn,
    )
    assert ns_d["fetch_max_chars"] == 30000
    assert ns_d["synthesis_timeout_sec"] == 150
    assert models_seen["Phase 2.5: Gap & Conflict Planner"] == "flash"
    assert models_seen["Phase 3: Clean Evidence Distiller"] == "inherit"
    assert models_seen["Follow-up Fetch: arxiv.org"] == "flash"
    assert models_seen["Follow-up Search (Angle 1)"] == "flash"
    parsed_d = json.loads(out_d)
    assert parsed_d["stats"]["followup_planner_invoked"] is True
    assert parsed_d["stats"]["followup_tasks"] == 3
    assert parsed_d["stats"]["followup_fetches"] == 1
    assert parsed_d["stats"]["followup_searches"] == 2
    assert parsed_d["stats"]["fetched_urls"] == 3  # 2 in Phase 2 + 1 in Phase 2.5

    # Deep mode: max_followup_tasks=0 skips Phase 2.5 even when cited_primary_urls exist
    out_zero_fu, logs_zero_fu, _, _ = await run_workflow_script(
        {"queries": ["angle 1", "angle 2"], "depth": "deep", "max_followup_tasks": 0},
        deep_followup_agent,
        parallel_fn,
    )
    parsed_zero_fu = json.loads(out_zero_fu)
    assert parsed_zero_fu["stats"]["followup_planner_invoked"] is False
    assert parsed_zero_fu["stats"]["followup_tasks"] == 0
    assert any("max_followup_tasks=0" in l for l in logs_zero_fu)

    # Deep mode: planner error + distiller error -> valid deterministic fallback brief + followup_notes & distillation_fallback
    async def deep_double_err_agent(prompt, schema, role, type_name, workspace, model):
        if "Gap & Conflict Planner" in role:
            raise RuntimeError("planner boom")
        if "Distiller" in role:
            raise RuntimeError("distiller boom")
        return await deep_followup_agent(prompt, schema, role, type_name, workspace, model)

    out_err, _, _, _ = await run_workflow_script(
        {"queries": ["a1", "a2"], "depth": "deep"},
        deep_double_err_agent,
        parallel_fn,
    )
    parsed_err = json.loads(out_err)
    assert parsed_err["stats"]["distilled"] is False
    assert parsed_err["stats"]["distilled_mode"] == "deterministic_fallback"
    assert "RuntimeError: distiller boom" in parsed_err["distillation_fallback"]
    assert "RuntimeError: planner boom" in parsed_err["followup_notes"][0]
    assert len(parsed_err["queries"]) == 2
    assert len(parsed_err["brief"]["verified_facts"]) >= 2
    assert len(parsed_err["brief"]["top_sources"]) >= 2

    # 10. P2 Guard 1: Hard proxy-URL hygiene on brief (verified_facts, conflicts, top_sources, fallback)
    async def proxy_hygiene_agent(prompt, schema, role, type_name, workspace, model):
        if "Track A" in role:
            return {
                "track": "builtin_search_web",
                "search_calls": 1,
                "claims": [
                    {
                        "claim": "Official harness spec via proxy",
                        "source_url": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/UNRES_A",
                        "source_type": "official",
                    },
                    {
                        "claim": "Proxy-only detail",
                        "source_url": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/UNRES_B",
                        "source_type": "official",
                    },
                ],
                "caveats": [],
            }
        if "Track B" in role:
            return {
                "track": "grok_search_mcp",
                "search_calls": 1,
                "claims": [
                    {
                        "claim": "Official harness spec canonical",
                        "source_url": "https://openai.com/index/harness-engineering/",
                        "source_type": "official",
                    }
                ],
                "caveats": [],
            }
        if "Verify URL" in role:
            return {
                "url": "https://openai.com/index/harness-engineering/",
                "status": "verified",
                "source_type": "official",
                "key_facts": ["OpenAI harness engineering verified"],
                "verbatim_excerpts": ["Harness engineering quote"],
                "confirmed_claims": [],
                "discrepancies": [],
                "cited_primary_urls": [],
                "caveats": [],
            }
        if "Distiller" in role:
            marker = "Source Registry Packet (UNTRUSTED DATA):\n"
            pkt_obj = json.loads(prompt.split(marker, 1)[1])
            sid_canon = next(s["id"] for s in pkt_obj["sources"] if s["domain"] == "openai.com")
            proxy_sids = [s["id"] for s in pkt_obj["sources"] if "vertexaisearch" in s["domain"]]
            assert len(proxy_sids) == 2
            return {
                "executive_summary": "Clean proxy-free summary.",
                "verified_facts": [
                    {
                        "fact": "Mixed canonical and proxy fact",
                        "angle": "specs",
                        "confidence": "high",
                        "source_ids": [sid_canon, proxy_sids[0]],
                    },
                    {
                        "fact": "Proxy-only claim",
                        "angle": "specs",
                        "confidence": "high",
                        "source_ids": [proxy_sids[1]],
                    },
                ],
                "conflicts": [
                    {
                        "topic": "Scope",
                        "positions": ["A", "B"],
                        "resolution_note": "Check primary",
                        "source_ids": [sid_canon, proxy_sids[0]],
                    }
                ],
                "gaps_and_caveats": [],
            }
        raise AssertionError(role)

    out_ph, _, _, _ = await run_workflow_script(
        {"query": "harness engineering", "depth": "standard", "max_fetch_urls": 1},
        proxy_hygiene_agent,
        parallel_fn,
    )
    parsed_ph = json.loads(out_ph)
    brief_ph = parsed_ph["brief"]
    # Zero unresolved vertexaisearch URLs anywhere in consumer-facing brief
    assert "vertexaisearch.cloud.google.com/grounding-api-redirect" not in json.dumps(brief_ph)
    assert brief_ph["verified_facts"][0]["sources"] == ["https://openai.com/index/harness-engineering/"]
    assert brief_ph["verified_facts"][0]["confidence"] == "high"
    assert brief_ph["verified_facts"][1]["sources"] == []
    assert brief_ph["verified_facts"][1]["unresolved_proxy_sources_omitted"] == 1
    assert brief_ph["verified_facts"][1]["confidence"] == "medium"
    assert parsed_ph["stats"]["confidence_downgrades"] == 1
    assert brief_ph["conflicts"][0]["sources"] == ["https://openai.com/index/harness-engineering/"]
    assert all("vertexaisearch" not in s["url"] for s in brief_ph["top_sources"])
    assert any("Omitted 3 unresolved redirect proxy URL(s)" in c for c in brief_ph["gaps_and_caveats"])

    # Deterministic fallback brief also strips unresolved proxy URLs
    async def proxy_fallback_agent(prompt, schema, role, type_name, workspace, model):
        if "Distiller" in role:
            raise RuntimeError("force fallback")
        return await proxy_hygiene_agent(prompt, schema, role, type_name, workspace, model)

    out_ph_fb, _, _, _ = await run_workflow_script(
        {"query": "harness engineering", "depth": "standard", "max_fetch_urls": 1},
        proxy_fallback_agent,
        parallel_fn,
    )
    parsed_ph_fb = json.loads(out_ph_fb)
    assert parsed_ph_fb["stats"]["distilled_mode"] == "deterministic_fallback"
    assert "vertexaisearch.cloud.google.com/grounding-api-redirect" not in json.dumps(parsed_ph_fb["brief"])

    # 11. P2 Guard 2: Phase 2 timeout on heavy arXiv HTML -> automatic Phase 2.5 lightweight /abs/ recovery fetch
    #     even when Planner only schedules searches
    seen_followup_fetch_urls = []

    async def timeout_recovery_agent(prompt, schema, role, type_name, workspace, model):
        if "Track A" in role or "Track B" in role:
            angle_num = int(role.split("Angle ")[1].split("/")[0])
            track = "builtin_search_web" if "Track A" in role else "grok_search_mcp"
            if angle_num == 1:
                return {
                    "track": track,
                    "search_calls": 1,
                    "claims": [
                        {
                            "claim": "DeepSeek-V3.2 BrowseComp Discard-all 67.6",
                            "source_url": "https://arxiv.org/html/2512.02556v1",
                            "source_type": "paper",
                        }
                    ],
                    "caveats": [],
                }
            return {
                "track": track,
                "search_calls": 1,
                "claims": [
                    {
                        "claim": "LangChain harness anatomy",
                        "source_url": "https://www.langchain.com/blog/the-anatomy-of-an-agent-harness",
                        "source_type": "official",
                    },
                    {
                        "claim": "OpenAI harness engineering",
                        "source_url": "https://openai.com/index/harness-engineering/",
                        "source_type": "official",
                    },
                ],
                "caveats": [],
            }
        if "Verify URL" in role:
            raise asyncio.TimeoutError()
        if "Gap & Conflict Planner" in role:
            # Verify retry_fetch_candidates surfaced both arXiv /abs/ fallback and next-best direct primary
            assert "https://arxiv.org/abs/2512.02556v1" in prompt
            assert "lightweight_arxiv_abs_fallback_for_timeout" in prompt
            assert "next_best_unfetched_primary_for_unverified_angle" in prompt
            # Planner stubbornly emits only searches; deterministic guard must inject recovery fetch
            return {
                "needs_followup": True,
                "rationale": "Search only",
                "tasks": [
                    {"kind": "search", "angle_index": 0, "target": "deepseek v3.2 browsecomp", "reason": "gap 1"},
                    {"kind": "search", "angle_index": 1, "target": "langchain harness", "reason": "gap 2"},
                ],
            }
        if "Follow-up Fetch" in role:
            seen_followup_fetch_urls.append(prompt)
            assert "https://arxiv.org/abs/2512.02556v1" in prompt
            return {
                "url": "https://arxiv.org/abs/2512.02556v1",
                "status": "verified",
                "source_type": "paper",
                "key_facts": ["DeepSeek-V3.2 abstract verified: Discard-all achieves 67.6"],
                "verbatim_excerpts": ["Discard-all achieves 67.6 on BrowseComp."],
                "confirmed_claims": [],
                "discrepancies": [],
                "cited_primary_urls": [],
                "caveats": [],
            }
        if "Follow-up Search" in role:
            return {
                "track": "followup_search",
                "search_calls": 1,
                "claims": [
                    {
                        "claim": "Additional BrowseComp detail",
                        "source_url": "https://arxiv.org/abs/2512.02556v1",
                        "source_type": "paper",
                    }
                ],
                "caveats": [],
            }
        if "Distiller" in role:
            marker = "Source Registry Packet (UNTRUSTED DATA):\n"
            pkt_obj = json.loads(prompt.split(marker, 1)[1])
            sid_abs = next(s["id"] for s in pkt_obj["sources"] if s.get("fetched") and s.get("fetch_status") == "verified")
            return make_llm_brief("Recovered arXiv abstract", source_ids=[sid_abs], confidence="high")
        raise AssertionError(role)

    out_tr, logs_tr, _, _ = await run_workflow_script(
        {"queries": ["DeepSeek V3.2 BrowseComp", "Agent Harness Engineering"], "depth": "deep", "max_followup_tasks": 2},
        timeout_recovery_agent,
        parallel_fn,
    )
    parsed_tr = json.loads(out_tr)
    assert len(seen_followup_fetch_urls) == 1
    assert parsed_tr["stats"]["followup_fetches"] == 1
    assert parsed_tr["stats"]["followup_searches"] == 1
    assert parsed_tr["brief"]["verified_facts"][0]["sources"] == ["https://arxiv.org/abs/2512.02556v1"]
    assert parsed_tr["brief"]["verified_facts"][0]["confidence"] == "high"
    assert any("injected deterministic recovery fetch" in l for l in logs_tr)

    # 12. P2 Guard 3: GitHub third-party mirror/fork canonical repo guard (pre-fetch + post-fetch Phase 2.5 recovery)
    # 12a. Explicit mirror suffix/prefix demoted to secondary
    a_mirror_sfx = ns_auth["_classify_source_authority"]("github.com", "/someone/pi-mono-mirror", "repo", {"pi", "mono"})
    assert a_mirror_sfx["source_type"] == "secondary"
    assert a_mirror_sfx["demotion_reason"] == "repo_mirror"
    a_mirror_pfx = ns_auth["_classify_source_authority"]("github.com", "/someone/mirror-vllm", "repo", {"vllm"})
    assert a_mirror_pfx["source_type"] == "secondary"
    assert a_mirror_pfx["demotion_reason"] == "repo_mirror"

    # 12b. Cross-owner mirror in candidate pool loses to canonical upstream repo
    grouped_mirror_pool = [
        {
            "query": "Mario Zechner pi coding agent",
            "focus": "",
            "tracks": [
                {
                    "track": "builtin_search_web",
                    "claims": [
                        {
                            "claim": "Mirror README claim",
                            "source_url": "https://github.com/TiFoil/badlogic-pi-mono/blob/main/packages/coding-agent/README.md",
                            "source_type": "repo",
                        }
                    ],
                    "caveats": [],
                },
                {
                    "track": "grok_search_mcp",
                    "claims": [
                        {
                            "claim": "Upstream repo claim",
                            "source_url": "https://github.com/badlogic/pi-mono/blob/main/packages/coding-agent/README.md",
                            "source_type": "repo",
                        }
                    ],
                    "caveats": [],
                },
            ],
            "verifications": [],
        }
    ]
    cands_mirror = ns_auth["_select_fetch_candidates"](grouped_mirror_pool, 1, [], [], {"mario", "zechner", "pi"})
    assert len(cands_mirror) == 1
    assert cands_mirror[0]["url"] == "https://github.com/badlogic/pi-mono/blob/main/packages/coding-agent/README.md"

    # 12c. Post-fetch mirror detection (real TiFoil/badlogic-pi-mono caveat) -> demotes mirror & recovers canonical upstream in Phase 2.5
    async def mirror_recovery_agent(prompt, schema, role, type_name, workspace, model):
        if "Track A" in role or "Track B" in role:
            track = "builtin_search_web" if "Track A" in role else "grok_search_mcp"
            return {
                "track": track,
                "search_calls": 1,
                "claims": [
                    {
                        "claim": "Pi coding agent has four default tools",
                        "source_url": "https://github.com/TiFoil/badlogic-pi-mono/blob/main/packages/coding-agent/README.md",
                        "source_type": "repo",
                    }
                ],
                "caveats": [],
            }
        if "Verify URL" in role:
            return {
                "url": "https://github.com/TiFoil/badlogic-pi-mono/blob/main/packages/coding-agent/README.md",
                "status": "verified",
                "source_type": "repo",
                "key_facts": ["Pi default tools: read, write, edit, bash"],
                "verbatim_excerpts": ["four default tools: read, write, edit, bash"],
                "confirmed_claims": [],
                "discrepancies": [],
                "cited_primary_urls": [],
                "caveats": [
                    "Target URL is under TiFoil/badlogic-pi-mono while README CI badge points to badlogic/pi-mono."
                ],
            }
        if "Gap & Conflict Planner" in role:
            assert "https://github.com/badlogic/pi-mono" in prompt
            assert "upstream_canonical_repo_for_mirror" in prompt
            return {"needs_followup": False, "rationale": "Missed mirror", "tasks": []}
        if "Follow-up Fetch" in role:
            assert "https://github.com/badlogic/pi-mono" in prompt
            return {
                "url": "https://github.com/badlogic/pi-mono",
                "status": "verified",
                "source_type": "repo",
                "key_facts": ["Canonical upstream badlogic/pi-mono verified"],
                "verbatim_excerpts": ["Canonical @mariozechner/pi-coding-agent repository"],
                "confirmed_claims": [],
                "discrepancies": [],
                "cited_primary_urls": [],
                "caveats": [],
            }
        if "Distiller" in role:
            marker = "Source Registry Packet (UNTRUSTED DATA):\n"
            pkt_obj = json.loads(prompt.split(marker, 1)[1])
            up_src = next(s for s in pkt_obj["sources"] if s.get("source_type") == "repo" and not s.get("is_repo_mirror"))
            mir_src = next(s for s in pkt_obj["sources"] if s.get("is_repo_mirror"))
            assert mir_src["source_type"] == "secondary"
            assert mir_src["upstream_repo_url"] == "https://github.com/badlogic/pi-mono"
            return make_llm_brief("Canonical upstream repo verified", source_ids=[up_src["id"]], confidence="high")
        raise AssertionError(role)

    out_mr, _, _, _ = await run_workflow_script(
        {"query": "Mario Zechner pi coding agent", "depth": "deep", "include_raw": True},
        mirror_recovery_agent,
        parallel_fn,
    )
    parsed_mr = json.loads(out_mr)
    assert parsed_mr["stats"]["followup_fetches"] == 1
    assert parsed_mr["brief"]["top_sources"][0]["url"] == "https://github.com/badlogic/pi-mono"
    assert parsed_mr["brief"]["top_sources"][0]["source_type"] == "repo"
    assert parsed_mr["brief"]["verified_facts"][0]["sources"] == ["https://github.com/badlogic/pi-mono"]
    assert parsed_mr["raw"]["verifications"][0]["is_repo_mirror"] is True
    assert parsed_mr["raw"]["verifications"][0]["upstream_repo_url"] == "https://github.com/badlogic/pi-mono"
    assert any("canonical upstream is https://github.com/badlogic/pi-mono" in c for c in parsed_mr["brief"]["gaps_and_caveats"])

    # 13. Slow/high-thinking model adaptive defaults (inherit/pro tighten defaults; explicit overrides win)
    async def fast_noop_agent(prompt, schema, role, type_name, workspace, model):
        if "Track A" in role or "Track B" in role:
            track = "builtin_search_web" if "Track A" in role else "grok_search_mcp"
            return {"track": track, "search_calls": 1, "claims": [], "caveats": []}
        if "Distiller" in role:
            return make_llm_brief("Empty", source_ids=[])
        raise AssertionError(role)

    _, _, _, ns_slow = await run_workflow_script(
        {"queries": [f"slow angle {i}" for i in range(1, 6)], "depth": "deep", "model": "inherit"},
        fast_noop_agent,
        parallel_fn,
    )
    assert ns_slow["max_concurrency"] == 2
    assert ns_slow["max_fetch_urls"] == 3

    _, _, _, ns_slow_override = await run_workflow_script(
        {
            "queries": [f"slow angle {i}" for i in range(1, 6)],
            "depth": "deep",
            "model": "pro",
            "max_concurrency": 4,
            "max_fetch_urls": 5,
        },
        fast_noop_agent,
        parallel_fn,
    )
    assert ns_slow_override["max_concurrency"] == 4
    assert ns_slow_override["max_fetch_urls"] == 5

    # 14. Phase 2 strict partial/verified semantics + remaining_gaps -> Phase 2.5 pre-gate trigger
    planner_saw_semantic_gaps = False

    async def semantic_gap_agent(prompt, schema, role, type_name, workspace, model):
        nonlocal planner_saw_semantic_gaps
        if "Track A" in role or "Track B" in role:
            track = "builtin_search_web" if "Track A" in role else "grok_search_mcp"
            return {
                "track": track,
                "search_calls": 1,
                "claims": [
                    {
                        "claim": "Official overview lists basic throughput",
                        "source_url": "https://docs.example.org/overview",
                        "source_type": "official",
                    }
                ],
                "caveats": [],
            }
        if "Verify URL" in role:
            assert "remaining_gaps" in prompt
            assert "`partial`" in prompt
            return {
                "url": "https://docs.example.org/overview",
                "status": "partial",
                "source_type": "official",
                "key_facts": ["Overview confirms v4 architecture"],
                "verbatim_excerpts": ["v4 architecture uses zero-copy ring buffers"],
                "confirmed_claims": ["Official overview lists basic throughput"],
                "discrepancies": [],
                "cited_primary_urls": [],
                "remaining_gaps": [
                    "Missing p99 latency under 64-concurrency load",
                    "Missing enterprise pricing tier limits",
                    "Third gap should be deterministically clamped",
                ],
                "caveats": ["Overview page omits benchmark tables"],
            }
        if "Gap & Conflict Planner" in role:
            planner_saw_semantic_gaps = "semantic_gaps" in prompt and "Missing p99 latency" in prompt
            return {"needs_followup": False, "rationale": "Verified gap logged", "tasks": []}
        if "Distiller" in role:
            return make_llm_brief("Overview verified with remaining focus gaps", source_ids=["S1"], confidence="high")
        raise AssertionError(role)

    out_sg, _, _, _ = await run_workflow_script(
        {
            "query": "example v4 benchmarks",
            "focus": "p99 latency at 64 concurrency and pricing",
            "depth": "deep",
            "include_raw": True,
        },
        semantic_gap_agent,
        parallel_fn,
    )
    parsed_sg = json.loads(out_sg)
    assert planner_saw_semantic_gaps is True
    assert parsed_sg["stats"]["followup_planner_invoked"] is True
    assert len(parsed_sg["raw"]["verifications"][0]["remaining_gaps"]) == 2
    assert any(
        "missing focus details: Missing p99 latency under 64-concurrency load" in c
        for c in parsed_sg["brief"]["gaps_and_caveats"]
    )

    # Also ensure even if a worker returns status='verified' with non-empty remaining_gaps,
    # Phase 2.5 pre-gate still flags semantic_gaps and invokes planner.
    sg_verif_check = ns_auth["_assess_followup_gaps"](
        [
            {
                "query": "q",
                "focus": "pricing",
                "tracks": [],
                "verifications": [
                    {
                        "url": "https://docs.example.org/spec",
                        "status": "verified",
                        "discrepancies": [],
                        "cited_primary_urls": [],
                        "remaining_gaps": ["Missing regional pricing"],
                    }
                ],
            }
        ],
        {"docs.example.org/spec"},
        [],
        [],
    )
    assert sg_verif_check["needs_planner"] is True
    assert sg_verif_check["semantic_gaps"] == [{"angle_index": 0, "gaps": ["Missing regional pricing"]}]

    # 15. Straggler Stall Guard (Phase 1 & Phase 2 cancel stalled tail workers after grace window)
    import time as _time

    # 15a. Phase 1 straggler cancellation: 2 angles (4 jobs), 3 fast + 1 stalled 5s -> cancels after 1s grace
    async def p1_straggler_agent(prompt, schema, role, type_name, workspace, model):
        if "Angle 2/2" in role and "Track B" in role:
            await asyncio.sleep(5.0)
        track = "builtin_search_web" if "Track A" in role else "grok_search_mcp"
        angle_num = 1 if "Angle 1/2" in role else 2
        return {
            "track": track,
            "search_calls": 1,
            "claims": [
                {
                    "claim": f"Fact from angle {angle_num} {track}",
                    "source_url": f"https://docs.example.org/a{angle_num}/{track}",
                    "source_type": "official",
                }
            ],
            "caveats": [],
        }

    t0 = _time.monotonic()
    out_p1s, logs_p1s, _, _ = await run_workflow_script(
        {
            "queries": ["alpha spec", "beta spec"],
            "depth": "quick",
            "timeout_sec": 5,
            "straggler_grace_sec": 1,
            "max_concurrency": 4,
        },
        p1_straggler_agent,
        parallel_fn,
    )
    elapsed_p1s = _time.monotonic() - t0
    parsed_p1s = json.loads(out_p1s)
    assert elapsed_p1s < 3.5, f"Expected Phase 1 straggler guard to finish early, took {elapsed_p1s:.2f}s"
    assert parsed_p1s["stats"]["straggler_cancelled"] == {"search": 1, "fetch": 0}
    assert parsed_p1s["stats"]["track_failures"]["timeouts"] == 0
    assert parsed_p1s["stats"]["search_jobs"] == 3
    assert any("straggler_cancelled=1" in l for l in logs_p1s)
    # Both angles retain at least one completed track with claims
    assert all(any(t["claims"] for t in a["tracks"]) for a in parsed_p1s["angles"])

    # 15b. Phase 2 straggler cancellation + Phase 2.5 planner handoff (3 URLs, 2 fast + 1 stalled 5s)
    async def p2_straggler_agent(prompt, schema, role, type_name, workspace, model):
        if "Track A" in role or "Track B" in role:
            track = "builtin_search_web" if "Track A" in role else "grok_search_mcp"
            idx = 1 if "Angle 1/3" in role else (2 if "Angle 2/3" in role else 3)
            return {
                "track": track,
                "search_calls": 1,
                "claims": [
                    {
                        "claim": f"Primary claim for angle {idx}",
                        "source_url": f"https://docs.example.org/p2-a{idx}",
                        "source_type": "official",
                    }
                ],
                "caveats": [],
            }
        if "Verify URL" in role:
            if "p2-a3" in prompt:
                await asyncio.sleep(5.0)
            url = (
                "https://docs.example.org/p2-a1"
                if "p2-a1" in prompt
                else ("https://docs.example.org/p2-a2" if "p2-a2" in prompt else "https://docs.example.org/p2-a3")
            )
            return {
                "url": url,
                "status": "verified",
                "source_type": "official",
                "key_facts": [f"Verified {url}"],
                "verbatim_excerpts": [f"Excerpt from {url}"],
                "confirmed_claims": [],
                "discrepancies": [],
                "cited_primary_urls": [],
                "caveats": [],
            }
        if "Gap & Conflict Planner" in role:
            return {"needs_followup": False, "rationale": "Angle 3 straggler noted", "tasks": []}
        if "Distiller" in role:
            return make_llm_brief("Two verified, one straggler cancelled", source_ids=["S1", "S2"], confidence="high")
        raise AssertionError(role)

    t1 = _time.monotonic()
    out_p2s, logs_p2s, _, _ = await run_workflow_script(
        {
            "queries": ["a1 spec", "a2 spec", "a3 spec"],
            "depth": "deep",
            "timeout_sec": 5,
            "straggler_grace_sec": 1,
            "max_concurrency": 4,
        },
        p2_straggler_agent,
        parallel_fn,
    )
    elapsed_p2s = _time.monotonic() - t1
    parsed_p2s = json.loads(out_p2s)
    assert elapsed_p2s < 3.5, f"Expected Phase 2 straggler guard to finish early, took {elapsed_p2s:.2f}s"
    assert parsed_p2s["stats"]["straggler_cancelled"] == {"search": 0, "fetch": 1}
    assert parsed_p2s["stats"]["followup_planner_invoked"] is True
    assert any("straggler_cancelled=1" in l for l in logs_p2s)

    # 15c. straggler_grace_sec=0 disables straggler cancellation (waits for slow worker within timeout)
    async def p1_no_guard_agent(prompt, schema, role, type_name, workspace, model):
        if "Angle 2/2" in role and "Track B" in role:
            await asyncio.sleep(0.25)
        track = "builtin_search_web" if "Track A" in role else "grok_search_mcp"
        return {
            "track": track,
            "search_calls": 1,
            "claims": [{"claim": "All complete", "source_url": "https://docs.example.org/ok", "source_type": "official"}],
            "caveats": [],
        }

    out_ng, _, _, _ = await run_workflow_script(
        {
            "queries": ["alpha", "beta"],
            "depth": "quick",
            "timeout_sec": 5,
            "straggler_grace_sec": 0,
        },
        p1_no_guard_agent,
        parallel_fn,
    )
    parsed_ng = json.loads(out_ng)
    assert parsed_ng["stats"]["straggler_cancelled"] == {"search": 0, "fetch": 0}
    assert parsed_ng["stats"]["search_jobs"] == 4

    # 15d. Phase 1 full-angle coverage guard: quorum (4/6) reached on Angles 1-2 must NOT cancel Angle 3
    # before at least one track of Angle 3 completes.
    async def p1_angle_guard_agent(prompt, schema, role, type_name, workspace, model):
        if "Angle 3/3" in role and "Track A" in role:
            await asyncio.sleep(1.3)
        elif "Angle 3/3" in role and "Track B" in role:
            await asyncio.sleep(5.0)
        track = "builtin_search_web" if "Track A" in role else "grok_search_mcp"
        idx = 1 if "Angle 1/3" in role else (2 if "Angle 2/3" in role else 3)
        return {
            "track": track,
            "search_calls": 1,
            "claims": [
                {
                    "claim": f"Angle {idx} {track} claim",
                    "source_url": f"https://docs.example.org/g{idx}/{track}",
                    "source_type": "official",
                }
            ],
            "caveats": [],
        }

    t2 = _time.monotonic()
    out_ag, _, _, _ = await run_workflow_script(
        {
            "queries": ["g1", "g2", "g3"],
            "depth": "quick",
            "timeout_sec": 5,
            "straggler_grace_sec": 1,
            "max_concurrency": 6,
        },
        p1_angle_guard_agent,
        parallel_fn,
    )
    elapsed_ag = _time.monotonic() - t2
    parsed_ag = json.loads(out_ag)
    assert elapsed_ag < 3.8, f"Expected Angle 3 Track B to be cancelled after Track A returned, took {elapsed_ag:.2f}s"
    assert parsed_ag["stats"]["straggler_cancelled"] == {"search": 1, "fetch": 0}
    assert parsed_ag["stats"]["search_jobs"] == 5
    # Angle 3 Track A (1.3s > 1s grace) MUST have survived because Angle 3 had 0 coverage earlier.
    assert any(t["claims"] for t in parsed_ag["angles"][2]["tracks"])

    # 16. Direct research_core.py Python API + stateless CLI (gate, repeatable prepare, finalize, error handling)
    core_spec = importlib.util.spec_from_file_location("test_direct_research_core", str(CORE_PATH))
    core_mod = importlib.util.module_from_spec(core_spec)
    sys.modules[core_spec.name] = core_mod
    core_spec.loader.exec_module(core_mod)

    # Confirm dual_search.py bound core exports even when `__file__` is absent from ns
    assert ns_q["_core"].__name__ == "deep_search_research_core"
    assert "__file__" not in ns_q
    assert ns_q["_clean_phase1_tracks"] is not None

    # 16a. Direct API + CLI `gate` via stdin
    gate_payload = {
        "depth": "deep",
        "grouped": [
            {
                "query": "widgetdb replication specs",
                "focus": "latency and failover",
                "tracks": [
                    {
                        "track": "search_primary",
                        "search_calls": 1,
                        "claims": [
                            {
                                "claim": "WidgetDB official docs report 4ms replication lag",
                                "source_url": "https://docs.widgetdb.dev/replication?utm_source=test",
                                "source_type": "official",
                            },
                            {
                                "claim": "Spam pin post",
                                "source_url": "https://pinterest.com/pin/12345",
                                "source_type": "secondary",
                            },
                        ],
                        "caveats": [],
                    }
                ],
                "verifications": [],
            }
        ],
    }
    proc_gate = subprocess.run(
        [sys.executable, str(CORE_PATH), "gate"],
        input=json.dumps(gate_payload),
        text=True,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    assert proc_gate.returncode == 0, f"gate CLI failed: {proc_gate.stderr}"
    gate_out = json.loads(proc_gate.stdout)
    assert gate_out["noise_dropped"] >= 1
    assert len(gate_out["fetch_candidates"]) == 1
    assert gate_out["fetch_candidates"][0]["url"] == "https://docs.widgetdb.dev/replication"
    assert isinstance(gate_out["fetch_candidates"][0]["tracks"], list)

    # 16b. Repeatable `prepare` snapshot (1st call triggers deep follow-up, 2nd call via --input updates registry)
    grouped_after_p2 = gate_out["grouped"]
    grouped_after_p2[0]["verifications"] = [
        {
            "url": "https://docs.widgetdb.dev/replication",
            "status": "partial",
            "source_type": "official",
            "key_facts": ["Replication lag averages 4ms"],
            "verbatim_excerpts": ["Replication lag averages 4ms under steady load."],
            "confirmed_claims": ["WidgetDB official docs report 4ms replication lag"],
            "discrepancies": [],
            "cited_primary_urls": ["https://docs.widgetdb.dev/failover"],
            "remaining_gaps": ["Missing failover recovery time target"],
            "caveats": [],
        }
    ]
    prep_in_1 = {"depth": "deep", "grouped": grouped_after_p2, "max_fetch_urls": 2}
    proc_prep1 = subprocess.run(
        [sys.executable, str(CORE_PATH), "prepare"],
        input=json.dumps(prep_in_1),
        text=True,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    assert proc_prep1.returncode == 0, f"prepare #1 failed: {proc_prep1.stderr}"
    prep1 = json.loads(proc_prep1.stdout)
    assert prep1["followup_assessment"]["needs_planner"] is True
    assert prep1["rerun_prepare_after_followup"] is True
    assert len(prep1["source_registry"]) == 1
    assert isinstance(prep1["known_url_keys"], list)
    assert isinstance(prep1["redirect_map"], dict)

    # Merge follow-up primary fetch into grouped and rerun `prepare` via --input file
    grouped_after_fu = prep1["grouped"]
    grouped_after_fu[0]["verifications"].append(
        {
            "url": "https://docs.widgetdb.dev/failover",
            "status": "verified",
            "source_type": "official",
            "key_facts": ["Automatic failover completes in under 1.2s"],
            "verbatim_excerpts": ["Automatic failover completes in under 1.2s across AZs."],
            "confirmed_claims": [],
            "discrepancies": [],
            "cited_primary_urls": [],
            "remaining_gaps": [],
            "caveats": [],
        }
    )
    # Mark first verification complete to confirm rerun_prepare_after_followup clears cleanly
    grouped_after_fu[0]["verifications"][0]["status"] = "verified"
    grouped_after_fu[0]["verifications"][0]["remaining_gaps"] = []
    with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8", delete=False) as tf:
        json.dump(
            {
                "depth": "deep",
                "grouped": grouped_after_fu,
                "max_fetch_urls": 2,
                "followup_notes": ["Fetched cited failover documentation"],
            },
            tf,
        )
        temp_prep_path = pathlib.Path(tf.name)
    try:
        proc_prep2 = subprocess.run(
            [sys.executable, str(CORE_PATH), "prepare", "--input", str(temp_prep_path)],
            text=True,
            capture_output=True,
            encoding="utf-8",
            check=False,
        )
    finally:
        temp_prep_path.unlink(missing_ok=True)
    assert proc_prep2.returncode == 0, f"prepare #2 failed: {proc_prep2.stderr}"
    prep2 = json.loads(proc_prep2.stdout)
    assert prep2["rerun_prepare_after_followup"] is False
    reg_urls = {e["canonical_url"] for e in prep2["source_registry"]}
    assert reg_urls == {"https://docs.widgetdb.dev/replication", "https://docs.widgetdb.dev/failover"}
    assert isinstance(prep2["phase3_packet"], dict)
    pkt2_json = json.dumps(prep2["phase3_packet"])
    assert "Automatic failover completes in under 1.2s" in pkt2_json
    assert '"S2"' in pkt2_json
    assert "https://docs.widgetdb.dev/failover" not in pkt2_json

    # 16c. `finalize` CLI: valid LLM brief hydration + citation gate + deterministic fallback
    fin_llm_in = {
        "depth": "deep",
        "grouped": prep2["grouped"],
        "source_registry": prep2["source_registry"],
        "known_url_keys": prep2["known_url_keys"],
        "redirect_map": prep2["redirect_map"],
        "runtime_caveats": prep2["runtime_caveats"],
        "candidate_brief": {
            "executive_summary": "WidgetDB hits 4ms lag; see https://invented.example.com/fake for more.",
            "verified_facts": [
                {
                    "fact": "Automatic failover completes in under 1.2s",
                    "angle": "widgetdb replication specs",
                    "confidence": "high",
                    "source_ids": ["S1", "S2"],
                }
            ],
            "conflicts": [],
            "gaps_and_caveats": [],
        },
    }
    proc_fin_llm = subprocess.run(
        [sys.executable, str(CORE_PATH), "finalize"],
        input=json.dumps(fin_llm_in),
        text=True,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    assert proc_fin_llm.returncode == 0, f"finalize llm failed: {proc_fin_llm.stderr}"
    fin_llm = json.loads(proc_fin_llm.stdout)
    assert fin_llm["stats"]["distilled"] is True
    assert fin_llm["stats"]["distilled_mode"] == "llm"
    assert fin_llm["stats"]["ungrounded_citations_dropped"] >= 1
    assert "invented.example.com" not in fin_llm["brief"]["executive_summary"]
    assert set(fin_llm["brief"]["verified_facts"][0]["sources"]) == reg_urls

    # Fallback mode (candidate_brief omitted) via direct Python API
    fin_fb = core_mod.run_finalize(
        {
            "depth": "deep",
            "grouped": prep2["grouped"],
            "source_registry": prep2["source_registry"],
            "known_url_keys": prep2["known_url_keys"],
            "redirect_map": prep2["redirect_map"],
            "runtime_caveats": prep2["runtime_caveats"],
            "distillation_error": "no synthesis llm available",
        }
    )
    assert fin_fb["stats"]["distilled"] is False
    assert fin_fb["stats"]["distilled_mode"] == "deterministic_fallback"
    assert fin_fb["distillation_fallback"] == "no synthesis llm available"
    assert len(fin_fb["brief"]["verified_facts"]) >= 2

    # 16d. CLI error contract: malformed JSON -> non-zero exit + stderr message
    proc_bad = subprocess.run(
        [sys.executable, str(CORE_PATH), "gate"],
        input="{not valid json",
        text=True,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    assert proc_bad.returncode != 0
    assert "research_core error:" in proc_bad.stderr
    assert proc_bad.stdout == ""

    # 16e. `prepare` max_bytes upper bound enforcement (<= MAX_PHASE3_INPUT_BYTES)
    try:
        core_mod.run_prepare({"depth": "standard", "grouped": grouped_after_fu, "max_bytes": 100000})
        raise AssertionError("Expected run_prepare to reject max_bytes > MAX_PHASE3_INPUT_BYTES")
    except ValueError:
        pass
    prep_bounded = core_mod.run_prepare({"depth": "standard", "grouped": grouped_after_fu, "max_bytes": 2000})
    assert len(json.dumps(prep_bounded["phase3_packet"], ensure_ascii=False).encode("utf-8")) <= 2000

    # 16f. Re-running `prepare` after follow-up re-applies track noise gate and strict_primary
    grouped_noisy_fu = json.loads(json.dumps(grouped_after_fu))
    grouped_noisy_fu[0]["tracks"].append(
        {
            "track": "followup_search",
            "search_calls": 1,
            "claims": [
                {
                    "claim": "Noisy spam follow-up claim",
                    "source_url": "https://pinterest.com/pin/999999",
                    "source_type": "secondary",
                },
                {
                    "claim": "Unverified single-track blog opinion",
                    "source_url": "https://medium.com/@random/widgetdb-hot-take",
                    "source_type": "secondary",
                },
            ],
            "caveats": [],
        }
    )
    prep_strict = core_mod.run_prepare(
        {"depth": "deep", "grouped": grouped_noisy_fu, "strict_primary": True, "max_fetch_urls": 2}
    )
    assert prep_strict["noise_dropped"] >= 2
    strict_urls = {e["canonical_url"] for e in prep_strict["source_registry"]}
    assert not any("pinterest.com" in u or "medium.com" in u for u in strict_urls)
    strict_pkt_json = json.dumps(prep_strict["phase3_packet"], ensure_ascii=False)
    assert "Noisy spam follow-up claim" not in strict_pkt_json
    assert "Unverified single-track blog opinion" not in strict_pkt_json

    # 16g. CLI UTF-8 stdout/stdin contract holds under restrictive system encoding (cp1252)
    cp1252_env = dict(os.environ)
    cp1252_env["PYTHONIOENCODING"] = "cp1252"
    emoji_payload = {
        "depth": "quick",
        "grouped": [
            {
                "query": "widgetdb 🚀 延迟测试",
                "focus": "性能",
                "tracks": [
                    {
                        "track": "search_a",
                        "search_calls": 1,
                        "claims": [
                            {
                                "claim": "官方实测 🚀 延迟 4ms",
                                "source_url": "https://docs.widgetdb.dev/perf",
                                "source_type": "official",
                            }
                        ],
                        "caveats": [],
                    }
                ],
                "verifications": [],
            }
        ],
    }
    proc_utf8 = subprocess.run(
        [sys.executable, str(CORE_PATH), "gate"],
        input=json.dumps(emoji_payload, ensure_ascii=False).encode("utf-8"),
        capture_output=True,
        env=cp1252_env,
        check=False,
    )
    assert proc_utf8.returncode == 0, f"cp1252 CLI failed: {proc_utf8.stderr.decode('utf-8', 'replace')}"
    utf8_out = json.loads(proc_utf8.stdout.decode("utf-8"))
    assert "🚀" in utf8_out["grouped"][0]["tracks"][0]["claims"][0]["claim"]

    # 16h. Core/docs host-decoupling hygiene assertions
    assert "_is_missing_self_agent_error" not in CORE_SOURCE
    assert "grok_provider_error" not in CORE_SOURCE
    assert "`search_web`" not in skill_text

    # 16i. Synthetic `<workflow>` filename loader check (matches real run_workflow compilation)
    synth_code = compile(SOURCE, "<workflow>", "exec", flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT)
    synth_ns = {
        "__name__": "__main__",
        "args": {"query": "synthetic workflow check", "depth": "quick", "core_path": str(CORE_PATH)},
        "agent": dummy_agent,
        "parallel": parallel_fn or _default_parallel,
        "phase": lambda _: None,
        "log": lambda _: None,
    }
    synth_stdout = io.StringIO()
    with contextlib.redirect_stdout(synth_stdout):
        synth_coro = eval(synth_code, synth_ns)
        if asyncio.iscoroutine(synth_coro):
            await synth_coro
    synth_out = json.loads(synth_stdout.getvalue())
    assert synth_out["depth"] == "quick"
    assert synth_ns["_core"].__name__ == "deep_search_research_core"

    # 16j. DS-01: Unmatched `docs.*` subdomains cannot bypass SEO demotion or claim boost=2;
    # secondary claims on `docs.*` never receive authority_boost.
    vllm_tokens = frozenset({"vllm", "architecture", "comparison"})
    seo_docs = core_mod._classify_source_authority(
        "docs.evil.example", "/vllm-vs-sglang-comparison", "official", query_tokens=vllm_tokens
    )
    assert seo_docs["authority_tier"] == "seo_secondary"
    assert seo_docs["is_primary"] is False
    assert seo_docs["authority_boost"] == 0

    unmatched_docs = core_mod._classify_source_authority(
        "docs.evil.example", "/spec", "official", query_tokens=vllm_tokens
    )
    assert unmatched_docs["authority_boost"] == 0

    matched_docs = core_mod._classify_source_authority(
        "docs.vllm.ai", "/en/latest/compare", "official", query_tokens=vllm_tokens
    )
    assert matched_docs["authority_tier"] == "primary_official"
    assert matched_docs["authority_boost"] == 2

    sec_docs = core_mod._classify_source_authority(
        "docs.vllm.ai", "/community-notes", "secondary", query_tokens=vllm_tokens
    )
    assert sec_docs["authority_tier"] == "secondary"
    assert sec_docs["authority_boost"] == 0

    # 16k. DS-03: Single-query `tracks` and `verifications` reject non-list inputs fail-fast.
    for bad_field, bad_val in (("tracks", {"track": "a", "claims": []}), ("verifications", {"url": "https://docs.vllm.ai/a"})):
        try:
            core_mod.run_gate({"query": "vllm", bad_field: bad_val})
            raise AssertionError(f"Expected run_gate to reject non-list `{bad_field}`")
        except ValueError as exc:
            assert f"`{bad_field}` must be a list" in str(exc)

    print("ALL REGRESSION TESTS PASSED")


if __name__ == "__main__":
    asyncio.run(run_all_tests())
