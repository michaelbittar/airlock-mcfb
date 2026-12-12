"""The product path: the Claude desktop app drives Airlock's MCP tools. Claude's decisions are stood in by a simple rule."""

import asyncio
import json
import os
import re
import sys

import pytest

from airlock import mcp_server as srv
from airlock.load import DEFAULTS, load_checks


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("AIRLOCK_HOME", str(tmp_path / "Airlock"))
    srv._DEPOSITS.clear()
    return tmp_path / "Airlock"


def _stand_in(item):
    top = item["candidates"][0] if item.get("candidates") else None
    match = bool(top and "slip_id" in top["found_by"])
    return {"scan_ref": item["scan_ref"], "decision": "MATCH" if match else "REVIEW", "donor_id": top["donor_id"] if top else None,
            "confidence": "medium", "reason": "stand-in", "review_question": None, "amount_to_record": item.get("amount_written"),
            "amount_note": None, "appeal_code": item.get("slip_appeal_code") or "UNSOL", "fund": "General operating", "actions": []}


def _run_deposit(**kw):
    """start -> every page -> record; returns (deposit_id, every tool output)."""
    outputs = [srv.find_check_files()]
    start = srv.start_deposit(str(DEFAULTS["checks"]), str(DEFAULTS["donors"]), **kw)
    outputs.append(start)
    dep = start["deposit_id"]
    for page in range(1, start["pages"] + 1):
        got = srv.get_checks(dep, page)
        rec = srv.record_decisions(dep, [srv.CheckDecision.model_validate(_stand_in(i)) for i in got["checks"]])
        assert not rec["problems"]
        outputs += [got, rec]
    return dep, start, outputs


def test_match_flow_writes_keying_sheet(home):
    files = srv.find_check_files()
    kinds = {f["kind"] for f in files["files"]}
    assert {"check scans", "donor export (Raiser's Edge)"} <= kinds
    scans = next(f for f in files["files"] if f["kind"] == "check scans" and f["sample_data"])
    assert scans["deposit_batches"] == ["B1", "B2", "B3"]
    dep, start, _ = _run_deposit()
    assert start["checks"] == 120 and start["privacy"]["blocked_by_leak_guard"] == 0
    done = srv.finish_deposit(dep)
    assert done["ready_to_key"] + done["needs_you"] == 120
    assert (home / done["folder"].split("/")[-1] / "keying_sheet.xlsx").exists()


def test_match_outside_candidates_is_rejected():
    start = srv.start_deposit(str(DEFAULTS["checks"]), str(DEFAULTS["donors"]))
    item = srv.get_checks(start["deposit_id"], 1)["checks"][0]
    bad = _stand_in(item) | {"decision": "MATCH", "donor_id": "C000000"}
    res = srv.record_decisions(start["deposit_id"], [srv.CheckDecision.model_validate(bad)])
    assert res["recorded"] == 0 and res["problems"]


def test_one_deposit_batch():
    start = srv.start_deposit(str(DEFAULTS["checks"]), str(DEFAULTS["donors"]), deposit_batch="B1")
    assert start["checks"] == 40 and start["deposit_batches"] == {"B1": 40} and start["pages"] == 2
    done = srv.finish_deposit(start["deposit_id"])
    assert done["needs_you"] == 40  # no decisions recorded, so every check goes to a person
    with pytest.raises(ValueError):
        srv.start_deposit(str(DEFAULTS["checks"]), str(DEFAULTS["donors"]), deposit_batch="B9")


def test_coordinator_resolves_in_chat():
    dep, _, _ = _run_deposit(deposit_batch="B2")
    before = srv.finish_deposit(dep)["needs_you"]
    q = srv.review_queue(dep, limit=3)
    assert q["needs_you"] == before and len(q["items"]) == 3
    first, second = q["items"][0], q["items"][1]
    pick = first["suggested_donor_id"] or first["evidence"]["candidates"][0]["donor_id"]
    res = srv.resolve_checks(dep, [srv.Resolution(scan_ref=first["scan_ref"], decision="MATCH", donor_id=pick),
                                   srv.Resolution(scan_ref=second["scan_ref"], decision="NEW"),
                                   srv.Resolution(scan_ref=first["scan_ref"], decision="MATCH", donor_id="C999999")])
    assert res["recorded"] == 2 and len(res["problems"]) == 1 and res["keying_sheet_updated"]
    assert res["still_needs_you"] == before - 2
    undo = srv.resolve_checks(dep, [srv.Resolution(scan_ref=second["scan_ref"], decision="UNDO")])
    assert undo["still_needs_you"] == before - 1
    rows = json.loads((srv._get(dep)["out"] / "decisions.json").read_text())["decisions"]
    row = next(r for r in rows if r["scan_id"] == first["scan_ref"])
    assert row["person"]["donor_id"] == pick and row["ready_to_key"] and row["key_id"] == pick


