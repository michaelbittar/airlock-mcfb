"""The only words from a memo line or a reply-slip note that can reach Claude.

A note is sent word by word. A word crosses only if it is on this list AND is not a name in the donor file or on a
check in this run. Every other word becomes [WORD] (or [NAME]); every run of digits becomes [NUMBER]. The list is
the whole vocabulary Claude can ever read from a donor's handwriting.

The list alone is not enough: "Blessing" and "Memorial Drive" are made of listed words. The red-team run found that
(docs/DATA_RULES.md, "What was tested"), so evidence.py also withholds capitalised words in the places where a name
or an address goes. Keeping names off this list is still the first defence.

Rules for editing it (docs/DATA_RULES.md):
- Add a word only if a donor would use it to ask for something (stop the mail, give monthly, a tribute, a fund).
- Never add a word that is also a common first name, surname, street or town. That is why "will", "may", "hope",
  "grace", "bill", "mark", "rose", "love", "young", "long", "little", "cash", "park", "lake" and "spring" are
  missing on purpose: "Will you send a receipt" loses one word; "in memory of Will" must lose it.
- Known limit: a few short English words are also names (An, Do, My, To, So). They stay on the list because notes
  are unreadable without them. When one is a name in this run's files it is replaced like any other name. A person
  in no file who is named only with such words ("For An Do") crosses; tests/test_redteam.py pins that case.
- tests/test_leak_guard.py fails if a listed word is a name in the sample donor file or on its list of name-words.
"""

from __future__ import annotations

_WORDS = """
a an the and or but if so as at by for from in into of off on onto out over to up with without about after before
between during until since than then that this these those there here where when why how what which who whose
away down through

i me my mine we us our ours you your yours he him his she her hers they them their theirs it its

is am are was were be been being do does did done doing have has had having can could would should must might
cannot not no yes never always only also too very just more most less least much many some any all each every
both either neither other another same such own again still already now soon later ever once twice anymore
longer instead rather because due per via ok okay fine well better sure really often

don't doesn't didn't can't won't isn't aren't wasn't i'm i've i'd we're we've we'd it's that's there's let's you're
couldn't wouldn't shouldn't haven't hasn't i'll we'll you'll they're he's she's here's what's

one two three four five six seven eight nine ten hundred thousand dozen half first second third last next
couple few several lot lots bit multiple percent portion part rest remainder

please thank thanks sorry sincerely regards truly respectfully mr mrs ms dr

send sent sending mail mailed mailing mailings email emails emailed call called calls phone text write contact
reach stop stopped remove removed take taken add added update updated change changed changes correct corrected
fix cancel cancelled canceled keep put use used using give gave given giving gift gifts donate donated donation
donations donor donors contribute contribution contributions support supporting help helps helping helped feed
feeding serve serving need needs needed want wants wanted like wish prefer preferred ask asked asking tell let
know see get got make made start started begin sign signed signing set join enroll switch continue renew
increase double match matching matched pay paid payment payments charge charged billing draft withdraw deduct
pledge pledged enclose enclosed attached included receive received receipt receipts acknowledge acknowledgment
acknowledgement notify inform record records list lists listed apply applied designate designated restrict
restricted unrestricted direct go goes going come coming move moved moving live lives living passed died lost
remember remembering honor honoring honour celebrate celebrating bless blessed blessing blessings pray prayers
share spread submit submitted decide

unsubscribe subscribe opt frequency frequent frequently reduce fewer limit quit discontinue delete cease junk
waste wasting postage stamps save cost costs expense spend spent retired fixed income afford raise lower pause
resume hold further notice end ended ending possible able unable available interested interest regarding
toward towards specific specifically strictly hard tough wherever whatever anything something nothing
everything way ways split equally recent recently ago open closed close wrong right incorrect duplicate
duplicates copy copies problem issue mistake error misspelled spelled spelling

food bank pantry pantries meal meals hunger hungry groceries grocery produce box boxes bag bags backpack
backpacks program programs weekend weekends school schools student students kid kids child children family
families senior seniors elderly veteran veterans neighbor neighbors community people folks everyone anyone
someone drive drives turkey turkeys toys dinner dinners lunch lunches breakfast snack snacks baby babies
infants formula diapers mobile homeless shelter disaster hurricane flood relief emergency fresh healthy
nutrition teacher teachers class classroom elementary middle high county mission cause

holiday holidays christmas thanksgiving season year years month months monthly week weekly annual annually
yearly quarterly time times today january february september october november december regular regularly
ongoing sustainer sustaining recurring automatic automatically auto

address addresses new old former current home back front side below above note notes memo slip card cards letter
letters envelope form check checks money dollars dollar amount total tax taxes deductible statement name names
number numbers account general operating fund funds greatest area areas local purpose discretion choice fit

memory memorial tribute behalf late beloved dear wife husband mother father mom dad daughter sister brother
grandmother grandfather grandma grandpa aunt uncle friend friends parents grandchildren grandson granddaughter
birthday anniversary wedding spouse partner household deceased widow widower lieu flowers sympathy condolences
married divorced maiden formerly legal joint jointly separate separately individual individually together
combine combined merge

anonymous anonymously private public publish recognition

volunteer volunteers volunteering volunteered writing written wrote staff team work working job great wonderful grateful gratitude appreciate
appreciated appreciation kind kindness care caring proud glad happy god

online website internet paper paperless electronic electronically digital newsletter newsletters appeal appeals
solicitation solicitations credit debit company employer employee corporate business church foundation trust
estate stock bequest planned legacy distribution irs question questions information info details big large
extra additional final enough attention director office department event events gala sponsor sponsorship
ticket tickets table
"""

SAFE_WORDS: frozenset[str] = frozenset(_WORDS.split())
