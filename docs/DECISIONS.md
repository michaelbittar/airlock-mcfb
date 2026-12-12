# Decisions

Numbered and never renumbered. Each entry gives the context, the decision and why, and the consequences. The newest entry is last.

## D1: Problem 4, Track B (mailed checks), 2026-12-12 10:05
- **Context:** there are four problems. The judges score Impact (could MCFB use it next month?), Works (does it run end to end in the demo?), Scale (is there a believable next step?) and Innovation (a new way of looking at the problem). Each is scored 1–5 and all four count equally; a tie goes to Impact.
- **Decision:** Track B. MCFB says it can't use AI to match checks today, because donor names can't go into Claude. Airlock removes that blocker.
- **Why:**
  - It is the only problem with an answer key for every record (120 checks), so "Works" can be proven with a score.
  - The innovation is the architecture.
  - The same airlock pattern would unlock Claude for other donor work (Problem 2).
  - Fewer teams are likely to take it.
  - The scoring for every problem is in `docs/PLAN.md`.
- **Runner-up:** Problem 1 (near-date food). It has the biggest mission number, but many teams will pick it and it has no ground truth.

## D2: Names never reach Claude, enforced by the architecture, 10:05
- **Decision:**
  - Name matching runs locally.
  - Claude receives only a `CheckEvidence` schema that has no name, address, ZIP or check-number fields.
  - Before every call, a leak guard scans the serialized payload for every name token, ZIP and check number from the input files. If it finds one, the call is blocked.
  - Every payload is logged to a privacy receipt.
- **Why:** MCFB's rule is "Donor names, addresses and contact details stay out. Work on donor IDs and giving patterns." A rule that holds only because people follow it is not enough. The airlock has to hold by construction, and it has to be possible to audit it.

## D3: Two-key policy, 10:05
- **Decision:**
  - **Auto:** the local rules and Claude independently pick the same donor.
  - **Confirm:** Claude suggests one of the rules' candidates; a person confirms with one click.
  - **Person:** there's a conflict, no candidate, or Claude asks for review.
  - **New:** both keys say the donor isn't on file.
- **Why:** precision comes before coverage. A wrong match puts a gift on the wrong donor's record, which is worse than spending a minute reviewing it.

## D4: Record the written amount when words and numbers disagree, 10:05 (pending MCFB confirmation, question 4)
- **Decision:** when the words and the numbers on a check disagree, record the written amount and flag the check for review.
- **Why:** the amount in words is the legal amount of a check, and the data README says the answer key records "the written amount".

## D5: Model and API usage, 10:05
- **Decision:**
  - model `claude-opus-5-5`
  - structured outputs (`messages.parse` with a Pydantic `Decision`), with effort set explicitly
  - server-side refusal fallbacks (`fallbacks="default"`)
  - the system prompt cached
  - about 8 requests in parallel
  - every response cached on disk by payload hash, so runs replay offline and the demo never depends on wifi
- **Not chosen:** Message Batches. It runs asynchronously and returns results later, so it is wrong for a live demo.

## D6: Python 3.12 through uv, 10:08
- **Decision:** pin Python 3.12 in `.python-version`, using the copy uv had already installed.
- **Why:** the machine's default Python 3.15 may not yet have wheels for `pydantic-core` and `rapidfuzz`.
- **Dependencies:** `anthropic`, `pydantic`, `rapidfuzz`, `openpyxl`, and `pytest` for development.

## D7: Answer key opened only at the scoring step (M4), 10:05 (UPDATE ~11:20: opened via `airlock eval`; the blind score is recorded in BUILD_LOG)
- **Decision:** the rules are written from the data README and the scan file alone. `data/answer-keys/` is read only by `airlock eval`, once the pipeline runs end to end.
- **Why:** it keeps the reported score honest. This follows the Impact Lab's own instruction: "Build first, then check your work."

## Waiting on MCFB staff (questions from `docs/PLAN.md`)
1. Who keys checks today (the owner), and how long does a 40-check batch take?
2. Is a joint check credited to the household record or to one person?
3. Do memos saying "backpack" or "for the kids" mean the restricted Backpack fund?
4. Is the written amount recorded when it disagrees with the numbers? (D4)
5. What fields does the bank deposit or scanner export actually contain?
6. How are "no more mail" requests and address changes recorded?
7. Is it acceptable for Claude to see donor IDs, amounts, appeal codes and match scores?

