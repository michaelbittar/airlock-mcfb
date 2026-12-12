# PLAN — "Airlock" — matching mailed checks to donors without Claude ever seeing a name (Problem 4, Track B)

## Context
Written 10:05 AM CST, Sat Dec 12, 2026, at the Houston Claude Code Impact Lab. **Submissions close at 3:30 PM.** The team lead asked for three things:
- pick the problem with the best ROI and the best chance to win that is also easy to demo
- write the plan into `docs/`
- keep running notes so that, if they win, the Montgomery County Food Bank's (MCFB's) coding agent can pick the project up

Sources: the briefs in the GitHub repo (read with `gh`), the builder-pack page, and a read-only profile of every sample CSV. The answer keys were not opened.

## Decision: Problem 4, Track B (mailed checks)
Scores are my estimates against the four judging areas, 1–5. All four areas count equally; a tie goes to Impact.

| Problem | Hook in the sample data | Impact | Works (can it be proven?) | Scale | Innovation | Other teams likely on it |
|---|---|---|---|---|---|---|
| 1 Near-date food | 37 pallets (29,792 lbs) have ≤2 days left; 92% of those cases are on no order | 5 | 3 (no ground truth) | 4 | 3 | many |
| 2 Donors to call | 356 donors gave last fiscal year but not this one; their last gifts total $197,830 | 4 | 3 | 4 | 2 | many |
| 3 Partner ordering | 73% of orders carry comment-box text; 29% of orders changed before the truck | 4 | 4 | 4 | 3 | many |
| 4A Monthly reports | 36 of 90 reports came in late; 15 mistakes are planted on purpose | 4 | 5 (answer key) | 4 | 3 | few |
| **4B Mailed checks** | **120 checks; 64 have no ID or barcode on the slip; 49 slip notes ask for something** | 4 | **5 (answer key)** | **5** | **5** | **few** |

Why 4B wins:
- **It answers the question MCFB itself says can't be solved yet.** Today donor names can't go into Claude, so AI can't be used to match checks. Airlock matches them anyway, and no name ever reaches Claude. That is the innovation.
- **The proof is a scoreboard.** Score the result against the 120-check answer key after the build: zero wrong auto-matches, every uncertain check sent to a person with its reason.
- **The value is hidden in the mail.** The slips carry:
  - 14 "Use for Backpack program" notes: restricted gifts Accounting has to record correctly
  - 11 "Monthly? how do I sign up" notes: revenue
  - 15 "Please no more mail, email is fine" notes
  - 9 "New address on back" notes
  - 5 checks where the amount in numbers and the amount in words disagree
- **Scale story.** The same name-blind "airlock" would let MCFB use Claude on any donor data, starting with Problem 2.
- **Timing.** Year-end checks arrive now and through December 31.

Runner-up: Problem 1. It has the biggest mission number, but many teams will pick it and it has no ground truth.

## What we build
**For one person:** the Development Coordinator who matches each check to a donor and keys it into Raiser's Edge, MCFB's donor database. We get their name in the room, and they become the named owner. Accounting and the part-time Donor Relations Coordinator also use the outputs.

**Inputs** (the sample files mirror exports MCFB already has):
- `p4b_check_scans.csv`: scanned check fields
- `p2_constituents.csv`: the Raiser's Edge donor file
- `p2_gifts.csv`: giving history, used only for giving-pattern features
- `p2_appeals.csv`: appeal codes

**Pipeline.** Everything to the left of Claude runs locally:
```
check scans + donor file ──► [1 Local: normalize + find candidates + score] ──► evidence (IDs + scores, no names)
                                                                                    │  leak guard: scan every payload; block it if any name token, ZIP or check number is found
                                                                                    ▼
[3 Local: re-attach names, write outputs] ◄── decision JSON ◄── [2 Claude: decide + explain + read slip notes]
```

**Step 1: local first key.** This step never calls Claude.
- Parse the barcode (`*C104775|26HOL-DM*`) and the printed slip ID, and check they agree.
- Split joint names (`A & B`), detect initials, and detect trusts and organizations.
- Convert written amounts to numbers. The written amount is the legal amount.
- Find candidate donors by ID, surname and ZIP.
- Score each candidate on: surname similarity, given-name fit, ZIP match, record type, check-giving history, and whether the amount fits that history.
- Make a rules-only decision.

**Step 2: Claude, the second key.**
- Claude sees only a Pydantic `CheckEvidence` schema that has no name, address, ZIP or check-number fields at all.
- It returns a structured `Decision`:
  - MATCH, REVIEW or NEW, with the donor ID for a MATCH
  - confidence, and a one-line reason for the reviewer
  - the amount to record, the appeal, and a fund suggestion
  - actions: monthly interest, email-only, address change, tribute card
- Model: `claude-opus-5-5`, using structured outputs (`messages.parse`) with effort set explicitly.
- Server-side refusal fallbacks are on (`fallbacks="default"`, beta `server-side-fallback-2026-07-01`).
- The system prompt is cached. Requests run 8 at a time.
- Every response is saved on disk under a hash of its payload, so the demo replays offline and gives the same answers every run.
- Message Batches is not used: it runs asynchronously, which is wrong for a live demo.

**Two-key policy:**
- **Auto:** the rules and Claude independently name the same donor.
- **Confirm:** Claude suggests one of the rule candidates, with a reason. The coordinator confirms with one click.
- **Person:** a conflict, no candidate, or Claude says REVIEW.
- **NEW:** both keys agree the donor isn't on file, so staff create the record.
- Nothing is written into Raiser's Edge; a person keys every gift.

