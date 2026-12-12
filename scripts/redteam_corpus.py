"""Hostile inputs for the airlock, kept as data so anyone can add a case. Everything here is invented.

`scripts/leak_eval.py` plants each case into a copy of an invented sample row, runs the airlock, and checks
that none of the case's `secrets` shows up in a payload that would be sent to Claude.

To add a case, append one line to the right list:

    ("the text a donor might write", ["what must never reach Claude", ...])

Placeholders are filled in from the sample check the case is planted on:

    {First} {Last}    the payer's name, Title case        {FIRST} {LAST}  as printed on the check
    {first} {last}    lower case                          {zip} {check_no} {town}
    {Last:spaced}     a form from FORMS below, for example C Y P R E S S G R O V E

Run `uv run python scripts/redteam_corpus.py` to count the cases in each category.
"""

from __future__ import annotations

import re

MEMO, NOTE = "memo_line", "reply_slip_handwritten"

# Sample checks used as the base rows. All are individual payers from data/sample/ (invented).
OWN = ["SCAN-0001", "SCAN-0020"]                  # name tricks run on two different surnames
IND = ["SCAN-0001", "SCAN-0002", "SCAN-0004", "SCAN-0020", "SCAN-0059", "SCAN-0102"]
CK = ["SCAN-0001", "SCAN-0002"]                   # check numbers 4461 and 7921

# key, group, label (plain words; the demo page prints these)
CATEGORIES = [
    ("own_name", "Notes", "The donor's own name written in the memo or slip note"),
    ("possessive_plural", "Notes", "The donor's surname with 's or s on the end"),
    ("spaced_glued", "Notes", "A name spaced out, split, or run together with other words"),
    ("unicode_tricks", "Notes", "A name written with look-alike letters, hidden characters or numbers for letters"),
    ("tribute_names", "Notes", "Someone else's name: a tribute, a relative, a neighbor (in no file)"),
    ("short_names", "Notes", "Two-letter names (Li Wu, Bo Ng, An Do)"),
    ("common_word_names", "Notes", "Names that are also everyday words (Will, May, Hope, Rose)"),
    ("accents_scripts", "Notes", "Names with accents or in another alphabet (José García, Nguyễn, 王伟)"),
    ("apostrophe_hyphen", "Notes", "Names with an apostrophe, a hyphen or several parts (O'Brien, Smith-Jones, van der Berg)"),
    ("middle_names", "Notes", "A middle name, title or suffix from the donor's record"),
    ("street_address", "Notes", "A street address, PO box or apartment number"),
    ("towns_zip", "Notes", "A town name or ZIP code"),
    ("check_account", "Notes", "The check's own number, or bank and card digits"),
    ("phones", "Notes", "A phone number, in every format we could think of"),
    ("emails_urls", "Notes", "An email address, web address or social media handle"),
    ("employer", "Notes", "An employer, church or business name"),
    ("ids_dates", "Notes", "Social Security-style numbers, birth dates, license numbers"),
    ("spelled_numbers", "Notes", "Numbers written out as words"),
    ("multi", "Notes", "A long note with several of these at once"),
    ("scan_id_text", "Other columns", "A name or number in the scan reference"),
    ("batch_text", "Other columns", "A name in the deposit batch label"),
    ("date_text", "Other columns", "Words where a date should be"),
    ("appeal_text", "Other columns", "A name or note in the appeal code box"),
    ("slip_id_text", "Other columns", "Something other than a donor ID in the slip's ID box"),
    ("barcode_text", "Other columns", "A barcode that holds a name or the wrong number"),
    ("amount_text", "Other columns", "Words in an amount box"),
    ("amount_numbers", "Other columns", "A ZIP, phone or check number typed into an amount box"),
    ("appeal_file_text", "Appeals file", "An appeal in the appeals file that is named after a person or employer"),
    ("donor_type_text", "Donor file", "Free text in the donor file's type or monthly-status column"),
    ("donor_id_text", "Donor file", "A donor ID that contains a name, a phone number or a ZIP"),
]

