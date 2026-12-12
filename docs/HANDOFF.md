# Handoff: running Airlock at MCFB

Airlock was built in one day, on invented sample data. It has never run on real MCFB data. This page says how MCFB would run it, what each output is for, what to check in the first week, and what is still open.

## Owner
- Named owner: to be named by MCFB. The brief asks for one. The natural owner is the Development Coordinator who keys mailed checks.
- Also use the outputs: Accounting (deposit totals) and the Donor Relations Coordinator, Tuesday to Thursday (follow-ups).
- Technical owner for setup and changes: to be named. Possibly one of MCFB's Claude Corps fellows.

## Two ways to run it

### 1. The morning command (the main path, D9)
One command on a staff machine reads the day's export files and writes the keying sheet. Nobody chats with anything.

```bash
uv run airlock run \
  --checks  ~/Airlock/in/check_scans.csv \
  --donors  ~/Airlock/in/donors.csv \
  --gifts   ~/Airlock/in/gifts.csv \
  --appeals ~/Airlock/in/appeals.csv \
  --zips    ~/Airlock/in/service_zips.csv \
  --out     ~/Airlock/out/2026-12-14
```

- It took about a minute for 120 checks and cost $1.37, which is 1.1 cents a check. At 75 checks a day that is about 86 cents a day, or about $43 for a 50-day season.
- It needs an API key on that machine: `ANTHROPIC_API_KEY` set in the shell, or `ant auth login`. Never put the key in a file in this folder. MCFB staff do not have a key today (see Open questions).
- It can be scheduled with Windows Task Scheduler or cron, because it is one command with no prompts. We did not set up or test a schedule.
- With no key, add `--rules-only`. The sheet is still written and no data leaves the machine. Every match then arrives as CONFIRM, and notes are read by keyword rules only. On the sample that gave 82 CONFIRM (all 82 right), 31 PERSON and 7 NEW.

### 2. The Claude desktop add-on (written, not bundled)
For staff who sign in to Claude Enterprise and have no API key. The coordinator asks Claude in the desktop app to match the day's checks. The add-on (`airlock-mcp`) runs on the coordinator's computer, is the only thing that opens the export files, and hands Claude the same name-free payloads the command sends. Claude's answers go back through the add-on, which applies the same two-key rule and writes the same files to `Documents/Airlock/<date>`.

Status, plainly: the add-on is written, and its tests drive a full 120-check deposit through it over the same protocol the desktop app uses. The one-click installer (`.mcpb`) is not built. We have no recorded run of it inside the Claude desktop app on a staff machine. Treat it as the second thing to try, after the command.

Manual setup, about 15 minutes, for IT or a Claude Corps fellow:
1. Install uv: https://docs.astral.sh/uv/getting-started/installation/
2. Put this folder on the coordinator's computer, for example `Documents\Airlock-app`.
3. Open the Claude app's config file, creating it if it is missing. Mac: `~/Library/Application Support/Claude/claude_desktop_config.json`. Windows: `%APPDATA%\Claude\claude_desktop_config.json`.
4. Add Airlock, with the full path to `uv` (`which uv` on Mac, `where uv` on Windows) and the folder from step 2:
   ```json
   {
     "mcpServers": {
       "airlock": {
         "command": "/full/path/to/uv",
         "args": ["--directory", "/full/path/to/Airlock-app", "run", "airlock-mcp"]
       }
     }
   }
   ```
5. Quit and reopen the Claude app. "airlock" should appear in the tools menu.
6. Try it on the sample files in `data/sample/` before any real file.

One rule for staff on this path: never attach an export file, or type a donor's name, into a Claude chat. Airlock reads the files itself. The add-on cannot stop a person typing a name.

## Daily use: the Development Coordinator
1. Save the day's check-scan export and the Raiser's Edge donor, gift and appeal exports where the run expects them.
2. After the run, open `keying_sheet.xlsx` in the day's output folder. It has a Summary tab, one tab per deposit batch, and a Follow-ups tab.
3. Work each batch tab from the top. The Tier column says what to do.

| Tier | What it means | What to do |
|---|---|---|
| AUTO | The rules and Claude separately named the same donor. | Key the gift into Raiser's Edge. |
| CONFIRM | One suggested donor and one thing to look at, such as words and numbers that disagree. | Glance at the paper check, then key it. |
| PERSON | The evidence is thin or it conflicts. The row holds a specific question. | Read the question, look at the paper, decide. |
| NEW | No record fits. | Search Raiser's Edge by the name and address on the check first. Create the donor only if no record exists (D10). |

4. Pass the Follow-ups tab on. Address changes and "read the note on paper" rows stay with you. Fund designations go to Accounting. The rest goes to Donor Relations.
5. Give `batch_totals.csv` to Accounting to match against the deposit.

The sheet shows donor IDs, amounts and check numbers. It shows no names; those are on the paper check and in Raiser's Edge. Airlock writes nothing into Raiser's Edge.

## What each output file is

| File | What is in it | Who uses it |
|---|---|---|
| `keying_sheet.xlsx` | Every check in keying order: tier, scan reference, check number and date, donor ID, amount to record, appeal, fund, why, what to check, follow-ups | Development Coordinator |
| `review_queue.csv` | Only the checks that need a person, with the question for each | Development Coordinator |
| `donor_relations_actions.csv` | One row per follow-up, with its owner: monthly giving, email only, no mail, tribute card, thank-you card, new or returning donor, fund designation, address change, read the note | Donor Relations, Accounting, Development Coordinator |
| `batch_totals.csv` | Per deposit batch: number of checks, total to record, amount conflicts, Backpack restricted total, funds that need a staff decision | Accounting |
| `privacy_receipt.json` | Every payload that was sent to Claude, in full, with a count of its values by kind; the list of fields never sent; anything the guard held back | The owner, and anyone who audits the run |
| `report.html` | A one-page summary of the run | Anyone |
| `decisions.json` | Every decision with both keys' answers and reasons | Technical owner |

