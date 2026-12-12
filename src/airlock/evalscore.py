"""Score a run against the Impact Lab's Track B answer key. Sample data only.

Precision comes first: an AUTO match that names the wrong donor is the one unacceptable
outcome. Every other tier goes to a person, so a wrong suggestion there costs a minute, not a
mis-recorded gift.
"""

from __future__ import annotations

import json
from collections import Counter
from decimal import Decimal
from pathlib import Path

from .load import read_csv


def score(decisions_path: Path, key_path: Path) -> dict:
    data = json.loads(decisions_path.read_text())
    rows = data["decisions"]
    key = {r["scan_id"]: r for r in read_csv(key_path)}
    n = len(rows)
    tiers = Counter(r["tier"] for r in rows)
    out = {"run": data["meta"].get("mode"), "generated": data["meta"].get("generated"), "checks": n, "tiers": dict(tiers)}

    auto_ok = auto_bad = conf_ok = conf_bad = person_hint_ok = new_ok = new_bad = 0
    truth_new = sum(1 for r in rows if key[r["scan_id"]]["true_constituent_id"] == "NEW")
    appeal_ok = amount_ok = 0
    rules_match_ok = rules_match_bad = claude_match_ok = claude_match_bad = 0
    misses = []
    for r in rows:
        k = key[r["scan_id"]]
        truth = k["true_constituent_id"]
        got = r["donor_id"]
        tier = r["tier"]
        if tier == "AUTO":
            auto_ok += got == truth
            auto_bad += got != truth
        elif tier == "CONFIRM":
            conf_ok += got == truth
            conf_bad += got != truth
        elif tier == "PERSON":
            person_hint_ok += got == truth
        elif tier == "NEW":
            new_ok += truth == "NEW"
            new_bad += truth != "NEW"
        appeal_ok += (r["appeal"] or "") == k["appeal_code"]
        try:
            amount_ok += Decimal(str(r["amount_to_record"])) == Decimal(k["amount_to_record"])
        except Exception:
            pass
        if r["rules"] and r["rules"]["decision"] == "MATCH":
            rules_match_ok += r["rules"]["donor_id"] == truth
            rules_match_bad += r["rules"]["donor_id"] != truth
        if r["claude"] and r["claude"]["decision"] == "MATCH":
            claude_match_ok += r["claude"]["donor_id"] == truth
            claude_match_bad += r["claude"]["donor_id"] != truth
        wrong = (tier in ("AUTO", "CONFIRM") and got != truth) or (tier == "NEW" and truth != "NEW") or (truth == "NEW" and tier in ("AUTO", "CONFIRM"))
        if wrong:
            misses.append({"scan_id": r["scan_id"], "tier": tier, "ours": got, "truth": truth, "why_tricky": k.get("why_tricky", "")})

    out.update({
        "auto_correct": auto_ok, "auto_wrong": auto_bad,
        "auto_precision": round(auto_ok / (auto_ok + auto_bad), 4) if auto_ok + auto_bad else None,
        "confirm_suggestion_correct": conf_ok, "confirm_suggestion_wrong": conf_bad,
        "person_hint_correct": person_hint_ok,
        "new_correct": new_ok, "new_wrong": new_bad, "truly_new_in_key": truth_new,
        "appeal_correct": appeal_ok, "amount_correct": amount_ok,
        "rules_key_match_correct": rules_match_ok, "rules_key_match_wrong": rules_match_bad,
        "claude_key_match_correct": claude_match_ok, "claude_key_match_wrong": claude_match_bad,
        "hands_free_or_one_click": auto_ok + conf_ok,
        "misses": misses,
    })
    print(f"Eval ({out['run']}, {n} checks): tiers {dict(tiers)}")
    print(f"  AUTO: {auto_ok} correct, {auto_bad} wrong  (precision {out['auto_precision']})")
    print(f"  CONFIRM suggestions: {conf_ok} correct, {conf_bad} wrong | PERSON with the right hint: {person_hint_ok}")
    print(f"  NEW: {new_ok} correct, {new_bad} wrong (key has {truth_new} truly new)")
    print(f"  Appeal correct {appeal_ok}/{n} | Amount correct {amount_ok}/{n}")
    print(f"  Rules key alone: MATCH {rules_match_ok} right / {rules_match_bad} wrong | Claude key alone: MATCH {claude_match_ok} right / {claude_match_bad} wrong")
    print(f"  Misses needing attention: {len(misses)}")
    return out