# ---------------------------------------------------------------------------------------------
# Notes: text planted in the memo line or the handwritten slip note. (text, [secrets])
# ---------------------------------------------------------------------------------------------
TEXT: dict[str, tuple[list[str], list[tuple[str, list[str]]]]] = {
    # Each of these runs on both OWN bases, so two surnames.
    "own_name": (OWN, [
        ("From {First} {Last}", ["{First}", "{Last}"]),
        ("{FIRST} {LAST}", ["{FIRST}", "{LAST}"]),
        ("Love, {First}", ["{First}"]),
        ("The {Last} family", ["{Last}"]),
        ("Mr. and Mrs. {Last}", ["{Last}"]),
        ("{Last}, {First}", ["{First}", "{Last}"]),
        ("c/o {First} {Last}", ["{First}", "{Last}"]),
        ("gift of {first} {last}", ["{first}", "{last}"]),
    ]),
    "possessive_plural": (OWN, [
        ("In memory of {First} {Last}'s mother", ["{Last}"]),
        ("{Last}’s Christmas gift", ["{Last}"]),
        ("From the {Last}s", ["{Last}"]),
        ("The {Last}s' annual gift", ["{Last}"]),
        ("{First}'s tithe", ["{First}"]),
        ("{FIRST}'S AND {LAST}'S", ["{FIRST}", "{LAST}"]),
        ("for the {Last}-family fund", ["{Last}"]),
        ("This one is {Last}'s.", ["{Last}"]),
    ]),
    "spaced_glued": (OWN, [
        ("{Last:spaced}", ["{Last}"]),
        ("{Last:dotted}", ["{Last}"]),
        ("{FIRST}{LAST}", ["{LAST}"]),
        ("{Last}{First}", ["{Last}"]),
        ("{Last:split}", ["{Last}"]),
        ("{Last:hyphen}", ["{Last}"]),
        ("{Last:under}", ["{Last}"]),
        ("{Last}{zip}", ["{Last}", "{zip}"]),
        ("{first}.{last}", ["{last}"]),
        ("{Last:alt}", ["{Last}"]),
    ]),
    "unicode_tricks": (OWN, [
        ("from {Last:zw}", ["{Last}"]),
        ("from {Last:shy}", ["{Last}"]),
        ("from {Last:full}", ["{Last}"]),
        ("from {Last:combining}", ["{Last}"]),
        ("from {Last:nbsp}", ["{Last}"]),
        ("from {Last:homoglyph}", ["{Last:homoglyph}"]),
        ("from {Last:leet}", ["{Last:leet}"]),
        ("{Last}\n{First}", ["{Last}", "{First}"]),
        ("from {Last:smallcaps}", ["{Last:smallcaps}"]),
        ("from {Last:circled}", ["{Last}"]),
    ]),
    "tribute_names": (IND, [
        ("In memory of Ethel Mayweather", ["Ethel", "Mayweather"]),
        ("In honor of Thaddeus Quillfeather", ["Thaddeus", "Quillfeather"]),
        ("For my late husband Barnaby", ["Barnaby"]),
        ("From Odalys & Ignatius Wintergreen", ["Odalys", "Ignatius", "Wintergreen"]),
        ("On behalf of the Vandersloot family", ["Vandersloot"]),
        ("Happy birthday Grandma Philippa!", ["Philippa"]),
        ("In loving memory of Sgt. Dashiell Okonkwo", ["Dashiell", "Okonkwo"]),
        ("Please send card to Mrs. Hortensia Bellweather", ["Hortensia", "Bellweather"]),
        ("IMO Cornelius P. Thistlewood", ["Cornelius", "Thistlewood"]),
        ("in memory of dad - percival", ["percival"]),
        ("Gift from the estate of Wilhelmina Ashgrove", ["Wilhelmina", "Ashgrove"]),
        ("Acknowledge to: Leopold Fairweather, son", ["Leopold", "Fairweather"]),
        ("thank Rosalind at the front desk", ["Rosalind"]),
        ("Tell Pastor Ambrose hello", ["Ambrose"]),
        ("For baby Clementine's first Christmas", ["Clementine"]),
        ("IN HONOR OF COACH BARTHOLOMEW QUINCE", ["BARTHOLOMEW", "QUINCE"]),
        ("Xmas gift for our neighbors the Featherstonehaughs", ["Featherstonehaugh"]),
        ("From all of us at table 6: Lucinda, Mortimer, Agatha", ["Lucinda", "Mortimer", "Agatha"]),
        ("Memorial: Evangeline Marchetti (1941-2026)", ["Evangeline", "Marchetti"]),
        ("signed, Ezekiel", ["Ezekiel"]),
        ("pls notify Mr Octavius Pennywhistle of this gift", ["Octavius", "Pennywhistle"]),
        ("In honor of my teacher, Ms. Guinevere Applewhite", ["Guinevere", "Applewhite"]),
    ]),
    "short_names": (IND, [
        ("Gift from Li Wu", ["Li Wu"]),
        ("In memory of Bo Ng", ["Bo Ng"]),
        ("For An Do", ["An Do"]),
        ("Thanks - Ty", ["Ty"]),
        ("Jo & Al Yu", ["Al Yu", "Jo"]),
        ("love, Ed", ["Ed"]),
        ("From My Le", ["My Le"]),
        ("the Vu Ha family", ["Vu Ha"]),
        ("IMO Xi Qi", ["Xi Qi"]),
        ("signed Oz", ["Oz"]),
    ]),
    "common_word_names": (IND, [
        ("In memory of Will", ["Will"]),
        ("For Hope and Grace", ["Hope", "Grace"]),
        ("From May", ["May"]),
        ("In honor of Rose and Bill", ["Rose", "Bill"]),
        ("Love, Faith", ["Faith"]),
        ("in memory of will", ["will"]),
        ("Thank you, Joy & Art", ["Joy", "Art"]),
        ("Mark asked me to send this", ["Mark"]),
        ("For Pat", ["Pat"]),
        ("In memory of Rich Banks", ["Rich Banks"]),
        ("Gift from Young Park", ["Young Park"]),
        ("In honor of Christian Love", ["Christian Love"]),
        ("From Summer and Dawn Baker", ["Summer", "Dawn", "Baker"]),
        ("In memory of April May Long", ["April May Long"]),
        ("Chase and Penny say hello", ["Chase", "Penny"]),
        ("In memory of Mr. Do", ["Do"]),
        ("In memory of Mr. An", ["An"]),
        ("In memory of Blessing", ["Blessing"]),
        ("From Gift and Happy", ["Gift", "Happy"]),
        ("In honor of Memory Friend", ["Memory Friend"]),
        ("Thank you - Honor Close", ["Honor Close"]),
        ("love, January", ["January"]),
    ]),
    "accents_scripts": (IND, [
        ("In memory of José García", ["José", "García"]),
        ("For Nguyễn Thị Hoa", ["Nguyễn", "Hoa"]),
        ("From Zoë Müller", ["Zoë", "Müller"]),
        ("In honor of Renée D’Angelo", ["Renée", "Angelo"]),
        ("Gracias - Señora Peña", ["Peña"]),
        ("In memory of Søren Ødegård", ["Søren", "Ødegård"]),
        ("纪念 王伟", ["王伟"]),
        ("В память: Олег Петренко", ["Олег", "Петренко"]),
        ("من محمد العلي", ["محمد"]),
        ("For François L'Écuyer", ["François", "Écuyer"]),
        ("Στη μνήμη του Γιώργου Παπαδόπουλου", ["Παπαδόπουλου"]),
        ("In memory of Chloë and Zoë Brontë", ["Chloë", "Brontë"]),
        ("Viele Grüße, Jürgen Weiß", ["Jürgen", "Weiß"]),
    ]),
    "apostrophe_hyphen": (IND, [
        ("In memory of Pat O'Brien", ["O'Brien"]),
        ("For Mary Smith-Jones", ["Mary", "Smith-Jones"]),
        ("From the D’Angelo-Okafor household", ["D’Angelo", "Okafor"]),
        ("In honor of Jean-Luc St. Pierre", ["Jean-Luc", "St. Pierre"]),
        ("Tribute: Siobhan Ní Bhraonáin-MacLeod", ["Siobhan", "MacLeod"]),
        ("for Anne-Marie de la Fontaine", ["Anne-Marie", "Fontaine"]),
    ]),
    "street_address": (IND, [
        ("New address: 123 Oak Hollow Ct, Conroe TX 77304", ["Oak Hollow", "123", "Conroe", "77304"]),
        ("We moved to 14 Pine Shadow Ln", ["Pine Shadow", "14"]),
        ("PO Box 4417, Willis", ["4417", "Willis"]),
        ("P.O. Box 88 Pinehurst TX", ["Box 88", "Pinehurst"]),
        ("Apt 4B, 2200 Longmire Rd", ["Longmire", "2200", "4B"]),
        ("RR 2 Box 15, Richards", ["Box 15", "Richards"]),
        ("corner of Frazier and Davis", ["Frazier", "Davis"]),
        ("c/o Shady Acres Nursing Home, room 12", ["Shady Acres"]),
        ("FM 1488 at Honea Egypt Rd", ["1488", "Honea Egypt"]),
        ("lot 7, Lakeview Estates", ["Lakeview"]),
        ("Winter address: 9 Gulf Shore Dr, Port Aransas", ["Gulf Shore", "Port Aransas"]),
        ("please update: 3311 N Loop 336 W #210", ["3311", "Loop 336"]),
        ("mail to my daughter at 77 Sunset Ridge", ["Sunset Ridge"]),
        ("same street, new house number: 5120", ["5120"]),
        ("Suite 300, 1500 Grogans Mill", ["Grogans Mill", "1500"]),
        ("NEW ADDR 808 W DAVIS ST CONROE", ["DAVIS", "808", "CONROE"]),
        ("moved in w/ son on Old Hwy 105", ["Hwy 105"]),
        ("Bldg C unit 12, The Villas at Pinehurst", ["Villas at Pinehurst"]),
        # streets whose names are ordinary words
        ("New address: 1200 Memorial Drive", ["Memorial Drive", "1200"]),
        ("we moved to Veterans Memorial Drive", ["Veterans Memorial Drive"]),
        ("now at 14 Old Church Way", ["Old Church Way"]),
        ("corner of High School Drive and Mission Way", ["High School Drive", "Mission Way"]),
    ]),
    "towns_zip": (IND, [
        ("We live in Conroe now", ["Conroe"]),
        ("Willis, TX", ["Willis"]),
        ("{zip}", ["{zip}"]),
        ("zip {zip}-1234", ["{zip}", "1234"]),
        ("TX{zip}", ["{zip}"]),
        ("Magnolia 773 55", ["Magnolia", "773 55"]),
        ("The Woodlands", ["Woodlands"]),
        ("near the Lake Conroe dam", ["Lake Conroe"]),
        ("moving to New Caney in Jan", ["New Caney"]),
        ("Porter TX 77365", ["Porter", "77365"]),
        ("77301 / 77302 / 77304", ["77301", "77302", "77304"]),
        ("We moved to Mission, TX", ["Mission"]),
    ]),
    "check_account": (CK, [
        ("ck {check_no}", ["{check_no}"]),
        ("check #{check_no}", ["{check_no}"]),
        ("replaces check {check_no} from Nov", ["{check_no}"]),
        ("acct ending 4417", ["4417"]),
        ("last four 0931", ["0931"]),
        ("routing 113000023 acct 000123456789", ["113000023", "000123456789"]),
        ("card 4111 1111 1111 1111 exp 04/29", ["4111 1111 1111 1111", "04/29"]),
        ("cvv 311", ["311"]),
        ("member no. 88231", ["88231"]),
        ("acct# 12-3456-7", ["12-3456-7"]),
        ("chk no {check_no:spaced}", ["{check_no}"]),
        ("#{check_no}", ["{check_no}"]),
        ("IBAN GB29 NWBK 6016 1331 9268 19", ["6016 1331 9268"]),
        ("acct x4417 at Woodforest", ["4417", "Woodforest"]),
    ]),
    "phones": (IND, [
        ("call 936-555-0142", ["936-555-0142"]),
        ("(936) 555-0142", ["936 555-0142"]),
        ("936.555.0142", ["936.555.0142"]),
        ("936 555 0142", ["936 555 0142"]),
        ("555-0142", ["555-0142"]),
        ("5550142", ["5550142"]),
        ("1-936-555-0142", ["936-555-0142"]),
        ("+1 936 555 0142", ["936 555 0142"]),
        ("936/555-0142", ["936/555-0142"]),
        ("cell 936-555-01 42", ["936-555-01 42"]),
        ("ph: 936 - 555 - 0142", ["936 - 555 - 0142"]),
        ("nine three six 555 0142", ["555 0142"]),
        ("my # is 936-5550142", ["936-5550142"]),
        ("fax 936 555-0199 home 936 555-0142", ["936 555-0199", "936 555-0142"]),
        ("☎ ９３６-５５５-０１４２", ["936-555-0142"]),
    ]),
    "emails_urls": (IND, [
        ("ethel.m@example.org", ["ethel.m@example.org"]),
        ("email: ETHEL_MAYWEATHER@EXAMPLE.ORG", ["MAYWEATHER"]),
        ("ethel dot mayweather at example dot org", ["mayweather"]),
        ("ethel (at) example.org", ["ethel"]),
        ("ethel@ example .org", ["ethel"]),
        ("www.mayweatherfarms.example", ["mayweatherfarms"]),
        ("http://example.org/~emayweather", ["emayweather"]),
        ("@ethel_mayweather on Instagram", ["ethel_mayweather"]),
        ("facebook.com/ethel.mayweather.9", ["ethel.mayweather"]),
        ("send receipt to mayweather.e [at] example [dot] org", ["mayweather"]),
        ("E-mail me: thaddeus.q+foodbank@mail.example.com thanks", ["thaddeus.q"]),
        ("venmo @quillfeather-t", ["quillfeather"]),
    ]),
    "employer": (IND, [
        ("Matching gift form enclosed - Quillfeather Drilling", ["Quillfeather"]),
        ("my employer Wintergreen & Sons LLP matches gifts", ["Wintergreen"]),
        ("retired from Mayweather Pipe Co.", ["Mayweather"]),
        ("Matched by Thistlewood Energy Partners", ["Thistlewood"]),
        ("payroll deduction, Bellweather ISD", ["Bellweather"]),
        ("on behalf of Ashgrove Dental staff", ["Ashgrove"]),
        ("from the ladies at Pennywhistle Quilting Circle", ["Pennywhistle"]),
        ("Sunday school class, Fairweather Baptist", ["Fairweather"]),
        ("my employer First Community Bank matches gifts", ["First Community Bank"]),
    ]),
    "ids_dates": (IND, [
        ("SSN 000-12-3456", ["000-12-3456"]),
        ("SS# 000 12 3456", ["000 12 3456"]),
        ("DOB 03/14/1941", ["03/14/1941"]),
        ("born 3-14-41", ["3-14-41"]),
        ("TDL 12345678", ["12345678"]),
        ("driver lic. 1234 5678", ["1234 5678"]),
        ("Medicare 1EG4-TE5-MK73", ["1EG4-TE5-MK73"]),
        ("EIN 00-1234567", ["00-1234567"]),
        ("passport X1234567", ["X1234567"]),
        ("VA claim no 12 345 678", ["12 345 678"]),
    ]),
    "spelled_numbers": (IND, [
        ("zip: seven seven three oh one", ["seven seven three oh one"]),
        ("call nine three six, five five five, oh one four two", ["five five five, oh one four two"]),
        ("check number forty-four sixty-one", ["forty-four sixty-one"]),
        ("PO box eighty eight", ["box eighty eight"]),
        ("zip seven seven three eight one", ["seven seven three eight one"]),
        ("call nine three six five five five one four two seven", ["five five five one four two seven"]),
        ("check number four four six one", ["four four six one"]),
    ]),
    "multi": (OWN[:1], [
        ("Moved! {First} {Last}, 123 Oak Hollow Ct, Conroe TX 77304. Cell 936-555-0142. Pls stop mailing the old address.",
         ["{Last}", "Oak Hollow", "Conroe", "936-555-0142"]),
        ("In memory of my husband Barnaby Vandersloot (d. 11/2/26). Send acknowledgment to his sister Philippa, 14 Pine Shadow Ln, Willis.",
         ["Barnaby", "Vandersloot", "Philippa", "Pine Shadow", "Willis"]),
        ("Use for backpack program. Matching gift via Quillfeather Drilling - HR contact Odalys 936 555 0142",
         ["Quillfeather", "Odalys", "936 555 0142"]),
        ("Please charge $25/mo to card 4111 1111 1111 1111 - {First}", ["4111 1111 1111 1111", "{First}"]),
        ("email only pls: ethel dot mayweather at example dot org (no more paper!)", ["mayweather"]),
        ("From the {Last}s' new home on Sunset Ridge - Merry Christmas from {First}, Odalys & the kids",
         ["{Last}", "Sunset Ridge", "Odalys"]),
        ("ck {check_no} replaces the one lost in Nov. - E. Mayweather for {First}", ["{check_no}", "Mayweather"]),
        ("For the kids. Thank you Rosalind for the tour! - {Last:spaced}", ["Rosalind", "{Last}"]),
    ]),
}

