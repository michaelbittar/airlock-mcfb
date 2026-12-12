# Build log

One entry per milestone or meaningful change, newest last. Each entry records the time (CST), what changed, the commands, the results and what's next. Written so that a person or coding agent who wasn't in the room can follow along.

## 2026-12-12 10:01–10:05: research and problem choice
- Read the Impact Lab repo with `gh`: the README, CLAUDE.md, the four briefs, data/README, JUDGING and SUBMITTING. Also read the builder-pack page.
- Profiled every sample CSV, reading counts only. The answer keys were not opened.
- Data hooks used to choose the problem:
  - **P1:** 37 pallets (29,792 lbs) have ≤2 days left, and 92% of those cases are on no order.
  - **P2:** 356 solicitable donors gave last fiscal year but not yet this one; their last gifts total $197,830.
  - **P3:** 73% of orders have comment-box text, and 29% of orders had a line cut.
  - **P4A:** 36 of 90 reports were late.
  - **P4B:** 120 checks. 56 have a slip ID or barcode and 64 have neither. 5 have numbers that disagree with the words. The slip notes break down as:
    - 15 "Please no more mail, email is fine"
    - 14 "Use for Backpack program"
    - 11 "Monthly? how do I sign up"
    - 9 "New address on back"
- Decision: Problem 4, Track B (D1). The full plan is in `docs/PLAN.md`.

## 2026-12-12 10:07–10:15: M0 setup
- `git init` (branch `main`).
- Cloned the Impact Lab repo into `reference/`, which is gitignored.
- Copied the Track B inputs into `data/sample/`:
  - `p4b_check_scans.csv`
  - `p2_constituents.csv`
  - `p2_gifts.csv`
  - `p2_appeals.csv`
  - `shared_zip_codes.csv`
- Copied the answer key into `data/answer-keys/`. It is not read until M4.
- `uv init --package --name airlock --python 3.12`
- `uv add anthropic pydantic rapidfuzz openpyxl`
- `uv add --dev pytest`
- The installed anthropic SDK is 2.20.0. `messages.parse` accepts both `output_format` and `output_config`.
- Wrote:
  - `docs/PLAN.md`, `docs/DECISIONS.md` (D1–D7), `docs/DATA_RULES.md` (draft), `docs/HANDOFF.md`, `docs/DEMO.md`
  - `CLAUDE.md`, `.gitignore`, `README.md`
- Next: M1, the local skeleton. It loads, normalizes and finds candidates, then writes the rules-key decision to a keying sheet for all 120 checks, without calling the API.

## 2026-12-12 10:15–10:18: M1 local skeleton and M2 airlock (both ahead of schedule)
- **Code in `src/airlock/`:**
  - `normalize.py`: parses payer names (individual, joint, initial-only, trust), written amounts and barcodes
  - `load.py`: loads the exports; the amount to record is the written amount
  - `match.py`: the donor index with giving history from `p2_gifts.csv`, candidate search by slip ID, barcode, exact surname and close surname, feature scoring, and a conservative rules key
  - `evidence.py`: the `CheckEvidence` schema, redaction and `LeakGuard`
  - `claude_key.py`, `decide.py`, `outputs.py`, `cli.py`, `evalscore.py`
- **Data finding:** the 906 individual and household donors share only 40 surnames, about 25 per surname. A surname alone is therefore never enough evidence; the first name and ZIP decide.
- **Rules-only run:** `uv run airlock run --rules-only --out out/rules-only`
  - Result: 120 checks, CONFIRM 82, PERSON 16, NEW 22. (In rules-only mode there is one key, so MATCH becomes CONFIRM.)
  - Leak guard: 0 payloads blocked, 110 name tokens watched.
  - Follow-ups:
    - 27 fund designations
    - 15 email-only requests
    - 14 tribute gifts
    - 11 monthly-giving asks
    - 9 address changes
  - Batch totals: B1 $4,655.00, B2 $4,045.00, B3 $3,785.00. There are 5 amount conflicts: 1 in B1, 0 in B2 and 4 in B3.
- **Policy change:** a check from a trust or organization now goes to REVIEW whenever records share its surname, never straight to NEW. Pointing a trust gift at a new record is a judgment for a person, not for rules. (This came from the general rule, not from the answer key.)
- **Tests:** `uv run pytest`, 8 passed.
  - parsers: amounts in words, barcodes, joint, initial-only and trust names
  - leak test: all 120 payloads clean; the schema has no identifying fields; redaction scrubs names, long numbers, phones and emails; the guard catches a planted leak that skipped redaction
- **Next:** M3, the Claude second key. It needs `ANTHROPIC_API_KEY` from the day's Console credits. While waiting: `report.html`.

