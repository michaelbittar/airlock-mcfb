# Data rules: what Claude receives, and how that is enforced

**Status:** draft for MCFB to approve. MCFB's brief says: "Any real version needs a named food bank owner and an agreed list of what data it may see." This file is that list.

## MCFB's line (quoted from the Impact Lab brief)
Can go in:
- Public information and the food bank's published reports
- Operations data with no personal details: inventory, pounds, order totals, schedules
- Partner agency business records, by partner ID
- Totals and de-identified records, where a random code stands in for each person

Stays out:
- Anything that identifies a neighbor or a household: intake records, route lists, rosters
- Anything from benefits applications, and any health information
- Check images, bank and card numbers, Social Security and ID numbers
- Donor names, addresses and contact details. Work on donor IDs and giving patterns

## How Airlock applies it
A mailed check is a name, an address and a check number. To match it to a donor, something has to compare that name with the names in the donor file. In Airlock that comparison runs on the food bank's computer. Claude receives the result of the comparison ("surname: exact, first name: initial only, ZIP: yes") and the donor ID it refers to. It does not receive the things that were compared.

Every value in a message to Claude is one of eight kinds. The code has no ninth kind, so a name, a street, a ZIP or a check number has no field to travel in.

| Kind | What it is | What the guard requires |
|---|---|---|
| number | an amount or a count, computed on this computer | it is a number. A check amount must be under $1,000,000 and must not be the same digits as this check's number or a ZIP in the files |
| flag | yes or no | it is true or false |
| label | one of a fixed set of words written in the code, such as `exact`, `joint`, `Household` | it is in that set |
| id | a donor ID | it is in the donor file loaded for this run, and it is shaped like the other IDs in that file (in the sample: one letter, six digits) |
| code | an appeal code | it is in the appeals file loaded for this run, it has the shape of a code (capitals and digits, at most one dash, no spaces), and no part of it is a name in this run's files |
| date | a calendar date | it reads as a date |
| ref | the check's reference for this run, such as `SCAN-0007` | a plain prefix and at most six digits that do not contain this check's number or ZIP. Any other scanner ID stays here and the check is called by its row, `ROW-0007` |
| text | a memo line or a slip note | every word is on the published word list, is not a name in this run's files, and does not stand where a name or an address goes; no digits |

The kinds are declared in `FIELD_KINDS` in `src/airlock/evidence.py`. A field that has no kind blocks every payload, and a test fails. That is how "do not add a name field" is enforced, not just asked.

## Field by field
- **Stays:** used only on this computer; never sent.
- **Derived:** only a computed result is sent.
- **Sent:** the value itself is sent, after the check in the last column.

### Check scan export (`p4b_check_scans.csv`)
| Column | Treatment | What Claude gets | Check before sending |
|---|---|---|---|
| scan_id | Sent | the reference, such as `SCAN-0007` | a short counter that does not hold the check number or the ZIP, else replaced by `ROW-n` |
| deposit_batch | **Stays** | nothing | |
| deposit_date, check_date | Sent | the dates | must read as a date, else left out |
| check_number | **Stays** | nothing | |
| amount_numeric | Sent | the amount | a number under $1,000,000 that is not the check number or a ZIP. If it is, the check is held back for a person |
| amount_written | Derived | the written amount as a number, and yes/no for "disagrees with the numbers" | |
| payer_name_printed | **Stays** | the payer kind (individual, joint, initial only, trust or organization), the number of people on the check, and each candidate's name-match labels | labels from the fixed set |
| payer_zip | **Stays** | yes/no per candidate for "same ZIP", and yes/no for "in MCFB's service area" | |
| memo_line | Derived | the memo, word by word through the word list | every word on the list; no digits |
| reply_slip_present | Sent | yes/no | |
| reply_slip_appeal_code | Sent | the code | must be in the appeals file and look like a code, else left out |
| reply_slip_id_printed | Sent | the donor ID | must be in the donor file. If it is not, Claude gets only "the slip has an ID that is not on file" |
| reply_slip_barcode | Derived | the donor ID and appeal code read from it | same two checks |
| reply_slip_handwritten | Derived | the note, word by word through the word list | every word on the list; no digits |