## D8: Staff use their Claude subscription through the desktop app; no API keys, 10:35
- **Context:** the team lead pointed out that MCFB staff are not technical and use Claude subscriptions (seats), not API keys or terminals. A command-line tool with an API key would fail the Impact question: "could the food bank put this to use next month?"
- **Decision:** ship Airlock to staff as a **local extension for the Claude desktop app**: an MCP server, `airlock-mcp`.
  - The coordinator asks Claude in plain words.
  - The extension reads the export files on their computer, matches names locally, and passes Claude only the `CheckEvidence` pages.
  - Claude decides on the staff member's normal subscription.
  - The extension applies the same two-key policy and saves the Excel keying sheet to `Documents/Airlock/<date>`.
- **Why:**
  - It meets staff where they already work.
  - The privacy boundary is unchanged: the same schema, leak guard and receipt.
  - It is the native way for Claude to work with local files without seeing them.
- **Kept:** the command-line and API path, for scoring against the answer key and for the technical owner. Both paths share the same decision policy (`POLICY` in `claude_key.py`) and the same two-key logic.
- **New questions for MCFB:**
  - Do staff use the Claude desktop app or only the browser?
  - Does MCFB's plan allow desktop extensions?
  - If staff are browser-only, the next step is a no-install fallback.
- **Implementation:** the official MCP Python SDK, pinned below 2 (`mcp<2`), because v2 renamed FastMCP and is too new to adopt today. The tools are `find_check_files`, `start_deposit`, `get_checks` (pages of 20), `record_decisions`, `finish_deposit`, and the prompt `match_checks`. A MATCH that names a donor outside the check's candidates is rejected.

## D9: Track B stays; the hands-free API run is the main path, and the Enterprise add-on is the fallback, ~11:05
- **Context:**
  - The CEO (not a judge) wants an autonomous list. The organizers' guidance is to build one vertical.
  - MCFB has a Claude Enterprise subscription and a $5,000 API budget. API use needs a cost justification.
- **Decision:**
  - Keep Problem 4 Track B as the one vertical.
  - Main path: the unattended `airlock run` (API) on the day's exports.
  - Measured cost: $1.18 per 120 checks, so about $185 a year even at peak pace all year.
  - The Claude-desktop add-on (`airlock-mcp`, D8) stays, at zero extra cost, for staff who want to run it from Enterprise or to answer review questions in chat.
  - The CEO's daily donor list is the "next step" story, not scope for today.

## D10: NEW is a suggestion to search first, never an instruction to create, ~11:25
- **Context:** in the blind score, 8 of 22 NEW calls were existing donors. Both modes produced the same 8, so the cause is local candidate search, not Claude. A wrong NEW creates a duplicate record, and MCFB already runs a daily duplicate check.
- **Decision:** NEW now reads "Probably a new donor. Search Raiser's Edge by the name and address on the check first; create a record only if nothing fits."
  - This is a general risk policy; individual answer rows were not read.
- **Next step for MCFB:** a broader local candidate search (nicknames, and a ZIP plus first-name search when the surname changed), measured against a fresh key.

## D11: The demo page is generated from the run's own files, ~11:40
- **Context:** A hand-made slide drifts from what the tool actually did, and a judge from MCFB will ask where each number came from. The page also has to show the airlock, not just say it.
- **Decision:**
  - `scripts/build_demo.py` builds `demo/index.html` from the files of a finished run: decisions, score, privacy receipt, batch totals, and token counts from the replay cache. No number on the page is typed by hand, and text that holds only for one run is computed from the data.
  - The paper side of the hero draws the invented payer names from `data/sample/`, to show what stays on the desk.
  - The script refuses any run that isn't on the sample data.
- **Consequences:**
  - Rebuild the page after any new run or eval, and update `docs/DEMO.md` to match.
  - Never build it from real exports, and never commit a page built from them. The guard enforces the first.
  - The page is one static file that opens offline; web fonts fall back to system fonts.

