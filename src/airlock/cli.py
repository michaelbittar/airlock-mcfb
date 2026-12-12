"""airlock: the command line for the technical owner and for scoring. Staff use the Claude desktop extension instead (see docs/HANDOFF.md).

  airlock run     match a deposit's checks and write the keying sheet, review queue, actions, batch totals and privacy receipt
  airlock show    print exactly what Claude saw for one check
  airlock eval    score a run against the answer key (sample data only)
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .claude_key import MODEL, ClaudeKey
from .load import DEFAULTS, ROOT
from .pipeline import finish, prepare
from .report import render


def cmd_run(args) -> int:
    p = prepare(args.checks, args.donors, args.gifts, args.zips, args.appeals)
    use_claude = not args.rules_only
    answers: dict[str, tuple] = {}
    if use_claude:
        key = ClaudeKey(Path(args.cache), effort=args.effort, offline=args.offline)
        todo = [it for it in p.items if not it.leak_hits]
        done, lock = [0], threading.Lock()

        def work(it):
            out = key.decide(it.evidence)
            with lock:
                done[0] += 1
                print(f"\r  Claude second key: {done[0]}/{len(todo)}", end="", flush=True)
            return it.check.scan_id, out

        with ThreadPoolExecutor(max_workers=args.workers) as ex:
            for scan_id, out in ex.map(work, todo):
                answers[scan_id] = out
        print()
    finals, meta, summary = finish(p, answers, use_claude, Path(args.out),
                                   mode="two-key (API)" if use_claude else "rules-only",
                                   model=MODEL if use_claude else None, effort=args.effort if use_claude else None)
    t, sources = summary["tiers"], meta["claude_sources"]
    print(f"Airlock {meta['mode']}: {len(finals)} checks from {meta['inputs']['checks']}")
    print(f"  AUTO {t.get('AUTO', 0)} | CONFIRM {t.get('CONFIRM', 0)} | PERSON {t.get('PERSON', 0)} | NEW {t.get('NEW', 0)}")
    print(f"  Claude answers: {sources}")
    print(f"  Leak guard: {meta['privacy']['leak_hits']} payloads blocked; {meta['privacy']['forbidden_name_tokens']} name tokens watched")
    print(f"  Follow-ups: {dict(summary['actions'])}")
    print(f"  Wrote {args.out}/: keying_sheet.xlsx, review_queue.csv, donor_relations_actions.csv, batch_totals.csv, privacy_receipt.json, report.html")
    if sources.get("unavailable"):
        print(f"  NOTE: {sources['unavailable']} checks had no Claude answer and were sent to a person (offline, no API key, or an API error).")
    return 0


def cmd_show(args) -> int:
    p = prepare(args.checks, args.donors, args.gifts, args.zips, args.appeals)
    it = p.by_scan().get(args.scan_id)
    if not it:
        print(f"No check {args.scan_id}", file=sys.stderr)
        return 1
    c = it.check
    print("=== What the coordinator holds (paper check, local only) ===")
    print(f"  payer: {c.payer_raw} | ZIP {c.payer_zip} | check #{c.check_number} | ${c.amount_numeric} | memo: {c.memo_raw!r} | slip note: {c.note_raw!r}")
    print(f"=== Rules key === {it.rules.decision} {it.rules.donor_id or ''}: {it.rules.reason}")
    print("=== What Claude sees (the whole payload) ===")
    print(it.evidence.model_dump_json(indent=1))
    print(f"=== Leak guard === {'BLOCKED ' + str(it.leak_hits) if it.leak_hits else 'clean: no name, ZIP or check number'}")
    return 0


def cmd_eval(args) -> int:
    from .evalscore import score
    report = score(Path(args.out) / "decisions.json", Path(args.key))
    (Path(args.out) / "eval.json").write_text(json.dumps(report, indent=1))
    render(Path(args.out))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="airlock", description="Match mailed checks to donor IDs. Claude never sees a donor name.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def inputs(sp):
        sp.add_argument("--checks", default=str(DEFAULTS["checks"]), help="check scan export (CSV)")
        sp.add_argument("--donors", default=str(DEFAULTS["donors"]), help="Raiser's Edge donor export (CSV)")
        sp.add_argument("--gifts", default=str(DEFAULTS["gifts"]), help="Raiser's Edge gift export (CSV)")
        sp.add_argument("--zips", default=str(DEFAULTS["zips"]), help="service-area ZIP list (CSV)")
        sp.add_argument("--appeals", default=str(DEFAULTS["appeals"]), help="appeals export (CSV); an appeal code is sent only if it is in this file")

    run = sub.add_parser("run", help="match a deposit's checks and write the outputs")
    inputs(run)
    run.add_argument("--out", default="out")
    run.add_argument("--rules-only", action="store_true", help="local key only; never calls Claude")
    run.add_argument("--offline", action="store_true", help="use cached Claude answers only; no network")
    run.add_argument("--effort", default="medium", choices=["low", "medium", "high", "xhigh", "max"])
    run.add_argument("--workers", type=int, default=8)
    run.add_argument("--cache", default=str(ROOT / ".cache" / "claude"), help="folder of saved Claude answers; a new folder forces fresh calls")
    run.set_defaults(fn=cmd_run)

    show = sub.add_parser("show", help="print exactly what Claude saw for one check")
    inputs(show)
    show.add_argument("scan_id")
    show.set_defaults(fn=cmd_show)

    ev = sub.add_parser("eval", help="score a run against the answer key (sample data only)")
    ev.add_argument("--out", default="out")
    ev.add_argument("--key", default=str(ROOT / "data" / "answer-keys" / "p4b_ANSWER_KEY_check_matches.csv"))
    ev.set_defaults(fn=cmd_eval)

    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
