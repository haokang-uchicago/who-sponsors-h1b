"""Offline tests for the MCP server: no Snowflake connection is opened."""
import asyncio
import importlib.util
import json
from decimal import Decimal
from pathlib import Path

import pandas as pd

SERVER = Path(__file__).resolve().parent.parent / "server.py"
spec = importlib.util.spec_from_file_location("who_sponsors_mcp_server", SERVER)
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)


def _call(name, args):
    result = asyncio.run(server.mcp.call_tool(name, args))
    content = result.content if hasattr(result, "content") else result[0]
    return json.loads(content[0].text)


def test_tools_registered():
    names = {t.name for t in asyncio.run(server.mcp.list_tools())}
    assert names == {"find_employer", "employer_profile", "list_open_roles", "who_sponsors_role", "data_status"}


def test_bad_min_signal_is_rejected_without_querying(monkeypatch):
    monkeypatch.setattr(server.q, "connect", lambda: (_ for _ in ()).throw(AssertionError("should not query")))
    out = _call("list_open_roles", {"min_signal": "SAYS_NO_SPONSORSHIP"})
    assert "error" in out


def test_min_signal_selects_signals_up_to_threshold(monkeypatch):
    seen = {}

    def fake_open_roles(keyword, employer_id, state, signals, limit, scopes):
        seen.update(signals=signals, state=state, limit=limit, scopes=scopes)
        return pd.DataFrame(columns=["employer_id", "employer_name", "title", "location_raw", "location_scope",
                                     "work_state", "sponsorship_signal",
                                     "mapped_soc_title", "employer_lca_same_soc", "employer_lca_same_soc_state",
                                     "median_wage_same_soc", "share_level_3_4_same_soc", "initial_approval_rate",
                                     "first_seen_at", "source", "slug", "job_id"])

    monkeypatch.setattr(server.q, "open_roles", fake_open_roles)
    monkeypatch.setattr(server.q, "open_roles_by_employer_for",
                        lambda *a, **k: pd.DataFrame({"employer_id": ["x"], "employer_name": ["X"], "roles": [0]}))
    out = _call("list_open_roles", {"min_signal": "weak", "state": "ca", "limit": 1000})
    assert seen == {"signals": ["STRONG", "SOME", "WEAK"], "state": "CA", "limit": 100, "scopes": ["US", "UNCLEAR"]}
    assert out["count"] == 0
    _call("list_open_roles", {"include_outside_us": True})
    assert seen["scopes"] == ["US", "UNCLEAR", "OUTSIDE_US"]


def test_clean_makes_values_json_safe():
    ts = pd.Timestamp("2026-12-06 03:30", tz="UTC")
    out = server._clean({"a": Decimal("0.123456"), "b": float("nan"), "c": ts, "d": [Decimal("1")], "e": 2.0})
    assert out == {"a": 0.1235, "b": None, "c": ts.isoformat(), "d": [1], "e": 2}
    json.dumps(out)


def test_state_filter_finds_a_state_anywhere_in_a_multi_place_location():
    import re

    p = server.q._state_filter_params("il")
    code, name = re.compile(p["state_code_re"]), re.compile(p["state_name_re"], re.I)
    assert p["state"] == "IL"
    assert code.fullmatch("Bellevue, WA; Chicago, IL; Menlo Park, CA")
    assert name.fullmatch("US-Remote; US-Chicago")
    assert not code.fullmatch("Bellevue, WA; San Francisco, CA") and not name.fullmatch("Bellevue, WA")
    assert server.q._state_filter_params("") == {"state": None, "state_code_re": None, "state_name_re": None,
                                                 "state_strip_re": None}


def test_washington_dc_is_not_washington_state():
    import re

    p = server.q._state_filter_params("WA")
    strip = re.compile(p["state_strip_re"], re.I)
    name = re.compile(p["state_name_re"], re.I)
    for dc in ["Washington, D.C.", "Remote - Washington D.C.", "Washington D.C. United States"]:
        assert not name.fullmatch(strip.sub(" ", dc)), dc
    assert name.fullmatch(strip.sub(" ", "Washington, D.C.; Seattle, Washington"))
    dc = server.q._state_filter_params("DC")
    assert dc["state_strip_re"] is None and re.fullmatch(dc["state_name_re"], "Washington, D.C.", re.I)


def test_state_codes_next_to_a_dash():
    import re

    before, after = re.compile(server.q._DASH_BEFORE), re.compile(server.q._DASH_AFTER)
    assert after.search("Remote - TX").group(1) == "TX"
    assert after.search("Remote - OK; Remote - TX").group(1) == "OK"
    assert before.search("FL - Jacksonville; UT - Cottonwood Heights").group(2) == "FL"
    assert not after.search("Remote - US") and not after.search("Remote - Texas")
    assert re.fullmatch(server.q._state_filter_params("TX")["state_code_re"], "Remote - OK; Remote - TX")


def test_truncated_results_report_totals_per_employer(monkeypatch):
    row = {c: None for c in ["employer_id", "employer_name", "title", "location_raw", "location_scope", "work_state",
                             "sponsorship_signal", "mapped_soc_title", "employer_lca_same_soc", "employer_lca_same_soc_state",
                             "median_wage_same_soc", "share_level_3_4_same_soc", "initial_approval_rate", "first_seen_at",
                             "source", "slug", "job_id"]}
    monkeypatch.setattr(server.q, "open_roles", lambda *a, **k: pd.DataFrame([row]))
    monkeypatch.setattr(server.q, "open_roles_by_employer_for",
                        lambda *a, **k: pd.DataFrame({"employer_id": ["a", "b"], "employer_name": ["A", "B"], "roles": [7, 3]}))
    out = _call("list_open_roles", {"limit": 1})
    assert out["truncated"] and out["total_matching"] == 10
    assert [e["roles"] for e in out["matching_by_employer"]] == [7, 3]
