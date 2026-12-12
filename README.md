# Airlock

**Team:** TBD
**Problem:** Sensitive records, Track B (mailed checks)
**Built at:** Houston Claude Code Impact Lab, December 12, 2026

**Claude matches mailed checks to donors. It never sees a donor's name.**

![How Airlock works: names stay on the food bank's computer, Claude gets typed evidence, a person approves](demo/shots/02.png)

- **Problem:** the food bank matches every mailed check to a donor by hand. Its rule keeps donor names out of AI, and every check has a name on it.
- **Fix:** the food bank's computer compares the name with the donor file. Claude gets typed evidence (a Pydantic model with no field that can hold a name) and answers in a fixed shape (structured outputs). The local rules and Claude must name the same donor. A person keys every gift.
- **Measured:** 76 of 120 sample checks ready to key, 0 wrong. 0 wrong in 253 harder checks we wrote. 1 of 377 attacks got a name or number through; our first version let 297 through. 1.1 cents a check.

**Demo video:** (link in the submission form)

**Demo page (live):** https://michaelbittar.github.io/airlock-mcfb/demo/story.html (or open `demo/story.html` from the repo in a browser, full screen). Click or press → to step through 21 screens: the problem, the cast, the architecture one part at a time, the code with a worked example, and the results. The voiceover is in `docs/VOICEOVER.md`. The older self-playing page with more detail is `demo/index.html`.

## In one line
Airlock matches each mailed check to a Raiser's Edge donor ID for the Development Coordinator at the Montgomery County Food Bank (MCFB), and gets Claude's second opinion without sending Claude a name, address, ZIP or check number.

## Who it's for
MCFB's Development Coordinator, who matches every mailed check to a donor record and keys it into Raiser's Edge by hand. In December that is the CEO's "like 75 donors a day". Accounting gets the deposit totals. The part-time Donor Relations Coordinator gets the requests donors write on reply slips.

## Why it exists
The brief says: "The catch: under today's data rules, real donor names can't go into Claude, so the food bank can't use AI on this step yet." A mailed check has the donor's name printed on it, so nobody at the food bank can paste one into Claude and ask whose it is.

Airlock compares the name on the check with the donor file on the food bank's own computer. Claude receives the result of that comparison ("surname: exact, first name: initial only, same ZIP: yes") and the donor IDs it refers to.

We measured what Claude adds, on invented data. The tables are under Results.
- Matching: almost nothing. Across 373 checks the local rules were never wrong. On the sample they matched all 80 checks Claude matched. On the stress set they matched 102 of Claude's 104; the other 2 were printed with a first initial only, and Claude matched them correctly. Claude caught no rules error.
- Reading notes: the measured gain. On 84 slip notes written the way donors write, keyword rules got every follow-up right on 38 and raised 7 false alarms. Claude, reading only the words the filter lets through, got 75 and raised none.
- A second signature. A check is "ready to key" only when the rules and Claude separately name the same donor. Claude was unsure on 8 checks the rules had matched correctly, so the gate cost 8 hands-free checks and bought no measured accuracy. We kept it (D21) because the rules and Claude fail in different ways, and real mail will be messier than ours.

## What it does
It reads the scanner's check export and the Raiser's Edge donor, gift and appeal exports, and sorts every check into one of four groups.

| Group | Meaning | What the coordinator does |
|---|---|---|
| AUTO | the rules and Claude separately named the same donor | keys the gift |
| CONFIRM | one suggested donor and one thing to look at | glances at the paper check, then keys it |
| PERSON | the evidence is thin or it conflicts | reads the question in the row and decides |
| NEW | no record fits | searches Raiser's Edge by name first, and creates a donor only if no record exists |

It also writes the amount to record, the appeal and fund, the follow-ups found in slip notes, and deposit totals for Accounting. Nothing is written into Raiser's Edge. A person keys every gift.

## How it works
1. Local rules, no AI. Code on the staff machine reads the payer line (joint names, initials, trusts, accents, "SURNAME, FIRST"), finds candidate donor records, and scores each on surname, first name, ZIP and giving history.
2. The airlock. Each check becomes one payload, and every value in it is one of eight kinds: a number, a yes/no flag, a label from a fixed set written in the code, a donor ID that is in the donor file, an appeal code that is in the appeals file, a date, the run's own reference for the check, or note text. A name, a street, a ZIP or a check number is none of these, so it has no field to travel in. A field with no declared kind blocks every payload.
3. Notes. The memo and the slip note are the one place a donor writes freely. They cross word by word. A word is kept only if it is on a published list of about 800 ordinary words (`src/airlock/wordlist.py`) and is not a name in this run's files. Anything else becomes `[WORD]`, `[NAME]` or `[NUMBER]`. "In memory of Jesse Cypressgrove's mother" is sent as "In memory of [NAME] [NAME] mother".
4. The guard. Separate code reads the finished payload back, value by value, against the eight kinds. One failure and nothing is sent for that check; a person handles it. Every payload that was sent is saved in full in `privacy_receipt.json`.
5. Claude (`claude-opus-5-5`) answers MATCH, REVIEW or NEW from the payload alone and turns the note into follow-ups.
6. Two keys. When the rules and Claude name the same donor the check is ready to key. Everything else goes to a person with a specific question.

We attacked the airlock with 377 hostile inputs carrying 488 planted secrets (`scripts/leak_eval.py`). The first version, from this morning, let 297 of the 377 leak. The current one lets 1 of 377 leak (the memo "For An Do", a person in no file named with two everyday words) and holds 16 back for a person. `docs/DATA_RULES.md` has the field-by-field list and what still gets through.

## Results
All on invented data. Each number is written by a script in this repo.

Sample set, 120 checks, scored through `uv run airlock eval`:

| Group | Checks | Against the answer key |
|---|---|---|
| AUTO | 76 | 76 right, 0 wrong |
| CONFIRM | 4 | 4 right (all four are checks whose words and numbers disagree) |
| PERSON | 33 | 13 carry the right suggestion |
| NEW | 7 | 6 right, 1 is an existing donor |

Appeal code right on 120 of 120. Amount to record right on 120 of 120. Rules alone: 82 matches, 0 wrong. Claude alone: 80 matches, 0 wrong. 0 payloads held back. About a minute and $1.37 for the run, which is 1.1 cents a check. The key has 15 new donors; 9 of them go to a person instead of NEW (D15).

Stress set, 253 harder checks whose right answer is known from how each was built (`scripts/stress_eval.py`):

| | Matched right | Matched wrong | To a person (right suggestion) | Called new, right |
|---|---|---|---|---|
| Rules alone | 108 | 0 | 125 (105) | 20 |
| Claude alone | 104 | 0 | 129 (109) | 20 |
| Two keys | 102 auto, 2 confirm | 0 | 129 (109) | 20 |

Another 20 stress checks are new donors who share a surname and ZIP with a record on file. All 20 go to a person, by design (D15). The first name parser called 18 existing donors new (12 with accents, 3 "SURNAME, FIRST", 3 "JR"). Now 0.

Stress notes, 84 notes:

| | Every follow-up right | Fund right | False alarms |
|---|---|---|---|
| Keyword rules on the raw note | 38 of 84 | 72 of 84 | 7 |
| Claude through the word list | 75 of 84 | 81 of 84 | 0 |

The 9 misses are words the list withheld: relocated, ADDR, house, IMO, IHO and three notes in Spanish. The sheet marks 8 of those 9 "read the note on paper" (D22). It marks 32 of the 84 notes in all, and Claude had read 24 of those correctly. The list kept 604 of 798 note words. On the 120 sample checks all 409 note words cross.

Repeat run, the same 120 payloads sent twice: same group 120 of 120, same donor ID 118 of 120, 76 auto-matched in both runs and none to a different donor, same follow-ups and fund 114 of 120.

Red-team, 377 hostile inputs, 488 planted secrets, 30 kinds:

| | Inputs that leaked | Secrets that leaked | Inputs held back |
|---|---|---|---|
| First airlock (this morning) | 297 of 377 | 378 of 488 | 21 |
| Current airlock | 1 of 377 | 1 of 488 | 16 |

With the first airlock, one donor named Null, True or False in the donor file held back 120 of 120 sample checks. Now 0 of 120, for all 18 such names.

## How to try it
```bash
uv sync                                                # Python 3.12
uv run airlock run --rules-only --out out/rules-only   # local rules only: no key, no network
uv run airlock run --offline --cache data/sample-replay --out out/two-key   # the run of record, replayed from saved answers: no key, no network
uv run airlock run --out out/two-key                   # both keys, live; needs ANTHROPIC_API_KEY in the shell, or `ant auth login`
uv run airlock eval --out out/two-key                  # score against the sample answer key
uv run airlock show SCAN-0002                          # one check: what Claude gets, next to what stays behind
uv run pytest                                          # leak tests, red-team corpus, parsers, add-on
uv run python scripts/leak_eval.py                     # the 377 hostile inputs, first airlock against this one
uv run python scripts/stress_eval.py                   # the stress set, rules only; --claude calls the API
```
To see the run of record without running anything, open `demo/index.html`. It plays ten screens on its own: the problem, the architecture, one row of the scanner's export going through the airlock, how notes are filtered, the Pydantic models sent to and returned by Claude, the two keys and Claude's confidence, the spreadsheet a person works from, the tests, and the cases a one-shot build misses. The older step-by-step walk through one check builds with `uv run python scripts/build_demo.py --template demo/template.v2.html --html demo/walkthrough.html`. A fresh two-key run costs about $1.40. `data/sample-replay/` holds Claude's 120 saved answers from the run of record. An answer is replayed only when the payload, the instructions and the model are exactly the same, so the replay also shows that the payloads have not changed. `out/leak_eval.json` and `out/stress_eval.json` are in the repo; the rest of `out/` is not.

## What's real and what's faked
**Works today:**
- The whole run on the sample files: rules, airlock, guard, live calls to `claude-opus-5-5`, the two-key decision and the output files.
- The scores above. The answer key is read only by `uv run airlock eval`.
- The red-team, stress and repeat scripts, and the tests.

**Faked or stubbed for the demo:**
- Every check, donor and gift is invented. Airlock has never run on real MCFB data.
- No check image is read. Airlock starts from the text fields in the scanner's export. The brief says the scanning tools tried so far could not pull those fields out reliably, and Airlock does not fix that.
- The check drawn on the demo page is drawn from those text fields. The page builds only from a sample-data run.
- The sample's NEW numbers are not a blind result. The rule that sends "same surname and ZIP" to a person (D15) was written after we saw how many NEW calls the first score counted wrong. No answer rows were read. The stress set is the independent check.
- We wrote the stress set and the hostile inputs ourselves, so they test what we thought of.
- The Claude desktop add-on is written and passes its tests. Its installer bundle is not built, and we have no recorded run of it inside the desktop app on a staff machine.
- The morning run is one command. No schedule was set up.

**Data:** `data/sample/` holds the Impact Lab's invented exports. `data/stress/` holds our harder checks and notes, built from the invented donor file. `data/answer-keys/` is for scoring only.

## What the food bank would need to use this
- A named owner, and MCFB's approval of `docs/DATA_RULES.md` as the list of what Claude may receive. The brief asks for both.
- The scanner's export as a CSV with the payer line, ZIP, amounts, memo and reply-slip fields, plus the Raiser's Edge donor, gift and appeal exports. The real column names may differ from the sample's.
- An API key on the machine that runs it. MCFB has Claude Enterprise seats and told us it has an API budget, but staff have no key today. Without one, `--rules-only` still writes the sheet, with every match as a one-click confirm.
- One week of running it next to the hand process before trusting AUTO. `docs/HANDOFF.md` has the steps.

## Limits
- A name or a street made only of everyday words can cross when it sits outside the places the filter expects one (D19). The red-team row above is the measure.
- Donor IDs and giving patterns are sent. MCFB's rule allows that.
- 0 wrong in 178 auto-matches puts the true error rate under about 1.7% (rule of three, 95% confidence) on invented data. It says little about real mail.
- The word list is English. A Spanish note is mostly withheld and goes to a person.
- The desktop add-on cannot stop someone typing a name into the chat.

## What we'd build next
- The CEO's daily list ("did they donate before, are they a big donor, are there others I need to contact again"), built on the staff machine from the same run and scheduled for the morning.
- The add-on bundle, tested in the desktop app with MCFB's IT.
- A gift-batch import file, if MCFB's Raiser's Edge accepts one.

More: `docs/PLAN.md`, `docs/DATA_RULES.md`, `docs/DECISIONS.md` (D1 to D23), `docs/BUILD_LOG.md`, `docs/HANDOFF.md`, `docs/DEMO.md`.

## Team
- TBD
