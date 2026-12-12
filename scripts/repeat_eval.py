"""Compare two runs of the same checks: does Claude give the same answer twice?

  uv run airlock run --out out/two-key                                   # the run of record
  uv run airlock run --out out/repeat --cache .cache/claude-repeat       # the same payloads, fresh calls
  uv run airlock eval --out out/repeat
  uv run python scripts/repeat_eval.py out/two-key out/repeat            # writes out/repeat_eval.json

A check that is auto-matched in one run and sent to a person in the other is a cost (a minute of review), not an
error. A check auto-matched to two different donors would be an error; the script counts those separately.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(folder: str) -> tuple[dict, dict]:
    run = ROOT / folder
    rows = {r["scan_id"]: r for r in json.loads((run / "decisions.json").read_text())["decisions"]}
    score = json.loads((run / "eval.json").read_text()) if (run / "eval.json").exists() else {}
    return rows, score


def main() -> None:
    a_dir, b_dir = (sys.argv[1:3] + ["out/two-key", "out/repeat"])[:2] if len(sys.argv) < 3 else sys.argv[1:3]
    a, sa = load(a_dir)
    b, sb = load(b_dir)
    ids = sorted(set(a) & set(b))

    def answer(r):
        c = r.get("claude") or {}
        return c.get("decision"), c.get("donor_id")

    same_answer = sum(answer(a[i]) == answer(b[i]) for i in ids)
    same_decision = sum(answer(a[i])[0] == answer(b[i])[0] for i in ids)
    same_tier = sum(a[i]["tier"] == b[i]["tier"] for i in ids)
    auto_a = {i for i in ids if a[i]["tier"] == "AUTO"}
    auto_b = {i for i in ids if b[i]["tier"] == "AUTO"}
    def notes(r):  # what Claude read from the memo and slip note
        c = r.get("claude") or {}
        return sorted(x["type"] for x in c.get("actions") or []), c.get("fund")

    same_notes = sum(notes(a[i]) == notes(b[i]) for i in ids)
    out = {
        "runs": [a_dir, b_dir], "checks": len(ids), "same_follow_ups_and_fund": same_notes,
        "claude_same_answer": same_answer, "claude_same_decision": same_decision, "same_tier": same_tier,
        "auto_in_both": len(auto_a & auto_b), "auto_in_one_only": len(auto_a ^ auto_b),
        "auto_to_different_donors": sum(a[i]["donor_id"] != b[i]["donor_id"] for i in auto_a & auto_b),
        "auto_wrong": [sa.get("auto_wrong"), sb.get("auto_wrong")],
        "auto_correct": [sa.get("auto_correct"), sb.get("auto_correct")],
    }
    (ROOT / "out" / "repeat_eval.json").write_text(json.dumps(out, indent=1))
    print(f"{len(ids)} checks, run twice with the same payloads:")
    print(f"  Claude gave the same answer (decision and donor ID) on {same_answer}; the same decision on {same_decision}")
    print(f"  Same final tier on {same_tier}. Auto-matched in both runs: {out['auto_in_both']}; in one run only: {out['auto_in_one_only']}")
    print(f"  Auto-matched to different donors in the two runs: {out['auto_to_different_donors']}")
    print(f"  Wrong auto-matches against the answer key: {out['auto_wrong']}")
    print(f"  Same follow-ups and fund read from the notes: {same_notes}")


if __name__ == "__main__":
    main()