All of these stay on the staff machine and are treated like any other donor file.

## When a check is held back
Before a payload is sent, the guard reads it back value by value. If any value fails its rule, nothing is sent to Claude for that check. On the sheet the check is in the PERSON tier, its Why starts with "Blocked by the leak guard; not sent to Claude", and its question is "Match this check by hand." The rules' suggestion is still shown.

- Handle it like any other PERSON check, from the paper.
- The run prints how many were held back ("Leak guard: N payloads blocked"). The receipt names the rule each one failed.
- One or two in a day is the guard doing its job. If many checks fail the same rule, stop and tell the technical owner. The export probably has a column in a shape the sample did not have.

On the 120 sample checks, 0 were held back.

## First-week checks
1. Before any real file: MCFB approves `docs/DATA_RULES.md` as the list of what Claude may receive, and names the owner.
2. First real day, run with `--rules-only`. Nothing leaves the machine. Confirm the files load and the sheet makes sense. The real export's column names may differ from the sample's; `src/airlock/load.py` is where they are read.
3. First two-key run: open `privacy_receipt.json`. Compare its list of fields sent with `docs/DATA_RULES.md`. Read ten payloads, including a few with notes. They must match the rules. If one does not, stop.
4. Check the IDs and codes. In the sample a donor ID looks like `C104775` and an appeal code like `26HOL-DM`. If MCFB's look different, Airlock leaves them out or holds those checks back, and you will see it at once: many checks held back, or payloads where `slip_donor_id` and `slip_appeal_code` are empty for slips that carry them. The shape rules are single lines near the top of `src/airlock/evidence.py` (`_ID_OK`, `_CODE_OK` and `_REF_OK`). Change the line, run `uv run pytest`, and log the change in `docs/DECISIONS.md`.
5. Key 20 checks by hand as you do today, next to Airlock's sheet, before trusting AUTO. Write down every disagreement. Airlock's 0 wrong in 178 auto-matches comes from invented data. Twenty real checks say more about MCFB's mail than our 373.
6. Watch how often "read the note on paper" appears. On our 84 stress notes it marked 32. If it marks nearly every note, the word list is missing words MCFB's donors use. The rules for adding a word are at the top of `src/airlock/wordlist.py`.

## Open questions for MCFB
- When a reply slip belongs to someone else (a relative's slip, or one misread digit), whose gift is it. Airlock suggests the record of the person who signed the check and leaves the decision to a person (D16).
- Whether an organization's name counts as a donor name under the data rule. Airlock watches a person's name word by word and an organization's name as a phrase (D19). MCFB should say if a church's or a business's name needs more care than that.
- API access. MCFB has Claude Enterprise seats and told us it has a $5,000 API budget, but staff have no API key today. Someone has to create one and decide which machine holds it.
- Whether MCFB's Enterprise plan allows a local add-on in the desktop app, if path 2 is wanted.
- What the real scanner export contains. The brief says the scanning tools tried so far could not pull the fields out reliably. Airlock starts from those fields and does not read check images.
- Whether MCFB's Raiser's Edge accepts a gift-batch import file. Until then the output is a sheet a person keys from.
- The earlier questions listed in `docs/DECISIONS.md` still stand.

## What's real and what's faked
Real, and measured today:
- The whole run on the sample files, with live calls to `claude-opus-5-5`: 76 of 120 checks ready to key with 0 wrong, 4 one-click confirms, 33 for a person, 7 probably new.
- A stress set of 253 harder checks and 84 notes: 0 wrong matches by the rules, by Claude, or by both together.
- A red-team of 377 hostile inputs. The first airlock leaked on 297 of them. The current one leaks on 1 and holds 16 back for a person.
- The cost, from recorded token counts.

Faked, assumed or not built:
- All data is invented: the Impact Lab's sample files and our own stress files. No real MCFB export was used at any point.
- No check image is read.
- The add-on's installer is not built, and the add-on has no recorded run inside the desktop app.
- No schedule was set up.
- The stress set and the hostile inputs were written by us, so they test what we thought of.
- The rule that sends "same surname and ZIP" to a person (D15) was written after we saw a total from the first score, so the sample's NEW numbers are not a blind result.

## For the technical owner
```bash
uv sync
uv run pytest                              # must pass before every change is kept
uv run airlock run --rules-only            # local rules only
uv run airlock run                         # both keys, through the API
uv run airlock show SCAN-0002              # what Claude gets for one check, next to what stays behind
uv run airlock eval                        # scores a sample-data run; not for real data
uv run python scripts/leak_eval.py         # the 377 hostile inputs
uv run python scripts/stress_eval.py       # the stress set
```
- Real exports go only through `uv run airlock run` on a staff machine. Do not open them in Claude or Claude Code.
- To add a field to what Claude receives, follow hard rule 2 in `CLAUDE.md`. A field without a declared kind blocks every payload, on purpose.
- Keep `docs/BUILD_LOG.md` and `docs/DECISIONS.md` going. They are how the next person finds out why something is the way it is.

## Next steps
- The CEO's daily list: who gave today, whether they gave before, whether this is their largest gift, and who else to contact. It can be built on the staff machine from the same run and scheduled for the morning.
- Build the add-on's installer and try it in the desktop app with MCFB's IT.
- A gift-batch import file, if Raiser's Edge accepts one.
- A Spanish word list, so Spanish notes are read instead of handed over whole.
