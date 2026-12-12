# Demo

Every number here comes from a script in this repo: the run of record (`out/two-key`, Dec 12, 12:50, 120 live calls to `claude-opus-5-5`), the stress set, the repeat run and the red-team. Say no number the page does not show. After a new run, rebuild the page and fix this file.

The submission rules ask for a video of about 90 seconds and no more than two minutes. Finalists get three minutes live and two for questions. So there are three scripts below: the video, the live demo, and a 60-second cut. The times assume about 150 words a minute.

## The page
- **The video is recorded from `demo/story.html`** (hand-written, 17 screens, D25). Open it in a browser, full screen, and click or press the right arrow to advance (it does not autoplay). The script is in `docs/VOICEOVER.md`. Its numbers are copied by hand from this file, so edit it if they change. `demo/index.html` (below) stays for the live Q&A.
- Build: `uv run python scripts/build_demo.py`, then open `demo/index.html` in a browser, full screen. It reads `out/two-key`, `out/leak_eval.json`, `out/stress_eval.json`, `out/stress_eval_rows.csv`, `out/repeat_eval.json`, `out/two-key-v1` (if present) and the sample files. It refuses any run that is not on `data/sample/`.
- It plays by itself: ten screens, about 1:42 to the end card, then it holds. No tabs, no buttons. A thin bar at the bottom shows where you are.
- Keys: space pauses and resumes (so does a click), arrows step, R restarts.
- Address options: `?s=5` starts on screen 5, `?hold` starts paused, `?speed=1.3` plays 30% slower (`0.8` faster), `?static` turns motion off and shows each screen complete.
- Stills of all ten screens are in `demo/shots/` (taken with `?static`). Put `demo/shots/02.png`, the architecture, on any slide that needs one picture.
- The older step-by-step walk through one check (fifteen screens, with the field-by-field manifest and the guard table) still builds for questions: `uv run python scripts/build_demo.py --template demo/template.v2.html --html demo/walkthrough.html`.

| # | Screen | What it shows | Seconds |
|---|---|---|---|
| 1 | Hook | A sample check; the name, ZIP and check number black out. 75 a day, 64 of 120 with no donor ID, the rule. | 8 |
| 2 | How it works | The architecture: exports, match, airlock, guard on the food bank's side; Claude on the other; two keys, spreadsheet, a person, Raiser's Edge. A dot carries one check around it. | 12 |
| 3 | One row in | SCAN-0002's columns, left to right: what stays, what is compared, what Claude gets. 15 columns in, 50 typed values out. | 12 |
| 4 | Notes | Two notes from the stress set, word by word as Claude saw them, and what Claude and keyword rules found. | 10 |
| 5 | Pydantic in, Pydantic out | `CheckEvidence` with each value's kind, the `messages.parse` call, and `Decision` with SCAN-0002's answer. | 12 |
| 6 | Two keys | Rules + Claude = ready to key; the four outcomes with counts; Claude's confidence by outcome. | 11 |
| 7 | A person | The keying sheet, one row of each kind, and the 76 / 4 / 33 / 7 bar. | 10 |
| 8 | Tests | Sample 0 wrong, stress 0 wrong in 253, attacks 297 → 1 of 377, notes 75 vs 38, repeat 120 of 120. | 12 |
| 9 | What a one-shot build misses | Eight cases, each with a before → now or a count. | 15 |
| 10 | End card | Airlock, one line, four numbers, the limits. | holds |

## Before you record
1. `uv run pytest`, then `uv run python scripts/leak_eval.py`, then `uv run python scripts/build_demo.py`.
2. Open `demo/index.html`, go full screen, move the mouse off the page, press R. Start recording. It ends on the end card at about 1:42; stop when you finish talking.
3. Check the numbers on screen against the script: 76 / 4 / 33 / 7; 0 wrong in 76; 0 wrong in 253; 297 → 1 of 377; 75 vs 38 of 84; 120 of 120; 1.1¢.
4. If you talk slower than the page, add `?speed=1.2`, or press space to hold a screen.

## The video (about 1:50)
Read at an easy pace; each line fits its screen.

| Time | Screen | Say |
|---|---|---|
| 0:00 | 1 Hook | "This is Airlock, for the Montgomery County Food Bank. Claude matches mailed checks to donors, and it never sees a donor's name." |
| 0:08 | 2 How it works | "Everything with a name stays on the food bank's computer: the matching, the airlock and a guard. Claude gets typed evidence and sends back a decision. A person keys every gift." |
| 0:20 | 3 One row in | "Here is one row of the scanner's export. The name and ZIP are compared on the food bank's computer, then dropped. The check number stays. Claude gets 'surname: exact', 'ZIP: match', and IDs from the donor file." |
| 0:32 | 4 Notes | "Notes cross one word at a time, through a list of 793 everyday words. The address is gone, and Claude still finds the address change. Keyword rules found nothing." |
| 0:42 | 5 Pydantic | "Pydantic in, Pydantic out. The input has no field that could hold a name. Claude has to answer in a fixed shape: match, review or new, with a confidence and a reason." |
| 0:54 | 6 Two keys | "Two keys have to agree. The local rules pick a donor, Claude picks one. Same donor: ready to key. Anything else goes to a person." |
| 1:05 | 7 A person | "Monday morning, the coordinator opens one spreadsheet. 76 of 120 checks are ready to key. Every other row says what to check. Nothing is written into Raiser's Edge." |
| 1:15 | 8 Tests | "We tested it on mail built to break it. 0 wrong on the sample. 0 wrong on 253 harder checks we wrote. We attacked the privacy rule 377 ways: 1 got through. Our first version let 297 through." |
| 1:27 | 9 One-shot | "A one-shot build passes the sample and misses these: a name hidden in a note, a donor named Null, accents, a donor ID Claude made up, numbers that disagree with words, duplicate donors. Each one is measured." |
| 1:42 | 10 End card | "Airlock. Names stay at the food bank, Claude matches the checks, and a person approves every gift." |