## D12: The demo is one screen that follows one check; sample donor names appear on the "inside" side, ~12:35
- **Context:** the scrolling page (D11) had every number but was hard to follow. Judges get about three minutes.
- **Decision:**
  - `demo/index.html` is a single screen with no scrolling: the food bank on the left, Claude on the right, the airlock wall between them, and one check moving through eight steps.
  - Step 2 shows the invented sample donor names next to the check, on the food-bank side only, so a viewer can see that names are compared locally. The Claude side shows only what is in the saved packet.
  - The Raiser's Edge form in step 7 is a drawing, labelled "illustration". Airlock still never connects to Raiser's Edge.
  - The longer page stays available as `demo/details.html`.
- **Consequences:**
  - D11 still holds: every number comes from the run's files, and the page is built only from sample data.
  - `CheckEvidence` is unchanged. The extra names go only into the demo page's data, never into a payload.

## D13: Every value sent is one of eight kinds; notes cross through a word list, ~12:35
- **Context:** we attacked the first airlock (a block list: replace any word that is a name in the files, then scan the payload for those names) with invented hostile inputs. It failed in three ways:
  - **Notes leaked.** A donor's own surname as a possessive ("Cypressgrove's"), a street address, a tribute name that is in no file, two-letter names, a 7-digit phone number and "acct ending 4417" all reached the payload, and the guard passed them.
  - **Other columns leaked.** The scan ID, the deposit batch label, the check date, the slip's appeal code and the slip's printed ID were passed through as text. Whatever a scanner put there would have been sent.
  - **It broke on ordinary names.** The guard scanned the whole payload, field names included. One donor named Null or True blocked 120 of 120 sample checks; one named Holiday or Gift blocked 113.
- **Decision:** replace the block list with a closed design (`src/airlock/evidence.py`, `src/airlock/wordlist.py`, `docs/DATA_RULES.md`).
  - Every value is one of eight kinds: number, flag, label, id, code, date, ref, text.
  - An ID is sent only if it is in the donor file. An appeal code is sent only if it is in the appeals file. A slip ID that is not on file is replaced by a yes/no.
  - `deposit_batch` is no longer sent. A scanner ID that is not a plain prefix and digits stays local, and the check is called `ROW-n`.
  - A note is sent word by word. Only words on a published list of 793 cross, and only if they are not a name in this run's files.
  - The guard re-checks each value against its kind. It reads values, not field names, so a donor named Null changes nothing.
  - A field without a kind blocks every payload.
- **Why a list of allowed words instead of a list of forbidden ones:** a forbidden list can only hold the names we know. The street, the town and the tribute name are not in any file. An allowed list holds the words we need, and everything else is withheld by default.
- **Consequences:**
  - Notes lose words. "In loving memory of my husband Robert" arrives as "In [WORD] memory of my husband [WORD]". The request survives; the stress set measures how often.
  - When most of a note is withheld, the keying sheet adds "Read the note on the paper slip".
  - The first airlock is kept, frozen, as `src/airlock/evidence_v1.py`. Only `scripts/leak_eval.py` imports it, to show what it let through.
  - The Claude answer cache was rebuilt, because the payload and the instructions changed.

## D14: The name parser reads names the way banks and donor files actually write them, ~12:40
- **Context:** the sample names are plain ASCII, so the first parser was never tested on anything else. `José García` in the donor file was read as first name "JOS", surname "A", and a check printed `JOSE GARCIA` found nobody.
- **Decision:** fold accents; drop both kinds of apostrophe; ignore titles and suffixes (MR, MRS, DR, JR, III); read `SURNAME, FIRST`; treat `A OR B` as a joint check; find `SMITH-JONES` under SMITH and under JONES; accept one wrong, missing, extra or swapped letter in a surname of five letters or more; let MARY fit Mary-Kate.
- **Evidence:** on the stress set (D18), the first parser called 18 existing donors new (12 with accents, 6 with name formats). Now 0. Wrong matches: 0 before and after.
- **Why it matters here:** an existing donor called new becomes a duplicate record. Montgomery County has many donors whose names carry accents.