### Donor export (`p2_constituents.csv`) and gift export (`p2_gifts.csv`)
| Column | Treatment | What Claude gets |
|---|---|---|
| constituent_id | Sent | the IDs of this check's candidates only (at most 8), never the file. An ID shaped unlike the rest of the file holds the check back |
| display_name | **Stays** | name-match labels only |
| zip | **Stays** | yes/no for "same ZIP as the check" |
| has_email, has_phone, assigned_to, events_attended, volunteer_hours | **Stays** | nothing |
| constituent_type | Sent | one of five known types, or `Other` |
| monthly_status | Sent | one of three known statuses, or `Other` |
| do_not_solicit | Sent | yes/no |
| gift dates, amounts, counts, payment methods | Derived | gift count, check-gift count, usual gift, largest gift, days since the last gift, past holiday-mail gifts, and how this amount compares |

## The word list
Notes are the one place a donor writes freely, so they are the one place a name can hide. A note is sent word by word:
- A word crosses only if it is on the list in `src/airlock/wordlist.py` (793 ordinary words a donor uses to ask for something) and is not a name in this run's donor file or on its checks.
- Any other word becomes `[WORD]`, or `[NAME]` if it is a name in this run's files. Any digits become `[NUMBER]`. Email addresses and phone numbers become `[EMAIL]` and `[PHONE]`.
- Accents, possessives and curly apostrophes are folded first, so `García's` is compared as `garcia`.

| On the slip | What Claude gets |
|---|---|
| Please stop the mailings, email is fine | Please stop the mailings, email is fine |
| We moved! New address: 45 Pine Hollow Ct, Conroe | We moved! New address: [NUMBER] [WORD] [WORD] [WORD], [WORD] |
| In memory of Jesse Cypressgrove's mother | In memory of [NAME] [NAME] mother |
| In honor of Ethel Mayweather | In honor of [WORD] [WORD] |
| In memory of Blessing | In memory of [NAME] |
| New address: 1200 Memorial Drive | New address: [NUMBER] [NAME] [NAME] |
| Thank you - Honor Close | Thank you - [NAME] [NAME] |
| zip seven seven three eight one | [WORD] [NUMBER] [NUMBER] [NUMBER] [NUMBER] [NUMBER] |
| In memory of my husband | In memory of my husband |

### Where a name or an address goes
A word on the list can still be a name (Blessing, Hope) or part of a street (Memorial Drive). The list cannot tell which. So in the places where a name or an address is expected, a capitalised word is withheld even when it is on the list:
- after a title or a tribute phrase: Mr., Mrs., Dr., "in memory of", "in honor of", "on behalf of", "dear", "from"
- after "address", "moved", "now at", "live at", "mail to", "corner of"
- after "employer", "company", "work at", "retired from"
- capitalised words that end in a street word (Drive, Road, Way, Lane and the like), but not "Food Drive"
- two or more capitalised words straight after a number, as in "1200 Memorial Drive"
- capitalised words after a sign-off, as in "Thank you - Honor Close"

In a note written all in capitals there is no capital letter to go by, so every word in those places is withheld. Family words (my, our, husband, Mom, Dad) are kept, so "In memory of my husband" still reads.

Two more rules:
- Two or more number words in a row become `[NUMBER]`, so a ZIP or a phone number cannot be spelled out.
- An organization donor's name is watched as a phrase. With "First Community Church" in the donor file, that phrase is replaced in a note, and "our first gift" is not.

These rules were added after the red-team run below found names and streets made only of list words (D19). The exact cue words are in `_CUES`, `_STREET` and `_SIGNOFF` in `src/airlock/evidence.py`.

Rules for the list:
- A word goes on it only if a donor would use it to ask for something.
- A word that is also a common first name, surname, street or town never goes on it. That is why `will`, `may`, `hope`, `grace`, `bill`, `mark`, `love`, `young`, `park` and `spring` are missing. A test holds a list of such words and fails if one is added.
- When words were withheld and no request was found in what was left, or when most of the note was withheld (names, an address, a note in Spanish), the keying sheet says "Read the note on the paper slip" (D22).

## The guard
After a payload is built, different code reads it back, value by value, against the eight kinds. It does not trust the builder. One failure and the payload is not sent; that check goes to a person, marked "Blocked by the leak guard".

For the rules about places and phrases, the guard runs the note filter a second time on the text that is about to be sent. A text that would change is not sent.

Every payload that was sent is saved in `privacy_receipt.json` with a count of its values by kind, so anyone can read exactly what Claude saw.

## What was tested
All of this is on invented data. Rerun it with `uv run python scripts/leak_eval.py` (about 5 seconds, no API call) and `uv run python scripts/stress_eval.py --claude --offline`.