def test_work_survives_a_restart():
    dep, _, _ = _run_deposit(deposit_batch="B3")
    n = srv.finish_deposit(dep)["needs_you"]
    srv._DEPOSITS.clear()  # the Claude app restarted the server, or this is a new chat
    assert srv.review_queue(dep)["needs_you"] == n
    assert any(d["deposit_id"] == dep for d in srv.list_deposits()["deposits"])
    with pytest.raises(ValueError):
        srv.review_queue("../../etc")


def test_no_tool_output_carries_a_name_zip_or_check_number():
    """The leak test for the product: every tool result in a full session, scanned for names, ZIPs and check numbers."""
    dep, start, outputs = _run_deposit()
    outputs.append(srv.finish_deposit(dep))
    q = srv.review_queue(dep, limit=50)
    outputs.append(q)
    outputs.append(srv.resolve_checks(dep, [srv.Resolution(scan_ref=q["items"][0]["scan_ref"], decision="NEW")]))
    outputs.append(srv.list_deposits())
    guard = srv._get(dep)["prepared"].guard
    checks = load_checks(DEFAULTS["checks"])
    blob = json.dumps(outputs[1:])  # find_check_files runs before any export is opened; it lists file names only
    words = {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z'\-]*", blob)}
    assert not words & guard.names, sorted(words & guard.names)[:10]
    assert not set(re.findall(r"\b\d{5}\b", blob)) & guard.zips
    numbers = {c.check_number for c in checks if c.check_number}
    assert not {n for n in numbers if re.search(rf"(?<![\w.-]){re.escape(n)}(?![\w.-])", blob)}


def test_scrub_redacts_planted_leaks():
    start = srv.start_deposit(str(DEFAULTS["checks"]), str(DEFAULTS["donors"]))
    guard = srv._get(start["deposit_id"])["prepared"].guard
    name, z = sorted(guard.names)[0], sorted(guard.zips)[0]
    clean, hits = guard.scrub({"note": f"From {name.title()} at {z}", "nested": [{"x": name}]})
    assert name not in json.dumps(clean).lower() and z not in json.dumps(clean) and len(hits) == 3


def test_full_flow_over_stdio(tmp_path):
    """Exactly what the Claude desktop app does: JSON arguments over stdio."""
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    def payload(res):
        assert not res.isError, res.content
        return json.loads(res.content[0].text)

    async def go():
        env = dict(os.environ, AIRLOCK_HOME=str(tmp_path / "Airlock"))
        params = StdioServerParameters(command=sys.executable, args=["-m", "airlock.mcp_server"], env=env)
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                tools = {t.name for t in (await s.list_tools()).tools}
                prompts = {p.name for p in (await s.list_prompts()).prompts}
                start = payload(await s.call_tool("start_deposit", {"check_scans_file": str(DEFAULTS["checks"]),
                                                                    "donor_file": str(DEFAULTS["donors"]), "deposit_batch": "B1"}))
                dep = start["deposit_id"]
                for page in range(1, start["pages"] + 1):
                    got = payload(await s.call_tool("get_checks", {"deposit_id": dep, "page": page}))
                    rec = payload(await s.call_tool("record_decisions", {"deposit_id": dep, "decisions": [_stand_in(i) for i in got["checks"]]}))
                    assert not rec["problems"]
                done = payload(await s.call_tool("finish_deposit", {"deposit_id": dep}))
                q = payload(await s.call_tool("review_queue", {"deposit_id": dep, "limit": 1}))
                res = payload(await s.call_tool("resolve_checks", {"deposit_id": dep, "resolutions": [{"scan_ref": q["items"][0]["scan_ref"], "decision": "NEW"}]}))
                return tools, prompts, done, res

    tools, prompts, done, res = asyncio.run(go())
    assert {"find_check_files", "start_deposit", "get_checks", "record_decisions", "finish_deposit",
            "review_queue", "resolve_checks", "list_deposits", "open_results"} <= tools
    assert {"match_checks", "review_checks"} <= prompts
    assert done["ready_to_key"] + done["needs_you"] == 40 and res["still_needs_you"] == done["needs_you"] - 1
    receipt = json.loads((tmp_path / "Airlock" / done["folder"].split("/")[-1] / "privacy_receipt.json").read_text())
    assert receipt["leak_guard"]["leak_hits"] == 0 and receipt["leak_guard"]["sent_to_claude"] == 40