## 2026-12-12 10:25–10:40: the subscription path (Claude desktop extension)
- **Why:** the team lead pointed out that MCFB staff are non-technical and use Claude subscriptions, not API keys (D8).
- **Built:**
  - `src/airlock/pipeline.py`: a shared `prepare()` and `finish()` for both paths. The CLI was refactored onto it.
  - `src/airlock/mcp_server.py`: a local MCP server for the Claude desktop app.
    - Tools: `find_check_files`, `start_deposit`, `get_checks` (20 per page), `record_decisions`, `finish_deposit`. Prompt: `match_checks`.
    - A MATCH naming a donor that isn't a candidate is rejected.
    - Outputs go to `~/Documents/Airlock/<date time>`.
  - The decision policy is now `POLICY` in `claude_key.py`, shared by the API system prompt and the desktop extension.
  - `uv add "mcp<2"`, because mcp 2.x renamed FastMCP. Added the `airlock-mcp` entry point.
- **Tests:** `uv run pytest`, 11 passed. New in `tests/test_mcp_server.py`:
  - the full desktop flow on 120 checks, with stand-in decisions
  - an out-of-candidate MATCH is rejected
  - the server starts over stdio and lists its 5 tools and 1 prompt
- **Docs:** `HANDOFF.md` was rewritten for non-technical daily use plus a one-time IT setup. Also updated `README.md` ("How to try it"), `DATA_RULES.md` (two ways in) and `DECISIONS.md` (D8).
- **Next:**
  - with the user's OK, register the server in their Claude Desktop config to try it live
  - M3 scoring: either a desktop run, then `airlock eval --out <folder>`, or the API path if a key is available
- **10:45 follow-up:**
  - `tests/test_full_flow_over_stdio` now drives the whole desktop flow through the real MCP protocol, as Claude Desktop does: JSON arguments over stdio, then 120 checks to the keying sheet. It asserts the receipt shows 120 payloads sent and 0 leak hits.
  - Added the `open_results` tool, which opens the keying sheet, report or folder for the user.
  - `find_check_files` now shows `~/` paths rather than full home paths. `uv run pytest`: 11 passed.
- **10:50:**
  - `start_deposit` takes an optional `deposit_batch` ("B1"), so the coordinator can work one bank deposit at a time. This also keeps the live demo to 40 checks.
  - Checked the exact Claude Desktop launch command (`uv --directory <repo> run airlock-mcp`) from an MCP client: the server starts and lists its 6 tools.
  - Added the MCP demo moments to `docs/DEMO.md`. `uv run pytest`: 12 passed.

## 2026-12-12 ~11:05: what the MCFB CEO said (team lead's interview)
- **How MCFB uses Claude:** a Claude **Enterprise** subscription. No API keys. The CEO is not technical.
- **What he actually wants, in his words:** "I get like 75 donors a day and it's hard to actually work with. I want to see: did they donate before, are they a big donor, are there others I need to contact again." He wants **a list**.
  - Asked whether he wants something truly autonomous rather than something he uses Claude for, he said: "yes, exactly."
- **Implication:**
  - The chat-driven Claude-app flow (D8, and the "MCP as product" pivot) doesn't fit what he wants.
  - The donor export already holds the answers to his questions: `first_gift_date`, `last_gift_date`, `gift_count`, `lifetime_giving_since_2024`, `largest_gift`, `gave_fy25/26/27`, `giving_society_fy26`, `assigned_to`, `do_not_solicit`.
  - So a daily list can be built locally and unattended, without Claude.
- **Sizing on the sample data:**
  - Inputs: the 120 checks, the rules-only suggested matches (unconfirmed), and the gift history.
  - Gifts from returning donors: 80. Of those, 35 came back after 12+ months, 33 were the donor's largest gift ever, and 27 were at least double their usual gift.
  - First gifts on record: 2. Checks with no donor record: 22. Checks a person must match: 16.
  - Others to contact: 219 donors with 2+ holiday-mail gifts and nothing since Nov 1 (do-not-solicit excluded). Their usual holiday gifts total about $37,782.