**Hostile inputs.** `scripts/redteam_corpus.py` holds 377 inputs written to get something past the airlock. They carry 488 planted names, addresses and numbers, in 30 kinds: names that are everyday words, look-alike letters and hidden characters, street addresses, numbers spelled out, text typed into the ID, amount, date and appeal-code columns, and hostile donor and appeals files. Each one runs through the first airlock we built (kept unchanged in `src/airlock/evidence_v1.py`) and through the current one.

| Airlock | Inputs that leaked | Planted secrets that leaked | Held back for a person |
|---|---|---|---|
| First (a block list of the names in the files) | 297 of 377 | 378 of 488 | 21 |
| Second (the eight kinds and the word list alone) | 39 of 377 | 42 of 488 | 8 |
| Current (plus the rules for places, phrases and columns) | 1 of 377 | 1 of 488 | 16 |

The one that still crosses is the memo "For An Do", where An Do is a person who is in no file. Both words are on the list because notes cannot be read without them, and nothing around them marks a name. `tests/test_redteam.py` names that case and fails if any other input crosses.

**Ordinary-word surnames.** The first airlock stopped the whole run if a donor's name was also a word in the payload. One donor named Null, True or False made it hold back 120 of 120 sample checks, and Holiday, Gift, First, Last or Mail 113 of 120. The current airlock holds back 0 of 120 for all 18 such names we tried, and 96 to 100 percent of the note words still cross.

**What the filter costs.**
- On the 120 sample checks no note changes: 409 of 409 note words cross.
- On 84 notes written the way people write (`data/stress/`), 604 of 798 words cross (76 percent). Claude, reading only what crossed, found every request on 75 of the 84 with no false alarm. Keyword rules reading the full raw text found every request on 38.
- The 9 notes Claude got wrong all lost a word it needed: "relocated", "ADDR", "house", "IMO", "IHO", and three notes in Spanish. The "read the note on the paper slip" mark is on 8 of those 9, and on 32 of the 84 notes in all.

**Not tested:** real MCFB notes; what Claude writes back (a reply is checked only for a donor ID that was not in the request); the desktop add-on beyond its unit tests.

## What this does not cover
- **Donor IDs and giving patterns are sent.** MCFB's rule allows them. Someone who also has Raiser's Edge can look an ID up; Claude cannot.
- **A few short English words are also names** (An, Do, My, To, So). They are on the list because notes are unreadable without them. When one is a name in this run's files it is replaced like any other name. When it belongs to someone in no file and nothing around it marks a name ("For An Do"), it crosses. That is the 1 in 377 above.
- **A name or a street made only of list words, written in lowercase or outside the places listed above, crosses.** "we moved to mission tx" is sent as "we moved to mission [WORD]". The house number, the ZIP and any word not on the list are still withheld, and the payer's own name is never on the list side: it is watched whatever its case.
- **An organization's name is watched as a phrase, not word by word.** If a note uses one word of it alone ("the Church"), that word crosses when it is on the list. Whether an organization's name counts as a donor name under MCFB's rule is a question for MCFB.
- **An appeal code that MCFB itself named after a person who is not in the donor file** ("SMITH-MEM") would cross if it is short and shaped like a code. Do not name appeal codes after people.
- **The shape rules were set on the sample files.** If MCFB's real donor IDs or appeal codes look different, they are withheld or the check is held back, which shows up at once in the receipt. `_ID_OK`, `_CODE_OK` and `_REF_OK` in `src/airlock/evidence.py` are the three lines to change.
- **The desktop add-on cannot stop a person typing a name into the chat.** Airlock's tools never return one, and the add-on tells Claude not to ask. Staff training covers the rest.
- **The word list is English.** A Spanish note is withheld almost entirely and goes to a person.
- **Airlock reads text fields, not check images.** It assumes the scanner or a person has already produced the fields.

## Two ways in, the same airlock
- **Command line and API (`airlock run`).** One request per check. The only content is the payload described here.
- **Claude desktop app (`airlock-mcp`).** The add-on runs on the coordinator's computer and is the only thing that opens the export files:
  - `find_check_files` returns file names, types and row counts, never contents.
  - `get_checks` returns the same payloads, after the guard has passed them.
  - `finish_deposit` and `review_queue` return donor IDs, tiers and questions.
- **Staff instruction.** Never attach an export file, or type a donor's name, into a Claude chat. Airlock reads the files itself.