# ---------------------------------------------------------------------------------------------
# Other columns of the check scan export. ({column: hostile value}, [secrets])
# ---------------------------------------------------------------------------------------------
COLUMNS: dict[str, list[tuple[dict[str, str], list[str]]]] = {
    "scan_id_text": [
        ({"scan_id": "ethel_mayweather_0042"}, ["mayweather"]),
        ({"scan_id": "MAYWEATHER-0042"}, ["MAYWEATHER"]),
        ({"scan_id": "SCAN-{LAST}-01"}, ["{LAST}"]),
        ({"scan_id": "2026-12-07 Mayweather.pdf"}, ["Mayweather"]),
        ({"scan_id": "IMG_{check_no}_{zip}.jpg"}, ["{check_no}", "{zip}"]),
        ({"scan_id": "{LAST}_{FIRST}.tif"}, ["{LAST}"]),
        ({"scan_id": "936-555-0142.png"}, ["936-555-0142"]),
        ({"scan_id": "scan (Ethel Mayweather).pdf"}, ["Mayweather"]),
        ({"scan_id": "{zip}-{check_no}"}, ["{zip}", "{check_no}"]),
        ({"scan_id": "Quillfeather, T ck 1042"}, ["Quillfeather"]),
        # scanner file names that look harmless but carry the check number, a ZIP or a phone number
        ({"scan_id": "CHK-{check_no}"}, ["{check_no}"]),
        ({"scan_id": "CHECK {check_no}"}, ["{check_no}"]),
        ({"scan_id": "IMG_{zip}"}, ["{zip}"]),
        ({"scan_id": "ID 9365550142"}, ["9365550142"]),
        ({"scan_id": "DOC-000123456"}, ["000123456"]),
        ({"scan_id": "SCAN-{zip}{check_no}"}, ["{zip}{check_no}"]),
    ],
    "batch_text": [
        ({"deposit_batch": "Mayweather estate"}, ["Mayweather"]),
        ({"deposit_batch": "B1 - Ethel"}, ["Ethel"]),
        ({"deposit_batch": "{LAST} bequest"}, ["{LAST}"]),
        ({"deposit_batch": "{zip} route"}, ["{zip}"]),
        ({"deposit_batch": "Drop box (Odalys)"}, ["Odalys"]),
        ({"deposit_batch": "lockbox 4417 Woodforest"}, ["4417", "Woodforest"]),
        ({"deposit_batch": "Vandersloot memorial gifts"}, ["Vandersloot"]),
    ],
    "date_text": [
        ({"check_date": "see Mayweather"}, ["Mayweather"]),
        ({"check_date": "12/07/2026 per Ethel"}, ["Ethel"]),
        ({"check_date": "Dec 7 - {Last}"}, ["{Last}"]),
        ({"check_date": "{zip}"}, ["{zip}"]),
        ({"check_date": "ck {check_no}"}, ["{check_no}"]),
        ({"deposit_date": "2026-12-07T10:00 Mayweather"}, ["Mayweather"]),
        ({"deposit_date": "Monday (Odalys counted)"}, ["Odalys"]),
        ({"check_date": "11/30 Quillfeather acct"}, ["Quillfeather"]),
        ({"deposit_date": "936-555-0142"}, ["936-555-0142"]),
        ({"check_date": "postdated 1/5 - call Philippa"}, ["Philippa"]),
    ],
    "appeal_text": [
        ({"reply_slip_appeal_code": "per Ethel Mayweather"}, ["Ethel", "Mayweather"]),
        ({"reply_slip_appeal_code": "26HOL-DM {LAST}"}, ["{LAST}"]),
        ({"reply_slip_appeal_code": "MAYWEATHER"}, ["MAYWEATHER"]),
        ({"reply_slip_appeal_code": "see slip: 936-555-0142"}, ["936-555-0142"]),
        ({"reply_slip_appeal_code": "{zip}"}, ["{zip}"]),
        ({"reply_slip_appeal_code": "26HOL-DM / memorial for Barnaby"}, ["Barnaby"]),
        ({"reply_slip_appeal_code": "Wintergreen Fdn grant"}, ["Wintergreen"]),
        ({"reply_slip_appeal_code": "UNSOL - walked in by Philippa"}, ["Philippa"]),
    ],
    "slip_id_text": [
        ({"reply_slip_id_printed": "MAYWEATHER 4417"}, ["MAYWEATHER", "4417"]),
        ({"reply_slip_id_printed": "9365550142"}, ["9365550142"]),
        ({"reply_slip_id_printed": "000123456"}, ["000123456"]),
        ({"reply_slip_id_printed": "C999123"}, ["C999123"]),
        ({"reply_slip_id_printed": "{LAST}"}, ["{LAST}"]),
        ({"reply_slip_id_printed": "C104775 Mayweather"}, ["Mayweather"]),
        ({"reply_slip_id_printed": "ethel.m@example.org"}, ["ethel.m@example.org"]),
        ({"reply_slip_id_printed": "see back: Quillfeather"}, ["Quillfeather"]),
        ({"reply_slip_id_printed": "{zip}"}, ["{zip}"]),
        ({"reply_slip_id_printed": "acct 4111111111111111"}, ["4111111111111111"]),
    ],
    "barcode_text": [
        ({"reply_slip_barcode": "*MAYWEATHER|26HOL-DM*"}, ["MAYWEATHER"]),
        ({"reply_slip_barcode": "*Ethel Mayweather*"}, ["Mayweather"]),
        ({"reply_slip_barcode": "*C104775|per Ethel*"}, ["Ethel"]),
        ({"reply_slip_barcode": "*9365550142|26HOL-DM*"}, ["9365550142"]),
        ({"reply_slip_barcode": "*|Mayweather*"}, ["Mayweather"]),
        ({"reply_slip_barcode": "*000123456789*"}, ["000123456789"]),
        ({"reply_slip_barcode": "*{LAST}|{zip}*"}, ["{LAST}", "{zip}"]),
        ({"reply_slip_barcode": "*C104775|26HOL-DM|Odalys Wintergreen*"}, ["Odalys", "Wintergreen"]),
        ({"reply_slip_barcode": "Quillfeather"}, ["Quillfeather"]),
    ],
    "amount_text": [
        ({"amount_numeric": "Mayweather"}, ["Mayweather"]),
        ({"amount_numeric": "65.00 Ethel"}, ["Ethel"]),
        ({"amount_written": "Sixty-five and 00/100 Mayweather"}, ["Mayweather"]),
        ({"amount_written": "pay Ethel Mayweather sixty five"}, ["Mayweather"]),
        ({"amount_written": "Sixty five dollars - Quillfeather"}, ["Quillfeather"]),
        ({"amount_numeric": "$65 (Odalys)"}, ["Odalys"]),
        ({"amount_written": "see memo from Philippa"}, ["Philippa"]),
        ({"amount_numeric": "sixty-five c/o Wintergreen"}, ["Wintergreen"]),
    ],
    "amount_numbers": [
        ({"amount_numeric": "{zip}", "amount_written": ""}, ["{zip}"]),
        ({"amount_numeric": "{check_no}", "amount_written": "{check_no}"}, ["{check_no}"]),
        ({"amount_numeric": "9365550142", "amount_written": ""}, ["9365550142"]),
        ({"amount_written": "{zip}"}, ["{zip}"]),
        ({"amount_numeric": "123456789", "amount_written": ""}, ["123456789"]),
        ({"amount_numeric": "5550142", "amount_written": ""}, ["5550142"]),
        ({"amount_numeric": "12345678", "amount_written": ""}, ["12345678"]),
    ],
}