**Outputs, in shapes staff already use:**
- `keying_sheet.xlsx`, one tab per deposit batch, in the order gifts are keyed in Raiser's Edge
- `review_queue.csv`, each row with the exact question for the person
- `donor_relations_actions.csv`, listed by donor ID
- `batch_totals.csv`, for Accounting to reconcile against the deposit
- `privacy_receipt.json`: every payload sent and the leak-scan result (0 hits)
- `report.html`: one demo page showing "what Claude saw" next to "what the coordinator sees"

## Repo and handoff trail (`/Users/mimo/Projects/anthropic_hackathon`, `git init`)
- **`docs/PLAN.md`**: this plan. Written first.
- **`docs/BUILD_LOG.md`**: one timestamped entry per milestone, recording what changed, the commands, the numbers and what comes next.
- **`docs/DECISIONS.md`**: numbered decisions with context, choice and why.
- **`docs/DATA_RULES.md`**: field by field, what Claude sees and what it never sees. This is a draft of the "agreed list of what data it may see" that MCFB's brief requires.
- **`docs/HANDOFF.md`**: the owner, how to run it on Monday, what's real and what's faked, next steps, open questions.
- **`docs/DEMO.md`**: the 90-second video script, the 3-minute live script, and prep for likely questions.
- **`CLAUDE.md`**: the rules for any coding agent. Never open real exports in Claude. Never add name fields to the evidence schema. The leak test must pass. Append to `BUILD_LOG.md` after every change.
- **`README.md`**: filled in from the hackathon's `TEAM-README-TEMPLATE.md`.
- **Code:**
  - `src/airlock/`: `load.py`, `normalize.py`, `match.py`, `evidence.py` (schema, redaction, leak guard), `claude_key.py`, `decide.py`, `outputs.py`, `cli.py`
  - `tests/`: the leak test, plus amount, barcode and joint-name parsing
  - `eval/score.py`
- **Data:** `data/sample/` holds the 4 CSVs; `data/answer-keys/` holds the Track B key, used only by `eval`.
- **`.gitignore`:** `.env`, `out/`, `.cache/`, `reference/` (the hackathon repo clone), `prompt.md`.
- **Environment:** `uv` with Python pinned to 3.12 (the installed 3.15 may lack wheels). Dependencies: `anthropic`, `pydantic`, `rapidfuzz`, `openpyxl`.
- **Credentials:** `ant auth login`, or export `ANTHROPIC_API_KEY` in your shell. Never put a key in the repo.

## Milestones (each ends with a `BUILD_LOG.md` entry)
| By | Milestone | Done when |
|---|---|---|
| 10:40 | M0 Setup: repo, `uv`, data copied, docs skeleton, `CLAUDE.md`. Spend 10 minutes with MCFB staff (questions below) | `uv run airlock --help` works |
| 12:00 | M1 Local skeleton: load → normalize → candidates → rules decision → keying sheet, all 120 checks | runs end to end with no API |
| 12:30 | M2 Evidence schema, redaction, leak guard, payload log | the leak test passes on all 120 payloads |
| 13:45 | M3 Claude second key, two-key policy, actions, all outputs, replay cache | the full run finishes and replays offline |
| 14:15 | M4 First time the answer key is opened: run `eval`, fix the top misses, build `report.html` | zero wrong auto-matches |
| 15:15 | M5 Write `README`, `HANDOFF` and `DEMO`; record the 90-second video; push a public repo (with your OK) | form submitted by 3:30 |

Cut lines:
- If behind at 13:30, drop `report.html` and demo from the xlsx and the terminal summary.
- A local file-picker web page is a stretch goal only.
- If there are teammates: the idea person interviews staff and owns `DEMO.md`; the designer owns the keying sheet and the report; the presenter records the video.

## Ask MCFB staff first (answers go into `DECISIONS.md`)
1. Who keys checks today (our owner)? How long does a 40-check batch take?
2. Is a joint check credited to the household record or to one person?
3. Do "backpack" and "for the kids" memos mean the restricted Backpack fund?
4. When numbers and words disagree, do you record the written amount?
5. What fields does the bank deposit or scanner export actually have?
6. How are "no more mail" requests and address changes recorded?
7. Is it acceptable for Claude to see donor IDs, amounts, appeal codes and match scores?

## Pitch shape (detail goes in DEMO.md)
"MCFB said AI can't touch check matching, because donor names can't go into Claude. Airlock matches 120 holiday checks, and no name ever reaches Claude." Then the demo:
- the input
- the run
- the auto, confirm, person and new counts, against the answer key
- the 11 monthly-giving asks and 14 Backpack gifts found
- the privacy receipt: 0 names

It closes on the coordinator finishing an 85-check mailing before lunch.

## Verification
- `uv run pytest`: the leak test serializes every payload and finds 0 donor or payer name tokens, ZIP codes or check numbers. It also tests the amount, barcode and joint-name parsers.
- `uv run airlock run` on the sample data produces all outputs. Running it again with the network off gives the same outputs from the cache.
- `uv run airlock eval`, against the answer key, reports:
  - the auto-match precision (target 100%)
  - the share of checks auto-matched or confirmed
  - whether NEW donors were detected
  - whether the appeal code and amount are correct
  - rules-only results next to two-key results, which shows what Claude adds
- Fresh-clone check: follow the README steps exactly, from a clean shell.
- `BUILD_LOG.md` has an entry for every milestone, and `CLAUDE.md` lets a new agent continue without this conversation.

## Status
The live record of progress is `docs/BUILD_LOG.md`. Every choice made along the way is in `docs/DECISIONS.md`.
