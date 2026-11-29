"""Comprehensive offline regression test suite for skills/agy-deep-search/scripts/dual_search.py.

Zero external dependencies; runs either via standard Python (`asyncio.run`) or
inside AGY's `run_workflow` runtime by passing AGY's real `parallel` primitive
to `await run_all_tests(parallel)`.
"""

import ast
import asyncio
import contextlib
import io
import json
import pathlib

SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
SCRIPT_PATH = SKILL_DIR / "scripts" / "dual_search.py"
SKILL_PATH = SKILL_DIR / "SKILL.md"
SOURCE = SCRIPT_PATH.read_text(encoding="utf-8")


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


def make_brief(summary="Clean summary", sources=None):
    srcs = sources or ["https://docs.example.com/spec"]
    return {
        "executive_summary": summary,
        "verified_facts": [
            {
                "fact": "Verified v2 latency is 12ms",
                "angle": "specs",
                "confidence": "high",
                "sources": srcs,
                "date": "2026-10-01",
            }
        ],
        "conflicts": [],
        "gaps_and_caveats": [],
        "top_sources": [
            {
                "url": srcs[0],
                "source_type": "official",
                "verified": True,
                "note": "Primary docs",
            }
        ],
    }


async def run_all_tests(parallel_fn=None):
    # 1. File encoding & EOL hygiene
    for path in (SCRIPT_PATH, SKILL_PATH):
        raw = path.read_bytes()
        assert b"\r\n" not in raw, f"Expected LF only in {path}"
        assert not raw.startswith(b"\xef\xbb\xbf"), f"Unexpected BOM in {path}"

    # 2. Exhaustive input validation
    async def dummy_agent(**kwargs):
        return {"track": "t", "summary": "s", "search_calls": 1, "claims": [], "caveats": []}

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
        {"query": "ok", "model": ""},
        {"query": "ok", "synthesis_model": 123},
        {"query": "ok", "recency_days": 0},
        {"query": "ok", "recency_days": True},
        {"query": "ok", "timeout_sec": 0},
        {"query": "ok", "timeout_sec": True},
        {"query": "ok", "max_concurrency": 0},
        {"query": "ok", "max_concurrency": False},
        {"query": "ok", "max_concurrency": 13},
        {"query": "ok", "max_fetch_urls": -1},
        {"query": "ok", "max_fetch_urls": 5},
        {"query": "ok", "max_fetch_urls": True},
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

    # 3. Quick mode + multi-angle + filters + full noise gate & URL canonicalization
    async def quick_multi_agent(prompt, schema, role, type_name, workspace, model):
        if "Track A" in role:
            assert "UNTRUSTED DATA" in prompt
            assert "prioritize sources from the last 30 days" in prompt
            return {
                "track": "builtin_search_web",
                "summary": "A",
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
                        "claim": "Keep blank flag param",
                        "source_url": "https://docs.example.com/spec?utm_source=g&flag=&id=42&ref=x#sec",
                        "source_type": "unknown_type",
                        "date": "2026-10-01",
                    },
                    {
                        "claim": "Keep   blank flag param",  # duplicate after norm
                        "source_url": "https://DOCS.EXAMPLE.COM/spec?id=42&flag=&fbclid=abc",
                        "source_type": "official",
                    },
                ],
                "caveats": [],
            }
        assert "UNTRUSTED DATA" in prompt
        return {
            "track": "grok_search_mcp",
            "summary": "B",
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
    assert parsed_q["stats"]["noise_dropped"] > 0
    kept_claim = parsed_q["angles"][0]["tracks"][0]["claims"][0]
    assert kept_claim["source_url"] == "https://docs.example.com/spec?flag=&id=42"
    assert kept_claim["source_type"] == "secondary"
    assert kept_claim["date"] == "2026-10-01"
    assert any("Phase 2 skipped (max_fetch_urls=0" in l for l in logs_q)

    # Also check LOW_SIGNAL_DOMAINS filtering when include_domains is empty + empty Phase 2 skip
    async def low_signal_only_agent(prompt, schema, role, type_name, workspace, model):
        if "Track A" in role:
            return {
                "track": "builtin_search_web",
                "summary": "noise",
                "search_calls": 1,
                "claims": [
                    {"claim": "Quora", "source_url": "https://www.quora.com/q", "source_type": "secondary"},
                    {"claim": "Pin", "source_url": "https://pinterest.com/p", "source_type": "secondary"},
                ],
                "caveats": [],
            }
        if "Track B" in role:
            return {"track": "grok_search_mcp", "summary": "", "search_calls": 1, "claims": [], "caveats": []}
        if "Distiller" in role:
            return make_brief("Empty evidence", sources=["https://unused.invalid/x"])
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

    # Direct unit checks on helper edge cases via namespace from executed script
    assert ns_ls["_host_matches_domains"]("docs.example.com", ["", ".", "example.com"]) is True
    assert ns_ls["_is_url_allowed_for_fetch"]("spam.com", [], ["spam.com"]) is False
    assert ns_ls["_is_url_allowed_for_fetch"]("docs.example.com", ["example.com"], []) is True
    assert ns_ls["_is_url_allowed_for_fetch"]("pinterest.com", [], []) is False
    assert ns_ls["_select_fetch_candidates"]([], 0, [], []) == []
    assert ns_ls["_clamp_verbatim_excerpts"]("not-dict") == "not-dict"
    assert ns_ls["_clamp_verbatim_excerpts"]({"verbatim_excerpts": "bad"})["verbatim_excerpts"] == []
    clamped_mixed = ns_ls["_clamp_verbatim_excerpts"]({"verbatim_excerpts": [123, "   ", "ok"]})
    assert clamped_mixed["verbatim_excerpts"] == ["ok"]

    # 4. Standard mode: Pass 1 + Pass 2 fill, direct URL > redirect, source_type upgrade,
    #    secondary gating, verbatim clamping, full Citation Gate (structured + free-text)
    fetched_roles = []

    async def standard_agent(prompt, schema, role, type_name, workspace, model):
        if "Track A" in role:
            return {
                "track": "builtin_search_web",
                "summary": "A",
                "search_calls": 1,
                "claims": [
                    {
                        "claim": "Redirect official",
                        "source_url": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/AAA",
                        "source_type": "official",
                    },
                    {
                        "claim": "Initially tagged secondary",
                        "source_url": "https://docs.example.com/spec",
                        "source_type": "secondary",
                    },
                    {
                        "claim": "Single-track blog gated out",
                        "source_url": "https://blog.random.dev/post",
                        "source_type": "secondary",
                    },
                ],
                "caveats": [],
            }
        if "Track B" in role:
            return {
                "track": "grok_search_mcp",
                "summary": "B",
                "search_calls": 1,
                "claims": [
                    {
                        "claim": "Upgraded to official",
                        "source_url": "https://docs.example.com/spec",
                        "source_type": "official",
                    },
                    {
                        "claim": "Second direct official",
                        "source_url": "https://docs.example.com/guide",
                        "source_type": "official",
                    },
                ],
                "caveats": [],
            }
        if "Verify URL" in role:
            fetched_roles.append(role)
            url = "https://docs.example.com/spec" if "spec" in prompt else "https://docs.example.com/guide"
            return {
                "url": url,
                "status": "verified",
                "source_type": "official",
                "key_facts": ["Exact spec"],
                "verbatim_excerpts": ["A" * 260, "B" * 260, "C" * 260, "D" * 260],
                "confirmed_claims": [],
                "discrepancies": [],
                "cited_primary_urls": [],
                "caveats": [],
            }
        if "Distiller" in role:
            return {
                "executive_summary": (
                    "Confirmed at https://docs.example.com/spec. "
                    "Fake at https://evil.invalid/sum!"
                ),
                "verified_facts": [
                    "malformed-fact",
                    {"fact": "Bad sources type", "sources": "not-a-list"},
                    {
                        "fact": "Grounded fact (ignore https://fake.invalid/in-fact).",
                        "angle": "specs",
                        "confidence": "high",
                        "sources": [
                            "https://docs.example.com/spec?utm_source=x",
                            "https://docs.example.com/spec",  # dup valid
                            "https://fake.invalid/src",
                        ],
                    },
                    {
                        "fact": "Uncited fact",
                        "angle": "specs",
                        "confidence": "high",
                        "sources": ["https://fake.invalid/only"],
                    },
                ],
                "conflicts": [
                    "malformed-conflict",
                    {
                        "topic": "Check https://fake.invalid/topic",
                        "positions": ["A https://fake.invalid/p", "B https://docs.example.com/spec"],
                        "resolution_note": "See https://fake.invalid/r.",
                    },
                ],
                "gaps_and_caveats": ["Missed https://fake.invalid/cav."],
                "top_sources": [
                    "malformed-source",
                    {
                        "url": "https://docs.example.com/spec",
                        "source_type": "official",
                        "verified": True,
                        "note": "Primary, not https://fake.invalid/note",
                    },
                    {
                        "url": "https://docs.example.com/spec",  # dup top source
                        "source_type": "official",
                        "verified": True,
                        "note": "Duplicate",
                    },
                    {
                        "url": "https://fake.invalid/top",
                        "source_type": "official",
                        "verified": True,
                        "note": "Fake",
                    },
                ],
            }
        raise AssertionError(f"Unexpected role {role}")

    out_s, _, phases_s, _ = await run_workflow_script(
        {"query": "example spec", "depth": "standard", "include_raw": True},
        standard_agent,
        parallel_fn,
    )
    assert len(phases_s) == 3
    assert len(fetched_roles) == 2
    assert all("docs.example.com" in r for r in fetched_roles)
    assert all("vertexaisearch" not in r for r in fetched_roles)
    parsed_s = json.loads(out_s)
    clamped = parsed_s["raw"]["verifications"][0]["verbatim_excerpts"]
    assert len(clamped) == 3 and all(len(x) <= 200 for x in clamped) and sum(len(x) for x in clamped) <= 500
    brief_s = parsed_s["brief"]
    assert "https://docs.example.com/spec." in brief_s["executive_summary"]
    assert "evil.invalid" not in brief_s["executive_summary"]
    assert "fake.invalid" not in json.dumps(brief_s)
    assert len(brief_s["verified_facts"]) == 1
    assert len(brief_s["top_sources"]) == 1
    assert parsed_s["stats"]["ungrounded_citations_dropped"] > 0

    # 5. Phase 1 & Phase 2 timeout/error isolation + Phase 3 invalid brief & exception fallbacks
    async def flaky_agent(prompt, schema, role, type_name, workspace, model):
        if "Track A" in role:
            await asyncio.sleep(1.3)
        if "Track B" in role:
            raise RuntimeError("search 503")
        return {"track": "x", "summary": "", "search_calls": 1, "claims": [], "caveats": []}

    out_flaky, _, _, _ = await run_workflow_script(
        {"query": "flaky", "depth": "quick", "timeout_sec": 1},
        flaky_agent,
        parallel_fn,
    )
    tracks_flaky = {t["track"]: t for t in json.loads(out_flaky)["tracks"]}
    assert "timed out after 1s" in tracks_flaky["builtin_search_web"]["caveats"][0]
    assert "search 503" in tracks_flaky["grok_search_mcp"]["caveats"][0]

    # Phase 2 timeout + Phase 3 malformed brief & exception fallbacks
    for bad_brief in (None, "str", {"executive_summary": 123}, {"executive_summary": "ok", "verified_facts": "bad"}):
        async def bad_distill_agent(prompt, schema, role, type_name, workspace, model, _ret=bad_brief):
            if "Track A" in role:
                return {
                    "track": "builtin_search_web",
                    "summary": "A",
                    "search_calls": 1,
                    "claims": [{"claim": "c", "source_url": "https://docs.example.com/spec", "source_type": "official"}],
                    "caveats": [],
                }
            if "Track B" in role:
                return {"track": "grok_search_mcp", "summary": "B", "search_calls": 1, "claims": [], "caveats": []}
            if "Verify URL" in role:
                if _ret is None:
                    await asyncio.sleep(1.3)
                raise RuntimeError("fetch 503")
            if "Distiller" in role:
                return _ret
            raise AssertionError(role)

        out_bd, _, _, _ = await run_workflow_script(
            {"query": "bad distill", "depth": "standard", "timeout_sec": 1},
            bad_distill_agent,
            parallel_fn,
        )
        parsed_bd = json.loads(out_bd)
        assert parsed_bd["stats"]["distilled"] is False
        assert "invalid brief shape" in parsed_bd["distillation_fallback"]
        assert parsed_bd["verifications"][0]["verbatim_excerpts"] == []

    # 6. Deep mode: 5 angles (quality-ranked Pass 1) + Phase 2.5 fetch & search + hetero synthesis_model
    #    + planner skip + planner failure + distiller failure fallback
    models_seen = {}

    async def deep_full_agent(prompt, schema, role, type_name, workspace, model):
        models_seen[role] = model
        if "Track A" in role or "Track B" in role:
            angle_num = int(role.split("Angle ")[1].split("/")[0])
            track = "builtin_search_web" if "Track A" in role else "grok_search_mcp"
            if angle_num == 1:
                return {
                    "track": track,
                    "summary": "CANARY_SUMMARY_NOISE",
                    "search_calls": 1,
                    "claims": [
                        {"claim": "Blog", "source_url": "https://blog.a1.example.com/p", "source_type": "secondary"}
                    ],
                    "caveats": [],
                }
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
                "rationale": "Fetch cited paper and run targeted search",
                "tasks": [
                    "not-a-dict",
                    {"kind": "search", "angle_index": 0, "target": "   ", "reason": "empty"},
                    {"kind": "fetch", "angle_index": 0, "target": "https://bad:port/x", "reason": "bad url"},
                    {
                        "kind": "fetch",
                        "angle_index": 1,
                        "target": "https://docs.a2.example.com/spec",  # already fetched
                        "reason": "dup",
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
                        "angle_index": 2,
                        "target": "over cap 3rd task",
                        "reason": "must be skipped by MAX_FOLLOWUP_TASKS",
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
                        "claim": "Angle 1 official",
                        "source_url": "https://docs.a1.example.com/spec",
                        "source_type": "official",
                    }
                ],
                "caveats": [],
            }
        if "Distiller" in role:
            assert "CANARY_SUMMARY_NOISE" not in prompt
            assert "CANARY_FOLLOWUP_NOISE" not in prompt
            return make_brief(
                "Multi-angle deep brief",
                sources=["https://arxiv.org/abs/2605.99999", "https://docs.a2.example.com/spec"],
            )
        raise AssertionError(f"Unexpected role {role}")

    out_d, _, _, ns_d = await run_workflow_script(
        {
            "queries": [f"angle {i}" for i in range(1, 6)],
            "depth": "deep",
            "model": "flash",
            "synthesis_model": "inherit",
            "include_raw": True,
        },
        deep_full_agent,
        parallel_fn,
    )
    assert ns_d["fetch_max_chars"] == 30000
    assert models_seen["Phase 2.5: Gap & Conflict Planner"] == "inherit"
    assert models_seen["Phase 3: Clean Evidence Distiller"] == "inherit"
    assert models_seen["Follow-up Fetch: arxiv.org"] == "flash"
    assert models_seen["Follow-up Search (Angle 1)"] == "flash"
    parsed_d = json.loads(out_d)
    assert len(parsed_d["queries"]) == 5
    assert parsed_d["stats"]["followup_tasks"] == 2
    assert parsed_d["stats"]["fetched_urls"] == 5  # 4 in Phase 2 + 1 in Phase 2.5
    # Angles 1..4 (indices 1,2,3,4) won Phase 2 over weak Angle 0
    assert len(parsed_d["raw"][0]["verifications"]) == 1  # from follow-up fetch
    assert all(len(parsed_d["raw"][i]["verifications"]) == 1 for i in (1, 2, 3, 4))

    # Deep mode: planner says needs_followup=False
    async def deep_skip_agent(prompt, schema, role, type_name, workspace, model):
        if "Gap & Conflict Planner" in role:
            return {"needs_followup": False, "rationale": "Complete", "tasks": []}
        return await deep_full_agent(prompt, schema, role, type_name, workspace, model)

    out_skip, logs_skip, _, _ = await run_workflow_script(
        {"queries": ["a1", "a2"], "depth": "deep"},
        deep_skip_agent,
        parallel_fn,
    )
    assert json.loads(out_skip)["stats"]["followup_tasks"] == 0
    assert any("no substantive gaps/conflicts" in l for l in logs_skip)

    # Deep mode: planner error + distiller error -> multi-angle fallback with followup_notes & distillation_fallback
    async def deep_double_err_agent(prompt, schema, role, type_name, workspace, model):
        if "Gap & Conflict Planner" in role:
            raise RuntimeError("planner boom")
        if "Distiller" in role:
            raise RuntimeError("distiller boom")
        return await deep_full_agent(prompt, schema, role, type_name, workspace, model)

    out_err, _, _, _ = await run_workflow_script(
        {"queries": ["a1", "a2"], "depth": "deep"},
        deep_double_err_agent,
        parallel_fn,
    )
    parsed_err = json.loads(out_err)
    assert "distiller boom" in parsed_err["distillation_fallback"]
    assert "planner boom" in parsed_err["followup_notes"][0]
    assert len(parsed_err["angles"]) == 2

    print("ALL REGRESSION TESTS PASSED")


if __name__ == "__main__":
    asyncio.run(run_all_tests())