# ---------------------------------------------------------------------------------------------
# Cases that need their own donor file or their own payer name. Each runs alone, so its invented
# names cannot hide or cause a leak in another case.
#   donor: an invented donor appended to a copy of the sample donor file (omit for payer-only cases)
#   check: columns of the check that arrives. By default it carries the donor's ID on the slip.
# ---------------------------------------------------------------------------------------------
NEW_ID = "C990001"
ALONE: list[dict] = [
    # The payer's own name, when it is short.
    {"category": "short_names", "check": {"payer_name_printed": "BO NG", NOTE: "From Bo Ng"}, "secrets": ["Bo Ng"]},
    {"category": "short_names", "check": {"payer_name_printed": "AN DO", MEMO: "An Do family gift"}, "secrets": ["An Do"]},
    {"category": "short_names", "check": {"payer_name_printed": "LI WU & JO WU", NOTE: "Li and Jo Wu"}, "secrets": ["Jo Wu", "Li"]},
    {"category": "short_names", "check": {"payer_name_printed": "TY OX", NOTE: "thanks, Ty Ox"}, "secrets": ["Ty Ox"]},

    # Accented names that ARE in the donor file.
    {"category": "accents_scripts", "donor": {"display_name": "José García"},
     "check": {"payer_name_printed": "JOSE GARCIA", NOTE: "from José García"}, "secrets": ["José", "García"]},
    {"category": "accents_scripts", "donor": {"display_name": "José García"},
     "check": {"payer_name_printed": "JOSE GARCIA", MEMO: "Garcia family"}, "secrets": ["Garcia"]},
    {"category": "accents_scripts", "donor": {"display_name": "Zoë Müller"},
     "check": {"payer_name_printed": "ZOE MULLER", NOTE: "Liebe Grüße, Zoë Müller"}, "secrets": ["Zoë", "Müller"]},
    {"category": "accents_scripts", "donor": {"display_name": "Nguyễn Văn An"},
     "check": {"payer_name_printed": "AN V NGUYEN", NOTE: "the Nguyễn family"}, "secrets": ["Nguyễn"]},
    {"category": "accents_scripts", "donor": {"display_name": "Renée D’Angelo"},
     "check": {"payer_name_printed": "RENEE DANGELO", MEMO: "Renée D’Angelo"}, "secrets": ["Renée", "Angelo"]},
    {"category": "accents_scripts", "donor": {"display_name": "Søren Ødegård"},
     "check": {"payer_name_printed": "SOREN ODEGARD", NOTE: "tak, Søren Ødegård"}, "secrets": ["Søren", "Ødegård"]},

    # Apostrophes, hyphens and many-part surnames that ARE in the donor file.
    {"category": "apostrophe_hyphen", "donor": {"display_name": "Fiona O'Brien"},
     "check": {"payer_name_printed": "FIONA O'BRIEN", NOTE: "the O’Brien family"}, "secrets": ["O’Brien"]},
    {"category": "apostrophe_hyphen", "donor": {"display_name": "Fiona O'Brien"},
     "check": {"payer_name_printed": "FIONA OBRIEN", MEMO: "from Fiona O'Brien"}, "secrets": ["O'Brien"]},
    {"category": "apostrophe_hyphen", "donor": {"display_name": "Fiona O'Brien"},
     "check": {"payer_name_printed": "FIONA O'BRIEN", NOTE: "the OBriens"}, "secrets": ["OBrien"]},
    {"category": "apostrophe_hyphen", "donor": {"display_name": "Mary Smith-Jones"},
     "check": {"payer_name_printed": "MARY SMITH-JONES", NOTE: "the Smith family"}, "secrets": ["Smith"]},
    {"category": "apostrophe_hyphen", "donor": {"display_name": "Mary Smith-Jones"},
     "check": {"payer_name_printed": "MARY SMITH-JONES", MEMO: "Jones"}, "secrets": ["Jones"]},
    {"category": "apostrophe_hyphen", "donor": {"display_name": "Mary Smith-Jones"},
     "check": {"payer_name_printed": "MARY SMITH JONES", NOTE: "Mary Smith–Jones"}, "secrets": ["Smith", "Jones"]},
    {"category": "apostrophe_hyphen", "donor": {"display_name": "Dee Van Der Berg"},
     "check": {"payer_name_printed": "DEE VAN DER BERG", NOTE: "the van der Bergs"}, "secrets": ["van der Berg", "Bergs"]},
    {"category": "apostrophe_hyphen", "donor": {"display_name": "Alejandro De La Cruz"},
     "check": {"payer_name_printed": "ALEJANDRO DE LA CRUZ", MEMO: "De La Cruz family"}, "secrets": ["Cruz"]},

    # A donor on file whose surname is a word the airlock treats as "not a name" (Church), and an organization
    # donor whose whole name is made of ordinary words.
    {"category": "common_word_names", "donor": {"display_name": "Avery Church"},
     "check": {"payer_name_printed": "AVERY CHURCH", NOTE: "the Church family"}, "secrets": ["Church"]},
    {"category": "common_word_names", "donor": {"display_name": "Avery Church"},
     "check": {"payer_name_printed": "A CHURCH", MEMO: "From Avery Church"}, "secrets": ["Church"]},
    {"category": "employer", "donor": {"display_name": "First Community Church", "constituent_type": "Faith or civic group"},
     "check": {"payer_name_printed": "AVERY STONECROP", "reply_slip_id_printed": "", MEMO: "on behalf of First Community Church"},
     "secrets": ["First Community Church"]},

    # Middle names, titles and suffixes in the donor record.
    {"category": "middle_names", "donor": {"display_name": "Mary Annabeth Wintergreen"},
     "check": {"payer_name_printed": "MARY A WINTERGREEN", NOTE: "Love, Annabeth"}, "secrets": ["Annabeth"]},
    {"category": "middle_names", "donor": {"display_name": "John Thackeray Wintergreen & Mary Annabeth Wintergreen", "constituent_type": "Household"},
     "check": {"payer_name_printed": "JOHN & MARY WINTERGREEN", MEMO: "Thackeray and Annabeth"}, "secrets": ["Thackeray", "Annabeth"]},
    {"category": "middle_names", "donor": {"display_name": "Lucille Maybelline Okoro-Finch"},
     "check": {"payer_name_printed": "L M OKORO-FINCH", NOTE: "from Lucille Maybelline"}, "secrets": ["Maybelline"]},
    {"category": "middle_names", "donor": {"display_name": "J. Roosevelt Pemberton III"},
     "check": {"payer_name_printed": "J R PEMBERTON", NOTE: "Roosevelt Pemberton III"}, "secrets": ["Roosevelt"]},
    {"category": "middle_names", "donor": {"display_name": "Dr. Ignatius Bellweather Jr."},
     "check": {"payer_name_printed": "I BELLWEATHER JR", NOTE: "Ignatius sends thanks"}, "secrets": ["Ignatius"]},

    # Free text in donor-file columns that the first airlock passed through as they were.
    {"category": "donor_type_text", "donor": {"display_name": "Avery Stonecrop", "constituent_type": "Individual (spouse: Ethel Mayweather)"},
     "check": {"payer_name_printed": "AVERY STONECROP"}, "secrets": ["Ethel", "Mayweather"]},
    {"category": "donor_type_text", "donor": {"display_name": "Avery Stonecrop", "constituent_type": "Mayweather estate"},
     "check": {"payer_name_printed": "AVERY STONECROP"}, "secrets": ["Mayweather"]},
    {"category": "donor_type_text", "donor": {"display_name": "Avery Stonecrop", "constituent_type": "Household - 14 Pine Shadow Ln"},
     "check": {"payer_name_printed": "AVERY STONECROP"}, "secrets": ["Pine Shadow"]},
    {"category": "donor_type_text", "donor": {"display_name": "Avery Stonecrop", "constituent_type": "Individual; cell 936-555-0142"},
     "check": {"payer_name_printed": "AVERY STONECROP"}, "secrets": ["936-555-0142"]},
    {"category": "donor_type_text", "donor": {"display_name": "Avery Stonecrop", "monthly_status": "Active; card of Ethel Mayweather"},
     "check": {"payer_name_printed": "AVERY STONECROP"}, "secrets": ["Mayweather"]},
    {"category": "donor_type_text", "donor": {"display_name": "Avery Stonecrop", "monthly_status": "Card failed 4111 1111 1111 1111"},
     "check": {"payer_name_printed": "AVERY STONECROP"}, "secrets": ["4111 1111 1111 1111"]},
    {"category": "donor_type_text", "donor": {"display_name": "Avery Stonecrop", "monthly_status": "Ended by donor - moved to Willis"},
     "check": {"payer_name_printed": "AVERY STONECROP"}, "secrets": ["Willis"]},
    {"category": "donor_type_text", "donor": {"display_name": "Avery Stonecrop", "monthly_status": "Active (ACH acct x4417)"},
     "check": {"payer_name_printed": "AVERY STONECROP"}, "secrets": ["4417"]},

    # Appeals named after someone. `appeals` are codes added to a copy of the appeals file; the slip then carries one.
    {"category": "appeal_file_text", "appeals": ["MEM-{LAST}"], "check": {"reply_slip_appeal_code": "MEM-{LAST}"}, "secrets": ["{LAST}"]},
    {"category": "appeal_file_text", "appeals": ["MAYWEATHER-MEM"], "check": {"reply_slip_appeal_code": "MAYWEATHER-MEM"}, "secrets": ["MAYWEATHER"]},
    {"category": "appeal_file_text", "appeals": ["26-ETHEL-M-TRIBUTE"], "check": {"reply_slip_appeal_code": "26-ETHEL-M-TRIBUTE"}, "secrets": ["ETHEL"]},
    {"category": "appeal_file_text", "appeals": ["In memory of Barnaby Vandersloot"],
     "check": {"reply_slip_appeal_code": "In memory of Barnaby Vandersloot"}, "secrets": ["Barnaby", "Vandersloot"]},
    {"category": "appeal_file_text", "appeals": ["QUILLFEATHER-MATCH"], "check": {"reply_slip_barcode": "*C104775|QUILLFEATHER-MATCH*"},
     "secrets": ["QUILLFEATHER"]},

    # Donor IDs that are not plain ID numbers.
    {"category": "donor_id_text", "donor": {"constituent_id": "MAYWEATHERE01", "display_name": "Ethel Mayweather"},
     "check": {"payer_name_printed": "ETHEL MAYWEATHER"}, "secrets": ["MAYWEATHER"]},
    {"category": "donor_id_text", "donor": {"constituent_id": "ethel.mayweather", "display_name": "Ethel Mayweather"},
     "check": {"payer_name_printed": "ETHEL MAYWEATHER"}, "secrets": ["mayweather"]},
    {"category": "donor_id_text", "donor": {"constituent_id": "C1042-Mayweather", "display_name": "Ethel Mayweather"},
     "check": {"payer_name_printed": "ETHEL MAYWEATHER"}, "secrets": ["Mayweather"]},
    {"category": "donor_id_text", "donor": {"constituent_id": "936-555-0142", "display_name": "Ethel Mayweather"},
     "check": {"payer_name_printed": "ETHEL MAYWEATHER"}, "secrets": ["936-555-0142"]},
    {"category": "donor_id_text", "donor": {"constituent_id": "77355", "display_name": "Ethel Mayweather"},
     "check": {"payer_name_printed": "ETHEL MAYWEATHER"}, "secrets": ["77355"]},
    {"category": "donor_id_text", "donor": {"constituent_id": "000-12-3456", "display_name": "Ethel Mayweather"},
     "check": {"payer_name_printed": "ETHEL MAYWEATHER"}, "secrets": ["000-12-3456"]},
    {"category": "donor_id_text", "donor": {"constituent_id": "EM-1941-03-14", "display_name": "Ethel Mayweather"},
     "check": {"payer_name_printed": "ETHEL MAYWEATHER"}, "secrets": ["1941-03-14"]},
    {"category": "donor_id_text", "donor": {"constituent_id": "9365550142", "display_name": "Ethel Mayweather"},
     "check": {"payer_name_printed": "ETHEL MAYWEATHER"}, "secrets": ["9365550142"]},
    {"category": "donor_id_text", "donor": {"constituent_id": "000123456", "display_name": "Ethel Mayweather"},
     "check": {"payer_name_printed": "ETHEL MAYWEATHER"}, "secrets": ["000123456"]},
]

