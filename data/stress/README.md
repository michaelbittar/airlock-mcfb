# data/stress: the stress set (all invented)

Built by `uv run python scripts/stress_eval.py` (seed 0, deterministic). Nothing here is real MCFB data, and none of it
comes from `data/answer-keys/`.

## Why it exists
On the 120 sample checks the local rules key made 82 matches and all 82 were right, and the sample's slip notes are
four fixed sentences. That says little about messier mail. These files ask two questions the sample can't:
1. Where does the rules key stop being enough, and does a second key (Claude) help or hurt there?
2. Can Claude still read a handwritten note after the airlock has removed everything that isn't on the public word list?

## How the truth was built
Every check starts from a known record, so the right answer is known before any code runs.

**Part A, matching** (`stress_checks.csv`, truth in `stress_truth.csv`, 253 checks, 12 classes).
A donor is picked from the invented sample donor file (`data/sample/p2_constituents.csv`), and a check is printed for
them with one controlled change: an initial instead of a first name, one wrong letter in the surname, a new ZIP,
somebody else's reply slip, a slip ID misread by one digit, a different name format, and so on. The truth is that
donor's ID. For the two "not on file" classes the name is built so that no record can be the donor, and the truth is `NEW`.
- A donor is used only when the truth cannot be argued with: the person appears on exactly one record (people who have
  both an individual and a household record are left out), and no namesake has a similar first name.
- No donor is used twice.
- `how_built` in the truth file says, per check, what was done.

**Added donors** (`stress_donors.csv` = the sample donor file + 30 invented records; `stress_gifts.csv` = the sample
gifts + two gifts for each added record).
- `C108101`–`C108120`: names with accents, apostrophes, hyphens and multi-word surnames (José García, Seán O'Brien,
  Ana Smith-Jones, Maria De La Cruz, ...). The check prints them the way a bank does (`JOSE GARCIA`, `SEAN OBRIEN`).
- `C108001`–`C108010`: a second donor with the same full name as an existing one, in a different ZIP.
`data/sample/` is never modified.

**Part B, notes** (`notes_checks.csv`, truth in `notes_truth.csv`, 84 notes).
Notes written the way donors write on reply slips and memo lines: abbreviations, misspellings, indirect wording, more
than one request, greetings with no request, a few in Spanish, and some that include a name or an address. Each sits
on a check whose match is trivial (right slip ID, barcode and name), so only the note is being tested.
- `true_actions` are the follow-ups a coordinator would take, following the policy text in `src/airlock/claude_key.py`.
- `optional_actions` marks the few places that policy does not settle (a vague purpose such as "for hungry children";
  "take me off your list" with no mention of email). Predicting an optional action or not is scored as neither right nor wrong.
- The notes were written without looking at the airlock's word list, so they test it independently. Do not edit a note
  to make it pass; add new ones instead.

## Files
| File | What |
|---|---|
| `stress_checks.csv` / `stress_truth.csv` | Part A checks and their true donor ID (or `NEW`), class, variant, how built |
| `notes_checks.csv` / `notes_truth.csv` | Part B checks and each note's true follow-ups and fund |
| `stress_donors.csv` / `stress_gifts.csv` | the sample donor and gift files plus the 30 invented records |

Results go to `out/stress_eval.json` and, per check, `out/stress_eval_rows.csv`.
