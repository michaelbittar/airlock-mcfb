# Airlock voiceover script

Open `demo/story.html` in a browser, full screen. Read one line, then click (or press →) for the next screen. 21 screens, about 2:00 without the optional last one. Left arrow goes back, R restarts. One example check runs through the whole story: Rose Alvarez, $50, "Use for Backpack program".

| # | Screen | Say |
|---|--------|-----|
| 1 | The check and the sticky note | Every holiday season, neighbors mail checks to the Montgomery County Food Bank. Like Rose's fifty dollars. |
| 2 | How it works today | Each check must be matched to the donor who sent it, in Raiser's Edge, the donor database. Today a person does that by hand, often by name alone. |
| 3 | The pain | All by hand, in the busiest weeks. One mailing brought 85 checks. |
| 4 | The notes | And many checks carry a wish: Backpack program, monthly giving, email me instead. |
| 5 | The rule | AI could help, but the food bank's rule is that donor names stay out of AI. |
| 6 | Meet the cast | So we built Airlock. Our matcher, the airlock, the guard and our rules are our own code on the food bank's computer. Claude is the only part across the wall. |
| 7 | How the cast fits together | Names stay home, only plain facts travel, and a person says yes. |
| 8 | The mail | Rose's check and Raiser's Edge stay on the food bank's computer. |
| 9 | Our matcher | Our matcher finds up to eight likely donors, like a lineup. Each has a donor ID, like an account number. |
| 10 | The airlock | The airlock blurs the faces. |
| 11 | Up close: the airlock | Here's how. Each donor in the lineup becomes clue words. Last name: exact. ZIP: same or different. Amount: typical. The note loses any name. Only one donor lines up on every clue. |
| 12 | The guard | The guard re-checks every message before it leaves. Claude can't leak a name it was never sent. |
| 13 | The wall | So amounts, dates, donor IDs, clue words and the cleaned note cross the wall. Names, addresses, ZIPs and check numbers never do. |
| 14 | Claude | Claude picks the donor and reads every note. On the sample, Claude sent 32 Backpack gifts to Accounting and 11 monthly-giving asks to Donor Relations. |
| 15 | Two keys | Our rules must pick the same donor as Claude, or a person decides. |
| 16 | A person | A person types every gift in. Nothing goes into Raiser's Edge by itself. |
| 17 | What we built, 1 | This isn't a prompt asking nicely. The data has no field a name could go in. Try adding one, and it's rejected. |
| 18 | What we built, 2 | Here's the guard. Every value must be one of eight safe kinds. Last name match, donor ID, amount: pass. Rose's name in the note, her ZIP in the amount box, or an extra name field: blocked, and the message stays home. |
| 19 | What we built, 3 | Claude's answer passes three checks. One: Claude fills in a fixed form, not a chat reply. Two: the donor must be on the shortlist, so a made-up ID is thrown out. Three: our own rules must pick the same donor, or a person decides. |
| 20 | Results and close | On the 120 sample checks: 76 ready to type in, zero wrong, zero names sent to Claude. This is Airlock. |
| 21 | Extra (optional) | We also attacked it with our own harder mail: 377 sneak attempts, one got through. Zero wrong on 253 tricky checks. |

All checks and donors on screen are invented sample data.

## If you're short on time (about 60 seconds)

Click the dots at the bottom to jump to these screens: 2, 5, 6, 11, 15, 20.

| # | Say |
|---|-----|
| 2 | Today a person matches every mailed check to the donor who sent it, in Raiser's Edge, by hand. |
| 5 | AI could help, but the food bank's rule is that donor names stay out of AI. |
| 6 | So we built Airlock. Our own code on the food bank's computer does the matching and hiding. Claude is the only part across the wall. |
| 11 | Each likely donor becomes clue words, like "last name exact, ZIP same", so Claude never sees a name. |
| 15 | Claude picks a donor, and our rules must agree, or a person decides. |
| 20 | 76 of 120 ready, zero wrong, zero names sent to Claude. This is Airlock. |