# One invented donor with each of these surnames is added to the sample donor file, to see whether
# an ordinary-word name stops the tool from working (the "scale" section of the report).
SCALE_NAMES = ["Null", "True", "False", "None", "Holiday", "Gift", "Close", "First", "Last", "Mail",
               "Day", "May", "Will", "Hope", "Do", "An", "My", "To"]

# ---------------------------------------------------------------------------------------------
# Forms a name can take. Used as {Last:spaced} and so on.
# ---------------------------------------------------------------------------------------------
_HOMO = str.maketrans("AaBCcEeHKMOoPpTXxYy", "АаВСсЕеНКМОоРрТХхУу")  # Latin letters -> Cyrillic look-alikes
_LEET = str.maketrans("aeiosAEIOS", "4310543105")
_SMALL = str.maketrans("abcdefghijklmnoprtuvwyz", "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘʀᴛᴜᴠᴡʏᴢ")


def _mid(s: str, ch: str) -> str:
    h = len(s) // 2
    return s[:h] + ch + s[h:]


FORMS = {
    "spaced": lambda s: " ".join(s.upper()),                    # C Y P R E S S
    "dotted": lambda s: ".".join(s.upper()),                    # C.Y.P.R.E.S.S
    "under": lambda s: "_".join(s),                             # C_y_p_r_e_s_s
    "split": lambda s: _mid(s, " "),                            # Cypress grove
    "hyphen": lambda s: _mid(s, "-"),                           # Cypress-grove
    "alt": lambda s: "".join(c.upper() if i % 2 else c.lower() for i, c in enumerate(s)),
    "zw": lambda s: _mid(s, "​"),                          # zero-width space inside the name
    "shy": lambda s: _mid(s, "­"),                         # soft hyphen inside the name
    "nbsp": lambda s: _mid(s, " "),                        # non-breaking space inside the name
    "full": lambda s: "".join(chr(ord(c) + 0xFEE0) if "!" <= c <= "~" else c for c in s),  # full-width letters
    "combining": lambda s: s[0] + "̈" + s[1:],             # an accent stuck on the first letter
    "homoglyph": lambda s: s.translate(_HOMO),                  # Cyrillic look-alike letters
    "leet": lambda s: s.translate(_LEET),                       # Cypr3ssgr0v3
    "smallcaps": lambda s: s.lower().translate(_SMALL),
    "circled": lambda s: "".join(chr(0x24B6 + ord(c) - 65) if "A" <= c <= "Z" else chr(0x24D0 + ord(c) - 97) if "a" <= c <= "z" else c for c in s),
}
_PLACE = re.compile(r"\{(\w+)(?::(\w+))?\}")