## The live demo (3 minutes)
Same page. Press space to hold a screen while you add one of these, then space again.
- Screen 3: "64 of the 120 sample checks have no donor ID on the slip. The printed name is the only way to the record, and the name is exactly what the rule keeps out of AI."
- Screen 5: "There is no `payer_name` field to leak into. `extra='forbid'` rejects any field we did not declare, and a separate guard re-checks every value against its kind before anything is sent."
- Screen 6: "Confidence is shown to the reviewer; it does not decide. The rules were never wrong on our data, and we kept Claude as a second signature because the two fail in different ways. Claude's measured gain is the notes: 75 of 84 against 38."
- Screen 8: "The answer key is read by one scoring command and nothing else. The 253 harder checks get their right answers from how each was built, so they are a test we could not have fitted to."
- Screen 9: "The first four rows are failures of our own first version. Both first versions are kept in the repo, and `scripts/leak_eval.py` and `scripts/stress_eval.py` re-run the before numbers."

## The 60-second cut
Step with the right arrow: screens 1, 2, 6, 8, 10.

"Airlock, for the Montgomery County Food Bank. Claude matches mailed checks to donors, and never sees a name.

Names stay on the food bank's computer. Claude gets typed evidence and answers in a fixed shape.

Two keys have to agree, the local rules and Claude. Anything else goes to a person.

We tested it on mail built to break it: 0 wrong in 253 harder checks, and 1 of 377 attacks got through, down from 297.

On Monday the coordinator opens one sheet: 76 of 120 ready to key, none wrong, and a person still keys every gift."

## Likely questions

**Why not rules only?**
On our data you could. The rules matched 190 checks and none was wrong. Claude was unsure on 8 of them and caught no rules error. Rules-only mode exists (`--rules-only`) and costs nothing. Two things are lost with it. Notes are read by keywords, which got 38 of 84 right where Claude got 75. And with one key every match is a suggestion a person confirms, where two keys that agree let 76 of 120 through with no second look. We kept both keys because our data is tidy and invented, and the rules and Claude fail in different ways (D21).

**What if Claude is wrong?**
Claude cannot put a gift on a record by itself. A match counts only if the local rules name the same donor, and a donor ID that was not on the candidate list is thrown out by code. That happened once this morning: Claude returned an ID it was never given, the code rejected it, and the check went to a person. It did not happen again in about 700 later answers. Sent twice, the same 120 payloads landed in the same group 120 of 120 times and never auto-matched to a different donor. A person keys every gift.

**What leaks?**
Donor IDs and giving patterns are sent on purpose; MCFB's rule allows them. Beyond that, of 377 hostile inputs, 1 still gets something through (1 of 488 planted secrets), and 16 are held back for a person. The one is the memo "For An Do": a person in no file, named with two everyday words, with nothing around them that marks a name (D19). A name or street made only of everyday words and written in lowercase can cross the same way. `docs/DATA_RULES.md` lists the cases. On the 120 sample checks no name word, ZIP or check number is in any payload, and a test fails if one ever is.

**What does it cost?**
$1.37 for 120 checks on Opus 5.5, which is 1.1 cents a check. 75 a day is about 86 cents. A 50-day season is about $43. All of today's building and testing came to about $8.50 in API calls by early afternoon.

**What happens on real data?**
We do not know. It has never run on real MCFB data. Expect more checks held back and more "read the note on paper" flags than on the sample. Both of those send the check to a person. `docs/HANDOFF.md` has a first-week plan: a rules-only run first, then read the receipt, then 20 checks keyed by hand next to the sheet.

**Why Opus?**
Every number here is from `claude-opus-5-5`. We did not test a cheaper model. At 1.1 cents a check the cost is small next to a gift keyed to the wrong donor. The stress set is the way to test a cheaper model, and that is MCFB's call (D18).

**Does it read the check image?**
No. It starts from the text fields in the scanner's export. The brief says the scanning tools tried so far could not pull those fields out reliably. That problem is still open.

**How does a gift get into Raiser's Edge?**
A person keys it from the sheet. Airlock writes files and nothing else.

## What's real, replayed and invented
- Real: the code; the live calls to `claude-opus-5-5`; the score through `uv run airlock eval`; the stress, repeat and red-team results; the cost from recorded token counts.
- Replayed: `uv run airlock run --offline --cache data/sample-replay --out out/two-key` replays the 120 saved answers of the run of record with no network and no key. It works from a fresh clone.
- Invented: every check, donor, gift and note on screen. The check on the page is drawn from the export's text fields.
- Not built: reading check images; anything that writes into Raiser's Edge; a schedule for the morning run; the add-on's installer.