## D15: Same surname and same ZIP on file means a person looks; it is never called NEW, ~12:45
- **Context:** in the first blind score, 8 of 22 NEW calls were existing donors (D10). After D13 and D14 it was still 8.
- **Decision:** when no record has the first name on the check but a record shares the surname and the ZIP, the rules key says REVIEW and suggests that record, with the question "Same household, or a new donor?". Claude's instructions say the same.
- **Result on the sample:** NEW calls that were existing donors went from 8 to 1. The cost: 9 truly new donors now go to "a person decides" instead of "probably new". Both tiers already required a person to search first.
- **How it was made:** from the aggregate count only. The individual answer rows were not read. Because the rule was written after the first score, the sample's NEW numbers are no longer a blind result; the stress set is the independent check.

## D16: When the reply slip belongs to someone else, suggest the check writer's own record, ~12:45
- **Context:** the stress set has 40 checks where the slip ID points to another donor (a relative's slip, or one misread digit). The rules key sent all 40 to a person, but suggested the slip's record in all 40, even though the payer's own record was on file with the same name and ZIP.
- **Decision:** in that case the suggestion is the record that matches the name and ZIP printed on the check. It stays a REVIEW; a person decides.
- **Why:** the person who signs the check is normally the donor of record. **MCFB should confirm this** (it is related to question 2 in the list above D8).

## D17: A new follow-up, "asked for no mail or less mail", ~12:45
- **Context:** the stress notes include "Please take me off your mailing list". The only mail follow-up was "wants email instead", so a plain opt-out had nowhere to go.
- **Decision:** add `mail_opt_out` for a request to stop or reduce mail that does not offer email. It goes to Donor Relations.

## D18: Three measurements beyond the answer key, kept in the repo, ~12:30–12:50
- **Context:** the sample is tidy. On it, the rules key alone is never wrong (82 of 82), so the answer key cannot show what a second key is for, or where the airlock leaks.
- **Decision:** build and keep three scripts. Their numbers are in `docs/BUILD_LOG.md` and on the demo page.
  - `scripts/leak_eval.py`: invented hostile inputs against the first airlock and the current one. Also a test (`tests/test_redteam.py`), so a leak fails the build.
  - `scripts/stress_eval.py`: 253 harder checks and 84 notes written the way donors write, with truth known from how each was built. It never reads the answer key.
  - `scripts/repeat_eval.py`: the same 120 payloads sent twice, to see whether Claude answers the same way.
- **Not done:** a comparison with a cheaper model. The model stays `claude-opus-5-5`; changing it is the owner's call, and the stress set is the way to test it.

## D19: The word list was not enough. Rules for the places where a name or an address goes, ~13:05
- **Context:** the red-team run (D18) sent 377 hostile inputs through the airlock of D13. 39 leaked. The causes:
  - names and streets made only of listed words ("In memory of Blessing", "1200 Memorial Drive")
  - numbers spelled out ("zip seven seven three eight one")
  - a scanner ID or an amount box that held the check number, a ZIP or a phone number
  - a donor ID or an appeal code in the food bank's own files that was really a name or another number
  - a person named Church: the word was on a "not a name" list meant for organizations
  - an organization donor's name, which was not watched at all
- **Decision:** keep the eight kinds and the word list, and add checks where the list is blind.
  - In a note, a capitalised word is withheld even when it is listed, if it stands after a title, a tribute phrase, "from", an address word, an employer word or a sign-off, or in a run of capitalised words that follows a number or ends in a street word. In a note written all in capitals, every word in those places is withheld.
  - Two or more number words in a row become `[NUMBER]`.
  - An organization donor's name is watched as a phrase. Words such as "church" are dropped only from organization names, never from a person's.
  - The scanner's ID is sent only if it is a short counter that does not hold the check number or ZIP; otherwise the check is called `ROW-n`.
  - An amount equal to the check number or a ZIP, or of $1,000,000 or more, holds the check back for a person. So does a donor ID shaped unlike the rest of the donor file.
  - An appeal code must be on file, be shaped like a code, and hold no name from this run's files.
  - The guard runs the note filter a second time on the text about to be sent; a text that would change is not sent.
- **Result:** 1 of 377 inputs leaks (was 39; the first airlock, 297). 16 are held back for a person. All 120 sample payloads are byte-for-byte what they were, so the run of record stands and replays from the cache. On the 84 stress notes Claude still finds every request on 75; 4 payloads changed.
- **What stays open, on purpose:** "For An Do", a person in no file named with two of the commonest words, with no clue around them. Also a name or street of listed words written in lowercase or outside those places ("we moved to mission tx"). No word-level rule separates these from ordinary sentences without withholding most of every note. `tests/test_redteam.py` names the first case and fails on any other leak. Both are in `docs/DATA_RULES.md` under "What this does not cover".
- **Cost:** these are heuristics with cue lists (`_CUES`, `_STREET`, `_SIGNOFF` in `evidence.py`), which is what D13 set out to avoid. They only ever withhold more, never less, so a wrong cue costs a word and cannot leak one.

## D20: The demo page is rebuilt as a ten-step walk through one check, with every number read from the run's files, ~13:05
- **Context:** the first page looked and read like a generated dashboard, and it stated the privacy claim without showing how it is kept.
- **Decision:** one offline HTML file, plain type on a paper background, no web fonts or network calls. The steps: why this exists; one check as the scanner exports it; the local lookup; what is sent, column by column, next to what stays; the guard and the red-team table; the full request and reply; the two answers and the keying sheet; results on the sample; the harder set; what this does not show.
- **Rule for the page:** no figure is typed into the template. `scripts/build_demo.py` reads `out/two-key`, `out/leak_eval.json`, `out/stress_eval.json` and `out/repeat_eval.json`. The two assumptions (75 checks a day, 50 mail days) are named constants and are listed on the last step.
- **Kept from D11:** it is built from sample-data runs only.
- **Retired:** the older scrolling page (`demo/details.html`). Its template is still in `demo/template.v1.html`.

## D21: The two-key gate stays, although the rules key alone was never wrong, ~13:10
- **Context:** across 373 checks (120 sample, 253 stress) the rules key named a donor 190 times and was right 190 times. Claude caught no rules error, because there was none. Requiring both keys cost 8 checks that the rules had right: 2 on the sample and 6 on the stress set, where Claude would not confirm. 4 more wait for a person because the amounts on the check disagree, which the gate does not change. That leaves 178 ready to key.
- **Decision:** keep the gate.
- **Why:**
  - 0 wrong in 190 on invented data puts the true rate under about 1.6 percent (rule of three), not at zero. Real mail will have cases neither set has.
  - The two keys fail in different ways: the rules on a name format they have not seen (D14 found 18 of those), Claude on a bad reading of the evidence (one made-up ID this morning, rejected by code). A wrong match is a gift on the wrong donor's record and a tax receipt to the wrong person; 8 extra looks in 373 checks is a small price.
  - Claude is needed anyway for the notes, where it is measurably better: every request found on 75 of 84 notes, against 38 for keyword rules. The second signature costs nothing extra once that call is made.
- **What would change this:** a month of real checks where the two keys never disagree on a rules match. Then the gate can go and the rules key can release matches alone. `out/*/decisions.json` records both answers for every check, so MCFB can count this.

## D22: "Read the note on the paper slip" is marked more often, ~12:55
- **Context:** on the stress notes Claude missed 9 of 84, each time because a word it needed was withheld (an abbreviation, a house number, Spanish). The first version of this mark fired only when most of a note was withheld, and caught 4 of the 9.
- **Decision:** mark a note when any word was withheld and no request was found in what was left, or when most of it was withheld.
- **Result:** the mark is on 8 of the 9, and on 32 of the 84 notes in all (24 of them notes Claude had read correctly). On the 120 sample checks it is on none, because no sample note loses a word.
- **Cost:** on mail like the stress set, about one note in three gets a second look by a person. That is the price of the word list; the alternative is a missed address change.

## D23: The page leads with seven one-picture screens; the walk through one check becomes the evidence behind them, ~13:30
- **Context:** The ten-step page (D20) was correct and too long to read. Judges see about twenty teams, a few seconds a screen. It also did not say plainly why this is more than a tool fitted to the 120 sample rows, or what it does with mail the sample does not contain.
- **Decision:** Seven screens come first, each one picture and one sentence: Problem (the check with the name, ZIP and check number boxed), Airlock (eight lanes: what stays, what crosses), Attacked (three grids of 377 squares: 297, 39, 1), Harder mail (one square per stress check in 12 kinds of trouble, with the wrong-donor count), Why Claude (38 against 75 of 84 notes, and the honest count on matching), Monday (the sheet as one bar and one row of each kind), Limits (what runs, what is invented, the known holes, the next steps). The eight detail screens stay behind an "Evidence" group in the footer. Autoplay covers the seven and stops.
- **Consequences:**
  - The rule from D20 holds: no figure is typed into the template. `scripts/build_demo.py` now also reads `out/stress_eval_rows.csv` (one mark per stress check, kept in git because it is invented data) and `data/redteam_history.json`.
  - `data/redteam_history.json` holds the one figure no script can reproduce: the second build's 39 of 377, recorded at 12:51 before the context rules of D19 went in. The file says so.
  - If the stress rows or the red-team file are missing, the page drops those screens instead of showing empty ones.
  - `docs/DEMO.md` follows the new order. The sample's answer key is still read only through `uv run airlock eval`; the "harder mail" screen says that, because it is the difference between this and a tool fitted to the key.


## D24: One page that plays like a video replaces the seven screens and the footer tabs, ~14:00
- **Context:** the team lead found the seven-screen page (D23) hard to follow: fifteen footer tabs, example-check buttons, and too many words for someone glancing. They asked for one page that plays like a video, no tabs, short plain sentences, and for it to show: the high-level architecture, one row of the export going through the code, how the code redacts, the Pydantic models sent and returned, Claude's confidence, the human step, the evals, and what a one-shot build would miss.
- **Decision:** ten screens that advance on their own (about 1:42 to the end card, which holds): hook, architecture, one row in, notes, Pydantic in and out, two keys with confidence, the spreadsheet, tests, what a one-shot build misses, end card. No navigation on screen; a thin progress bar, a small map of the pipeline on the step screens, and keys for the presenter (space, arrows, R).
- **Consequences:**
  - The rule from D20 holds: no figure is typed into the template. `scripts/build_demo.py` now also reads the Pydantic models themselves (`schemas()`), so the page shows the real field names and types, and counts Claude answers that named a donor it was never given in an earlier run kept on disk (`out/two-key-v1`: SCAN-0027).
  - The "one-shot build" screen compares against our own first versions (the first airlock, `src/airlock/evidence_v1.py`, and the 10:15 name parser in `scripts/stress_eval.py`), which are measured. Rows with no first-version number show the current result only.
  - Confidence is shown by outcome (AUTO 73 high and 3 medium; PERSON 25 low and 8 medium). The two-key policy in `decide.py` does not use it, and the screen says so: agreement decides.
  - The sample grid colors PERSON checks as "a person" without marking which carry the right suggestion, because that would need the answer rows.
  - The old walk is kept as `demo/template.v2.html` and still builds with `--template`. `demo/shots/` holds a still of each screen for the README and slides.


## D25: A hand-written story page for the video, ~14:05
- **Context:** the team lead found the self-playing page (D24) hard to follow: eyes jumping around, vague terms, and no business case (who does this work, why now).
- **Decision:** record the video from `demo/story.html`, a hand-written, guided, linear page of 17 screens with one idea each and plain words, advanced by arrow keys, click or space (no autoplay). The architecture is one large diagram, then lit one part at a time. `demo/index.html` stays for live questions. The voiceover is in `docs/VOICEOVER.md`.
- **Consequences:**
  - The D20 rule (no figure typed into a template) does not hold for this page: its numbers are copied by hand from `docs/DEMO.md` and `docs/PLAN.md`, and `scripts/build_demo.py` does not build it.
  - If a number in `docs/DEMO.md` changes, `demo/story.html` and `docs/VOICEOVER.md` must be edited by hand to match.
  - Two demo pages to keep true: `story.html` for the video, `index.html` for Q&A.