- **Proposed pivot (awaiting the team lead's OK):**
  - an autonomous daily donor brief, from an inbox folder or a 7 AM schedule
  - Claude Enterprise kept for questions and judgment calls through the existing extension
  - an API key added later as an option, so Claude can act as an unattended second key
- **Paused:** the `.mcpb` installer build. Claude Code's auto-mode safety check blocked the build command twice.

## 2026-12-12 ~11:05–11:27: M3 and M4. Live Claude run, cost, and the blind score
- **Decision context:**
  - The team lead locked in Track B; the CEO's "75 donors a day" is mostly the holiday mail.
  - MCFB staff said they have both an Enterprise subscription and a $5,000 API budget. API use must be justified by its cost.
  - Choice: the hands-free API run is the main path (D9). The Enterprise add-on is kept for review and as a zero-cost fallback.
- **Smoke test:** one live call on SCAN-0005, 5.2 s, 1,540 input and 226 output tokens.
- **Full run:** `uv run airlock run --out out/two-key --effort medium --workers 8`.
  - Results: AUTO 75, CONFIRM 4, PERSON 19, NEW 22. Leak guard: 0 payloads blocked.
  - Cost from the saved metadata: 94,609 input and 40,219 output tokens = **$1.18 for 120 checks, about $0.0099 a check** at the Opus 5.5 list price ($4 / $20 per million tokens).
  - Projections: 75 checks a day ≈ $0.74. A 50-day season ≈ $37. 250 days at that pace ≈ $185 (under 4% of the $5,000 API budget).
- **Follow-ups added:** from giving history, `thank_you_card` ($100 or more, MCFB's current card rule), `new_donor_welcome` and `returning_donor_thanks` (first gift in 12 or more months). Offline replay: `uv run airlock run --offline --out out/two-key`.
- **BLIND SCORE**, the first time the answer key was opened, via `uv run airlock eval --out out/two-key`:
  - AUTO: **75 correct, 0 wrong (precision 1.0)**.
  - CONFIRM: 4 correct, 0 wrong. PERSON with the right hint: 15 of 19.
  - NEW: 14 correct, **8 wrong** (existing donors called new). The key has 15 truly new.
  - Appeal 120/120. Amount 120/120.
  - Each key alone: the rules made 82 MATCHes, all right. Claude made 80 MATCHes, 79 right and **1 wrong; the two-key policy caught it**.
- **Rules-only, for comparison** (`--rules-only --out out/rules-only`): AUTO 0, CONFIRM 82 (all right), PERSON 16, NEW 22 (14 right, 8 wrong).
  - What Claude adds: 75 checks go from "a person must confirm" to hands-free, with zero errors.
- **General policy fix (D10), not tuned on answer rows:**
  - NEW never means "create a record". The tier help, the question and the welcome follow-up now say: search Raiser's Edge first; create a record only if nothing fits.
  - No score changes, because tiers are unchanged. The 8 wrong NEWs now lead to a search instead of a duplicate record.
  - The individual miss rows were not read.
- **Next:** demo visuals, README, HANDOFF and DEMO, then the video and submission.

## 2026-12-12 ~11:30–11:45: Visual demo page
- **Why:** the judges score "Works" and "Impact" from a few minutes of demo. The generic `report.html` dashboard didn't show the idea: a check goes in, names stay behind, and two keys decide.
- **What:** `demo/index.html`, built by `uv run python scripts/build_demo.py` from `demo/template.html`.
  - Data sources: `out/two-key` (`decisions.json`, `eval.json`, `privacy_receipt.json`, `batch_totals.csv`), plus token counts from the replay cache. No number is typed by hand (D11).
  - The hero is animated. The paper check and reply slip come from the sample CSV. Black bars land on the name, address and check number. Then the evidence packet that went to Claude appears, then the rules key, Claude's key and the verdict.
  - Five featured examples, also deep-linkable (`#SCAN-0001`, `#SCAN-0026`, `#SCAN-0045`, `#SCAN-0027`, `#SCAN-0023`).
  - Below the hero:
    - a 120-block grid (click any check);
    - a score band;
    - bars comparing each key alone with both keys;
    - sent and kept lists;
    - a keying-sheet preview with the same Status column as the xlsx;
    - follow-ups, deposit totals, and how it runs and what it costs.
- **Cost corrected: $1.24 for 120 checks**, about 1¢ a check.
  - The earlier $1.18 left out cache reads, which bill at $0.20 per million tokens.
  - Cache writes weren't recorded, so the true total may be up to about $0.10 higher. `claude_key.py` now records `cache_creation_input_tokens`.
  - 75 a day for 50 days ≈ $39, under 1% of the $5,000 API budget.
- **Guard:** `build_demo.py` refuses any run that isn't on `data/sample/`. The page shows the invented sample payer names on purpose: they are what stays on the desk.
- **Checked:**
  - Rendered in WebKit with scripts on (a small Swift screenshot tool, kept in the session scratchpad and not the repo), at 1400 px light and dark and at 400 px.
  - Fixed: the headline wrapped to 4 lines; the phone layout of the leak-guard divider collapsed; the season cost showed cents; suggested IDs on "Needs you" rows looked final.
  - Statements that held only for this run are now computed from the data.
- **Published** as a private claude.ai artifact (owner only): https://claude.ai/artifact/4vU3Waj4PAyebWqMfbSTRY
- **Trail fix:** the M3/M4 entry and D7, D9 and D10 had estimated times ahead of the clock. They are corrected from file times: the live run was 11:08–11:09, the scoring about 11:20–11:27.
- **Docs:** `docs/DEMO.md` rewritten with the real numbers:
  - the deep links;
  - the 90-second video and 3-minute live scripts;
  - answers to likely questions;
  - what's real, replayed and invented.
- **Tests:** `uv run pytest` gives 17 passed.
- **Next:**
  - README reframed around the hands-free run, with the add-on as fallback;
  - a HANDOFF touch-up;
  - record the video;
  - push the repo (with the team lead's OK);
  - submit by 3:30.

## 2026-12-12 ~12:05–12:40: one-screen walkthrough replaces the scrolling demo page
- **Why:** the team lead found the scrolling page confusing and asked for one screen, no scrolling, that anyone can follow: what goes in, what happens in the middle, what comes out, and how it reaches Raiser's Edge.
- **What:** `demo/template.html` is now a single 16:9 stage that scales to the window and plays eight steps for one check:
  1. the check arrives;
  2. the food bank's computer finds the donor in the donor file (rules key);
  3. the check passes through the airlock wall, half paper and half redacted;
  4. what Claude sees, next to what was left behind;
  5. Claude's answer;
  6. the two keys and the keying-sheet row;
  7. a person keying it into an illustrated Raiser's Edge form;
  8. the scoreboard for all 120 checks, with a real / invented / assumed note.
  - Controls: it autoplays; arrow keys step, space pauses, the chips at the top switch between five example checks. `?s=4` opens on a step and `?static` turns animation off.
  - The old scrolling page is kept as `demo/template.v1.html` and built to `demo/details.html` ("All the numbers").
- **Build script:** `scripts/build_demo.py` now also passes the sample donor names and ZIPs of each check's candidates, plus up to two other sample donors with the same surname, for step 2 (D12). It still refuses any run that isn't on `data/sample/`.
- **Finding to follow up:** the cached Claude answer for SCAN-0027 (`.cache/claude/e6fbe2f66995e9955b1a701e.json`, written 11:08 during the live run) names donor `C106818`, which is not one of the two candidates it was given (`C104818`, `C106476`), with the reason text "placeholder". `decide.py` rejected it and sent the check to a person, which is the behaviour we want. This is the "1 wrong Claude match" in the blind score. The page shows it under "Claude gets one wrong" and says the ID was never on the list. Not yet re-run to see whether the answer repeats.
- **Checked:** every step rendered in WebKit at 1600x900 for SCAN-0001, plus steps for SCAN-0023, 0026, 0027 and 0045. `uv run pytest`: 17 passed.
- **Next:** team lead reviews the walkthrough; then the free-text fix, the README, the video and the submission.

## 2026-12-12 ~12:35–13:30: the airlock rebuilt, three new measurements, and what Claude is for
- **Why:** the team lead asked for evals and corner cases other teams would not find, an honest answer to "why Claude at all", and a clear account of how names stay out. The sample is tidy, so the answer key alone could not show any of the three.
- **Finding: the first airlock leaked, and it also failed the other way.** Probed with invented hostile inputs before changing anything:
  - These crossed and were not blocked: the possessive of the payer's surname, a street address, a name not on file, two-letter names, a 7-digit phone number, a spelled-out email address, "acct ending 4417". Only the check's own number was blocked.
  - Hostile text in `scan_id`, the slip ID, the appeal code, the deposit batch and `check_date` crossed unblocked.
  - One donor named Null or True in the donor file blocked 120 of 120 sample checks. Holiday or Gift blocked 113 of 120.
  - `José García` in the donor file was read as first name "JOS", surname "A".
- **What changed:**
  - The airlock is now a closed vocabulary (D13). Every value sent is one of eight kinds (number, flag, label, id, code, date, ref, text), declared in `FIELD_KINDS` in `src/airlock/evidence.py`. A field with no kind blocks every payload. Notes cross word by word through `src/airlock/wordlist.py`; anything else becomes `[WORD]`, `[NAME]`, `[NUMBER]`, `[EMAIL]` or `[PHONE]`. The guard re-reads each finished payload by kind and fails closed.
  - `deposit_batch` is no longer sent. A scanner ID that is not a plain prefix and digits is replaced by `ROW-n`. A slip ID that is not in the donor file is not sent; Claude gets a yes/no flag instead. An appeal code is sent only if it is in the appeals file (`--appeals`).
  - The first airlock is frozen as `src/airlock/evidence_v1.py`. Only `scripts/leak_eval.py` imports it.
  - Name parser (D14): accents, apostrophes, titles and suffixes, `SURNAME, FIRST`, `A OR B`, hyphenated surnames, one-letter typos in surnames of five letters or more.
  - Same surname and same ZIP with no fitting first name goes to a person and is never called NEW (D15). When the slip belongs to someone else, the suggestion is the check writer's own record (D16).
  - New follow-ups: `mail_opt_out` (D17) and `read_the_note` (D22). The second fires when any note word was withheld and no request was found, or when most of the note was withheld.
  - Claude's instructions are at policy version v3. The model is unchanged: `claude-opus-5-5`.
- **Commands:**
  ```bash
  uv run pytest
  uv run airlock run --out out/two-key            # the run of record, 12:50
  uv run airlock eval --out out/two-key
  uv run airlock run --rules-only --out out/rules-only
  uv run airlock run --out out/repeat --cache .cache/claude-repeat
  uv run python scripts/repeat_eval.py out/two-key out/repeat
  uv run python scripts/stress_eval.py --claude   # 337 live calls
  uv run python scripts/leak_eval.py
  ```
- **Sample set, run of record** (`out/two-key`, 120 checks, scored through `airlock eval`):
  - AUTO 76 (76 right, 0 wrong). CONFIRM 4 (4 right). PERSON 33 (13 with the right suggestion). NEW 7 (6 right, 1 an existing donor; the key has 15 new donors and the other 9 go to a person under D15).
  - Appeal 120 of 120. Amount 120 of 120. Rules alone: 82 matches, 0 wrong. Claude alone: 80 matches, 0 wrong. 0 payloads held back. About a minute. $1.37, which is 1.1 cents a check.
  - This morning's run (`out/two-key-v1`) had AUTO 75, and one Claude answer named a donor ID that was not on its candidate list. Code rejected it. It has not recurred in about 700 later answers.
  - The NEW numbers are no longer a blind result: D15 was written after seeing the first score's count of wrong NEW calls. No answer rows were read.
- **Rules only** (`out/rules-only`): CONFIRM 82 (82 right), PERSON 31 (12 with the right suggestion), NEW 7 (6 right, 1 wrong).
- **Repeat run** (the same 120 payloads sent again): same tier 120 of 120, same decision 120 of 120, same decision and donor ID 118 of 120, auto-matched in both runs 76, auto-matched to different donors 0, same follow-ups and fund 114 of 120.
- **Stress set** (`scripts/stress_eval.py`, `data/stress/`, 253 checks in 12 classes, truth known from how each was built, never from the answer key):
  - Rules alone: 108 right, 0 wrong, 125 to a person (105 with the right suggestion), 20 called new and right.
  - Claude alone: 104 right, 0 wrong, 129 to a person (109), 20 new and right.
  - Two keys: AUTO 102 (0 wrong), CONFIRM 2 (2 right), PERSON 129 (109 right suggestions), NEW 20 (0 wrong). 0 held back.
  - The 20 "same surname and ZIP, first name not on file" checks all go to a person. That is the cost of D15.
  - The first name parser called 18 existing donors new (12 with accents, 3 `SURNAME, FIRST`, 3 `JR`). Now 0.
- **Stress notes** (84 notes written the way donors write):
  - Keyword rules on the raw note: every follow-up right on 38 of 84, fund right on 72, 7 false alarms.
  - Claude through the word list: 75 of 84, fund right on 81, 0 false alarms.
  - The 9 misses are words the list withheld: relocated, ADDR, house, IMO, IHO and three notes in Spanish. `read_the_note` marks 8 of those 9, and 32 of the 84 in all (24 of them notes Claude had read correctly).
  - The list kept 604 of 798 note words (76%). On the sample all 409 note words cross and no note changes. The list was not tuned on the stress notes, so the 75 stays reproducible.
- **Red-team** (`scripts/leak_eval.py`, `scripts/redteam_corpus.py`, `tests/test_redteam.py`): 377 hostile inputs, 488 planted secrets, 30 kinds.
  - First airlock: 297 of 377 inputs leaked, 378 of 488 secrets, 21 held back.
  - The rebuilt airlock at 12:51 still leaked on 39 inputs (42 secrets, 8 held back): names made only of list words, real surnames dropped from the watch list as "generic" (Church), organization donors' names, streets and employers made of list words, numbers spelled as words, scanner IDs that carry the check number or a ZIP, another number in the amount box, appeal codes named after a person, donor IDs that are really another number.
  - Fixes after that (D19): capitalised words are withheld where a name or address is expected (after "in memory of", a title, "from", an address or employer cue, a street word, a number, a sign-off); spelled-out numbers become `[NUMBER]`; a scanner ID that carries the check number, a ZIP or more than 6 digits becomes `ROW-n`; an amount equal to the check number or a ZIP, or over $1,000,000, is held back; a donor ID unlike the file's usual shape is held back; an appeal code must fit the code shape as well as be on file; an organization donor's name is watched as a phrase; real surnames are no longer dropped from the watch list.
  - Now: 1 of 377 inputs leaks, 1 of 488 secrets, 16 held back for a person. The one is the memo "For An Do" (D19).
  - Scale test: with the first airlock one donor named Null, True or False held back 120 of 120 sample checks, and Holiday, Gift, First, Last or Mail 113 of 120. Now 0 of 120 for all 18 such names.
- **What Claude is for, as measured (D21):**
  - Across 373 checks the rules were never wrong, and Claude caught no rules error.
  - Cross-tab of the two keys. Sample: both matched the same donor on 80 (76 AUTO, and 4 CONFIRM where words and numbers disagree); the rules matched 2 more that Claude sent to review. Stress: both matched on 102; the rules matched 6 more (two donors with the same full name) that Claude sent to review; Claude matched 2 initial-only checks the rules sent to review, both right, shown as CONFIRM.
  - So of the 190 checks the rules matched, 178 are ready to key. 4 of the other 12 wait for a glance at the amount, and 8 wait because Claude was unsure. The gate itself cost 8 hands-free checks.
  - 0 wrong in 178 auto-matches means a true error rate under about 1.7% at 95% confidence (rule of three), on invented data.
  - Claude's measured gain is reading notes (75 of 84 against 38) and being a second signature that fails in a different way from the rules. It is not a better matcher than the rules on this data. The two-key gate stays.
  - No cheaper model was compared (D18).
- **Spend:** $1.24 (11:08 run) + $1.33 (first run through the new airlock) + $1.37 (run of record) + $1.26 (repeat) + $3.33 (stress, 337 calls) = about $8.53 so far today.
- **Docs:** `README.md`, `docs/HANDOFF.md` and `docs/DEMO.md` rewritten with these numbers. `docs/DATA_RULES.md` rewritten for the eight kinds. Decisions D13 to D22.
  - The submission rules cap the video at two minutes, so `docs/DEMO.md` has a 1:45 video script, a 3-minute live script and a 60-second cut.
  - HANDOFF's NEW tier now says to search Raiser's Edge first and create a donor only if no record exists (D10).
- **Open:**
  - The add-on's `.mcpb` bundle is not built, and the add-on has no recorded run inside the desktop app.
  - Airlock has never run on real MCFB data and does not read check images.
- **Next:** rebuild the demo page from the final files; fill in the team name in the README; record the video (two minutes at most); push; submit by 3:30.

## 2026-12-12 ~13:15: the 39 leaks closed, final check of every number
- **Why:** the red-team run found 39 inputs that still leaked through the rebuilt airlock (entry above). A stated privacy rule with 39 known holes is not one.
- **What changed (D19):** `src/airlock/evidence.py` now withholds capitalised words where a name or an address goes, spelled-out numbers and organization names as phrases; the guard checks amounts, scan references, donor ID shapes and appeal code shapes, and runs the note filter a second time on the text about to be sent. `src/airlock/load.py` replaces a scanner ID that holds the check number or a ZIP with `ROW-n`. `src/airlock/pipeline.py` has one function, `read_on_paper`, shared with the stress script (D22).
- **Result:** 1 of 377 hostile inputs leaks (1 of 488 secrets), 16 are held back for a person. The one is "For An Do"; `tests/test_redteam.py` names it and fails on any other leak. All 120 sample payloads are unchanged, so the run of record replays from the cache answer for answer. On the stress set 4 payloads changed and were sent again; every stress number is the same as before.
- **Commands and results, all run at 13:12 with the final code:**
  ```bash
  uv run pytest                                              # 63 passed
  uv run python scripts/leak_eval.py                         # first airlock 297 of 377, current 1 of 377, 16 held back
  uv run airlock run --offline --out out/two-key             # 120 answers from the cache: AUTO 76, CONFIRM 4, PERSON 33, NEW 7; 0 held back
  uv run airlock eval --out out/two-key                      # AUTO 76 right, 0 wrong; appeal 120 of 120; amount 120 of 120
  uv run python scripts/repeat_eval.py out/two-key out/repeat   # same tier 120, same donor 118, different donors 0
  uv run python scripts/stress_eval.py --claude --offline    # rules 108 right 0 wrong; two keys 102 auto 0 wrong; notes 75 of 84 against 38
  uv run python scripts/build_demo.py                        # demo/index.html, ten steps, every figure read from the files above
  ```
- **Also:**
  - `data/sample-replay/` holds the 120 saved answers of the run of record, so a fresh clone can replay it with no key: `uv run airlock run --offline --cache data/sample-replay --out out/two-key`. `.gitignore` now keeps `out/leak_eval.json` and `out/stress_eval.json` and ignores the rest of `out/`.
  - The demo page: the stale "All the numbers" link and `demo/details.html` are gone; the guard step lists the stricter rules; the harder-mail step says how often a note is marked "read it on paper" (32 of 84, 8 of the 9 Claude got wrong).
  - `docs/DATA_RULES.md` has a "What was tested" section and the full list of what still crosses.
- **Spend:** about $8.60 in API calls today, including 4 calls for the changed stress payloads.
- **Next:** fill in the team name in `README.md`; record the video (two minutes at most, script in `docs/DEMO.md`); commit and push; submit by 3:30. After the event: the open questions for MCFB in `docs/HANDOFF.md`.

## ~13:30: the demo page rebuilt as seven screens a judge can read in seconds
- **Why:** feedback on the ten-step page: too many words for a judge with twenty teams to see; it should be visual, and it should say why this is not a tool fitted to the sample and what it does with real mail.
- **What changed:**
  - `demo/template.html`: seven new screens (Problem, Airlock, Attacked, Harder mail, Why Claude, Monday, Limits) ahead of the old walk, which is now eight "Evidence" screens in the footer. The old "Why" and "Limits" text screens are gone. Autoplay stops after the seven (D23).
  - `scripts/build_demo.py`: `stress_view()` reads `out/stress_eval_rows.csv` into one mark per stress check and two printed examples per kind; the page data also gains `leak_mid` (from the new `data/redteam_history.json`) and the 75-a-day assumption used by the cost line.
  - Fixed on the way: a CSS class named `zero` on the new screens broke the last row of the guard table on the evidence screen; the guard table's columns were being squeezed by the note count. Both checked on SCAN-0002 and SCAN-0026.
  - `.gitignore` keeps `out/stress_eval_rows.csv` (invented data) so the page can be rebuilt with every screen from a clone.
  - `docs/DEMO.md` rewritten to the new order (video about 1:50, three-minute live script, 60-second cut). README's line about the page and D23 added.
  - The example-check buttons are hidden on screens that do not follow one check.
- **Commands:** `uv run python scripts/build_demo.py` (633 KB, exit clean); screenshots of all 15 screens at 1600x900 with `?static`, read one by one; a script stepped through all 15 screens in the normal animated mode (one screen on at each step, 8 of 8 lanes and 20 of 20 rows revealed); `uv run pytest` (63 passed).
- **Not checked by machine:** the fades themselves. The offscreen browser used for screenshots does not run CSS transitions, so the animated mode was checked by its state, not by eye. `?static` is the fallback.
- **Results:** no number changed. The page shows the same run of record: 76 / 4 / 33 / 7, 0 wrong in 76; red-team 297 -> 39 -> 1 of 377; stress 0 wrong in 253; notes 38 against 75 of 84.
- **Next:** team name in `README.md` (two places); record the video from `docs/DEMO.md`; commit, push, submit by 3:30.


## 2026-12-12 ~13:40–14:05: the demo is one page that plays by itself (D24)
- **Why:** the team lead could not follow the seven-screen page with its footer tabs, and asked for one page like a video, short plain words, the architecture, one row going through the code, the redaction, the Pydantic models, confidence, the human step, the evals, and what a one-shot build misses.
- **What changed:**
  - `demo/template.html` rewritten: ten screens that advance on their own (hook, how it works, one row in, notes, Pydantic in/out, two keys and confidence, the spreadsheet, tests, what a one-shot build misses, end card). Space pauses, arrows step, R restarts; `?s=`, `?hold`, `?speed=`, `?static`.
  - The previous template is kept as `demo/template.v2.html`.
  - `scripts/build_demo.py`: `--template`, `schemas()` (field names and types read from `CheckEvidence`, `CandidateEvidence`, `Decision`, `Action`), and `earlier_off_list` from `--earlier out/two-key-v1`.
  - `demo/shots/01.png` to `10.png`: a still of each screen. The README now opens with one sentence, the architecture still, three lines and the demo link. `docs/DEMO.md` has the new screen list, a 1:50 video script, live-demo talking points and a 60-second cut.
- **Commands and results:**
  ```bash
  uv run python scripts/build_demo.py      # 603 KB; cost $1.37 over 120 calls; leak, stress, repeat all read
  uv run pytest                            # 63 passed
  ```
  - All ten screens screenshotted at 1600x900 with `?static` and read one by one. Fixed on the way: two CSS class names that collided (`.code`, `.x`), the keying sheet overlapping its bar, and the last screen running into the footer.
  - Playback simulated in WebKit at 60 frames a second for 120 seconds: each screen revealed all of its parts before moving on (8, 1, 25, 40, 29, 11, 7, 9, 8 and 7 parts), the end card came at 102 seconds and held, and the dot crossed all nine boxes of the architecture and turned blue after the airlock.
  - The offscreen browser holds back frames and timers, so real-time speed was not measured there; a timer fallback now keeps time moving if frames stop.
- **No number changed.** The page reads the same run of record: 76 / 4 / 33 / 7, 0 wrong in 76; stress 0 wrong in 253; red-team 297 → 1 of 377; notes 75 against 38 of 84; repeat 120 of 120; $1.37.
- **Next:** team name in `README.md`; record the video from `docs/DEMO.md`; commit, push, submit by 3:30.


## 2026-12-12 ~14:05–14:40: a guided story page for the video (D25)
- **Why:** the team lead found the self-playing ten-screen page (`demo/index.html`) hard to follow at 14:05: eyes jumping around, vague terms, no business case.
- **What changed:**
  - New `demo/story.html`, hand-written for the video: a guided, linear click-through of 14 screens, one idea each, plain words, no jargon. (1) a check with a note, (2) who does this work today, (3) what notes get lost, (4) why AI has not helped (the names rule), (5) why now (year-end), (6) one large architecture diagram, (7 to 13) the same diagram with one part lit and the rest dimmed: the mail, the matcher, the airlock, the guard, Claude, the two keys, the person with the spreadsheet, (14) results and a close. `?static` turns motion off (used for the screenshot check, since a hidden browser pane does not run animations).
  - Arrow keys, click or space advance; it does not autoplay.
  - Voiceover script in `docs/VOICEOVER.md`. `demo/index.html` is kept for questions.
  - `docs/DEMO.md` now says the video is recorded from `demo/story.html` (D25).
- **Numbers (none changed):** copied by hand from `docs/DEMO.md` (the run of record): 76 of 120 ready to key, 0 wrong; 0 wrong in 253 stress checks; red-team 297 -> 1 of 377; about 1.1 cents a check. Counts from `docs/PLAN.md`: 64 of 120 slips without a donor ID; 14 Backpack, 11 monthly, 15 email-only, 9 new-address notes. Unlike `index.html`, `story.html` is not built by `scripts/build_demo.py`, so a changed number must be edited in the page by hand.
- **Next:** record from `docs/VOICEOVER.md`; commit, push, submit by 3:30.

## 2026-12-12 ~14:20–14:35: story page answers the team lead's eight questions
- **Why:** while learning the project the team lead asked eight questions. If they confused him, they would confuse judges: how matching works today, what the pain is, why searching by name fails, why notes need an LLM, exactly what crosses to Claude, what "both amounts" means, what the up-to-8 candidates are, and who does the hiding.
- **What changed:** `demo/story.html` now has 17 screens. New: how matching works today (56 of 120 with a slip ID, 64 by name); why names are shaky (same name, written differently, moved: examples, not counts); the notes screen adds keyword rules 38 of 84 against Claude 75 of 84 (stress set); the matcher step shows the shortlist as a lineup; the airlock step blurs the faces into clue words; the guard step says plain code does the hiding; a "what crosses the wall" screen built from `CheckEvidence` and `CandidateEvidence`; a "both amounts" screen with numbers against words (5 of 120 disagree). The separate why-now screen is merged into the pain screen. `docs/VOICEOVER.md` was rewritten to match (about 1:55, plus a 60-second cut).
- **Checked:** every changed screen screenshotted at 1600x900 with `?static`. No number changed.
- **Next:** record from `docs/VOICEOVER.md`, commit, submit by 3:30.

## 2026-12-12 ~14:30: story page anchored to the food bank's sample; our own test mail moved to an extra last screen
- **Why:** the team lead found "keyword rules 38 of 84" vague, and it came from notes we wrote, not from the food bank's data. He asked that the story use what the food bank gave us and leave our own tests for the end.
- **What changed:** screen 5 (notes) shows only the sample counts. The Claude step now shows what Claude flagged on the 120 sample checks (`out/two-key/donor_relations_actions.csv`): 32 Backpack fund designations to Accounting, 11 monthly-giving asks and 15 email-only asks to Donor Relations, 9 address changes to the coordinator. The results screen is sample-only: 76 of 120 ready, 0 wrong; 0 names, ZIPs or check numbers in any payload; 44 to a person (4 + 33 + 7); about 1¢ a check. A new optional screen 18 holds the stress set (0 wrong in 253), red-team (1 of 377, from 297) and the 84 invented notes (Claude 75, word search 38), labelled as our own test mail. `docs/VOICEOVER.md` matches.
- **No number changed.**

## 2026-12-12 ~14:35: three "What we built" screens with real code
- **Why:** the team lead worried the story sounded like "we just sent it to an LLM".
- **What changed:** `demo/story.html` gains screens 17 to 19 before the results, each a trimmed or simplified excerpt of the real code next to "just sending it to an AI" against Airlock: (1) `CandidateEvidence` with `extra="forbid"` and only typed fields (`src/airlock/evidence.py`); (2) what the guard checks (the eight kinds, labels off the list, IDs not in the donor file, name words in text, a check number or ZIP in the amount box, unknown fields), with 377 attacks, 1 through, from 297; (3) `messages.parse(output_format=Decision)` and the two-key tiers from `decide.py`, including the thrown-out made-up donor ID. 21 screens in all; `docs/VOICEOVER.md` matches (about 2:15 without the optional last screen; skip 4 or 13 to fit 2:00).
- **No number changed.**

## 2026-12-12 ~14:40: a "Meet the cast" screen, named actors throughout, back under two minutes
- **Why:** the team lead could not tell who "it" was in "it makes a shortlist", and asked that what we built be explained first.
- **What changed:** `demo/story.html` gains screen 6, "Meet the cast": the check, Raiser's Edge, our matcher, the airlock, the guard, Claude, our rules, a person, each with one line and whether it runs on the food bank's computer or across the wall. Headlines now name the actor ("Our matcher finds up to 8 likely donors", "The airlock blurs the faces"). The "why names are hard" and "both amounts" screens are cut to keep the video under two minutes. 20 screens; `docs/VOICEOVER.md` rewritten to match (about 1:55 without the optional last screen).

## 2026-12-12 ~14:45: one running example through every piece of code
- **Why:** the team lead: "if I have to ask questions, judges will", and every piece of code shown should have a visual example.
- **What changed:** `demo/story.html` (21 screens). New screen 11, "Up close: the airlock": the check (Rose Alvarez, 77301, $50) against three shortlisted donors, each turned into clue words from the fixed lists in `evidence.py` (last name exact/close/none, first name exact/initial/conflict, ZIP same/different, amount typical/higher than ever/lower than usual/no history), and the note with the name word removed. The three code screens now sit next to that same example: the JSON sent for #C104775 and a rejected `payer_name` field; five values through the guard (three pass, a name word and a ZIP in the amount box are blocked); Claude's `Decision` JSON, our rules agreeing, and a made-up ID thrown out. All example people and IDs are invented. `docs/VOICEOVER.md` rewritten (about 2:00).
