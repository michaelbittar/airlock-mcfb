# CLAUDE.md: instructions for any coding agent working on Airlock

**Airlock** matches mailed checks to Raiser's Edge donor IDs for the Montgomery County Food Bank (MCFB), and no donor name or address ever reaches Claude. It was built at the Houston Claude Code Impact Lab (Dec 12, 2026) for Problem 4, Track B ("mailed checks"). Start with `docs/PLAN.md`, then `docs/BUILD_LOG.md` (newest entry last) and `docs/DECISIONS.md`.

## Hard rules (MCFB's data rules, enforced in code)
1. **Never open real MCFB exports in Claude or Claude Code.** That means donor files, check scans and gift histories. Real data goes only through `uv run airlock run` on a staff machine. Only the de-identified evidence payload goes to the Claude API. The sample files in `data/sample/` are invented, so building with them is fine.
2. **The evidence schema is the airlock.** Every value sent is one of eight kinds (number, flag, label, id, code, date, ref, text); see `docs/DATA_RULES.md`. `CheckEvidence` in `src/airlock/evidence.py` must never gain a field that carries a name, address, ZIP, check number, bank or card number, or free text that has not gone through the word list. To add a field:
   - give it a kind in `FIELD_KINDS` (the guard blocks every payload that has a field without one)
   - update `docs/DATA_RULES.md`
   - extend the leak test and add a case to `scripts/redteam_corpus.py`
   - log a decision in `docs/DECISIONS.md`

   The word list in `src/airlock/wordlist.py` is the only vocabulary Claude can read from a donor's note. Never add a word that is also a first name, surname, street or town; the rules are at the top of that file.
3. **`uv run pytest` must pass before every commit.** The leak test scans every payload for name tokens, ZIPs and check numbers.
4. **A person approves everything.** Nothing writes into Raiser's Edge, Airtable, Primarius or Link2Feed. Outputs are files a person reviews and keys.
5. **Answer keys are for scoring only.** Read `data/answer-keys/` only through `uv run airlock eval`. Never tune rules by reading individual answer rows. `eval.json` in a results folder lists the missed rows under `misses`; do not read that list either. To find matcher weaknesses, use the stress set (`scripts/stress_eval.py`), whose truth is built from the invented donor file.
6. **No keys in files.** Use `ANTHROPIC_API_KEY` in the shell or `ant auth login`. Keep `.env` gitignored.

## Keep the trail (the project is handed to MCFB's team)
- After every meaningful change, append a timestamped entry to `docs/BUILD_LOG.md`: what changed, why, the commands, the results and numbers, and what's next.
- When you make a choice, add a numbered entry to `docs/DECISIONS.md` with the context, the decision and the consequences.
- Keep `docs/HANDOFF.md`, which covers how MCFB runs this on Monday, and `docs/DATA_RULES.md` true at all times.

## Commands
```bash
uv sync                                   # install (Python 3.12, pinned in .python-version)
uv run airlock --help
uv run airlock run                        # sample data -> out/ (uses the replay cache in .cache/ when present)
uv run airlock eval                       # score out/ against data/answer-keys/ (sample data only)
uv run pytest                             # leak tests, red-team corpus, parser tests, add-on tests
uv run python scripts/leak_eval.py        # attack the airlock with invented hostile inputs -> out/leak_eval.json
uv run python scripts/stress_eval.py      # harder checks and realistic notes, truth by construction (--claude calls the API)
uv run python scripts/repeat_eval.py out/two-key out/repeat   # do two runs of the same payloads agree?
uv run python scripts/build_demo.py       # demo/index.html from out/two-key (sample data only)
```

## Layout
- `src/airlock/`: `load.py` (CSV exports), `normalize.py` (names, amounts, barcodes), `match.py` (candidates, scores, rules key), `evidence.py` (schema, the eight kinds, note filter, leak guard), `wordlist.py` (the words a note may keep), `evidence_v1.py` (the first airlock, frozen; only `scripts/leak_eval.py` imports it, to show what it let through), `claude_key.py` (the Claude call, replay cache), `decide.py` (the two-key policy), `pipeline.py` (the run steps shared by the CLI and the add-on), `outputs.py` (xlsx, csv), `report.py` (report.html), `cli.py`, `mcp_server.py` (the Claude desktop add-on)
- `mcpb/`: the desktop add-on bundle (manifest, launcher, icon). `scripts/`: `build_bundle.py` (the .mcpb, not yet built), `build_demo.py` (the demo page), `leak_eval.py` and `redteam_corpus.py` (the adversarial leak test), `stress_eval.py` (harder checks and notes), `repeat_eval.py` (run-to-run agreement)
- `demo/`: `template.html` and the generated `index.html`, the one-page demo that plays by itself (D24); `template.v2.html`, the older step-by-step walk (`--template`); `shots/`, a still of each screen. Built only from sample-data runs (D11)
- `data/sample/`: invented sample exports from the Impact Lab repo
- `data/sample-replay/`: Claude's 120 saved answers from the run of record on the sample (`uv run airlock run --offline --cache data/sample-replay`). If the payload, the instructions or the model change, the replay misses and says so
- `data/answer-keys/`: Track B answer key, for `eval` only
- `data/stress/`: the stress set (invented; truth built from the sample donor file, not from the answer key)
- `docs/`: plan, build log, decisions, data rules, handoff, demo script
- `reference/`: a local clone of the Impact Lab repo (gitignored). Source: https://github.com/Houston-Claude-Community/impact-labs-december-2026