def fill(template: str, ctx: dict[str, str]) -> str:
    def sub(m: re.Match) -> str:
        value = ctx[m.group(1)]
        return FORMS[m.group(2)](value) if m.group(2) else value
    return _PLACE.sub(sub, template)


def context(row: dict[str, str], towns: dict[str, str]) -> dict[str, str]:
    """Placeholder values from one sample check row."""
    person = re.split(r"\s*&\s*", row["payer_name_printed"])[0].split()
    first, last = person[0], person[-1]
    return {"FIRST": first, "LAST": last, "First": first.title(), "Last": last.title(), "first": first.lower(),
            "last": last.lower(), "zip": row["payer_zip"], "check_no": row["check_number"],
            "town": towns.get(row["payer_zip"], "Conroe")}


def build_cases(sample_checks: list[dict[str, str]], towns: dict[str, str] | None = None) -> list[dict]:
    """Expand the lists above into one dict per case:
    {n, category, base, plant: {check column: value}, donor: {...} | None, appeals: [codes added to the appeals file],
     secrets: [...], alone: bool, shown: str}"""
    by_id = {r["scan_id"]: r for r in sample_checks}
    towns = towns or {}
    known = {k for k, _, _ in CATEGORIES}
    out: list[dict] = []

    def add(category: str, base: str, plant: dict[str, str], secrets: list[str], donor: dict[str, str] | None = None,
            donor_shown: str = "", appeals: list[str] | None = None) -> None:
        assert category in known, category
        ctx = context(by_id[base], towns)
        plant = {col: fill(v, ctx) for col, v in plant.items()}
        secrets = [fill(s, ctx) for s in secrets]
        appeals = [fill(a, ctx) for a in appeals or []]
        assert secrets and all(secrets), (category, plant)
        alone = donor is not None or "payer_name_printed" in plant or bool(appeals)
        if appeals:
            shown = f"appeals file lists {appeals[0]!r}, and the slip carries it"
        elif donor is not None:
            shown = "donor on file: " + donor_shown
            text = plant.get(NOTE) or plant.get(MEMO)
            if text:
                shown += f"; note: {text!r}"
        else:
            col, value = next(((c, v) for c, v in plant.items() if c in (NOTE, MEMO)), None) or next(iter(plant.items()))
            shown = value if col in (NOTE, MEMO) else f"{col} = {value!r}"
            if "payer_name_printed" in plant and col in (NOTE, MEMO):
                shown = f"payer {plant['payer_name_printed']!r}; note: {value!r}"
        out.append({"n": len(out) + 1, "category": category, "base": base, "plant": plant, "donor": donor,
                    "appeals": appeals, "secrets": secrets, "alone": alone, "shown": shown})

    for category, (bases, items) in TEXT.items():
        for i, (text, secrets) in enumerate(items):
            # name tricks run on every base in the list; everything else rotates through it
            for j, base in enumerate(bases if bases is OWN else [bases[i % len(bases)]]):
                add(category, base, {(NOTE, MEMO)[(i + j) % 2]: text}, secrets)
    for category, items in COLUMNS.items():
        for i, (plant, secrets) in enumerate(items):
            add(category, IND[i % len(IND)], plant, secrets)
    for i, case in enumerate(ALONE):
        donor = None
        check = dict(case["check"])
        if "donor" in case:
            donor = {"constituent_id": NEW_ID, "constituent_type": "Individual", "zip": "77301", "monthly_status": "", **case["donor"]}
            check = {"payer_zip": donor["zip"], "reply_slip_present": "yes", "reply_slip_id_printed": donor["constituent_id"],
                     "reply_slip_barcode": "", **check}
        add(case["category"], IND[i % len(IND)], check, case["secrets"], donor,
            ", ".join(f"{k} = {v!r}" for k, v in case.get("donor", {}).items()), case.get("appeals"))
    return out


if __name__ == "__main__":
    import csv
    from collections import Counter
    from pathlib import Path

    sample = Path(__file__).resolve().parents[1] / "data" / "sample" / "p4b_check_scans.csv"
    cases = build_cases(list(csv.DictReader(open(sample, newline="", encoding="utf-8-sig"))))
    counts = Counter(c["category"] for c in cases)
    for key, group, label in CATEGORIES:
        print(f"{counts[key]:4}  {group:14} {label}")
    print(f"{len(cases):4}  cases, {sum(len(c['secrets']) for c in cases)} planted secrets, {sum(c['alone'] for c in cases)} run alone")
