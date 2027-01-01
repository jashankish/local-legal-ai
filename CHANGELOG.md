# Changelog

## December 2026

### Before you update
- **Back up first.** `python scripts/backup.py create` (new in this release)
  copies everything under `data/`.
- **Upload again** the documents affected by the extraction fixes: Word files
  (tables, numbered clauses and tracked insertions were lost), multi-page PDFs
  with running headers or footers, and contracts headed `ARTICLE I` / `1.1`.
  Uploading the same file replaces the earlier copy for documents uploaded from
  now on; for older ones the upload message names the likely earlier copy, which
  you then delete.
- **Check `.env`.** `CHROMADB_COLLECTION` and `JWT_ALGORITHM` were ignored and now
  take effect. Leave `CHROMADB_COLLECTION=legal_documents` unless you meant to
  use another library. `SUPPORTED_FILE_TYPES` is gone (it never did anything).
- The database upgrades itself on start-up.

### Added
- Client matters: file documents, ask within a matter, matter workspace, inbox
  folders per matter.
- Obligations and key dates, with CSV and calendar (`.ics`) export.
- Version comparison: clause-by-clause redline with changed figures.
- Answer feedback, with an admin review of unhelpful answers.
- Backup, verify and restore (`scripts/backup.py`); optional analytics retention
  (`ANALYTICS_RETENTION_DAYS`).

### Security
- Document and model text can no longer make the app load outside addresses
  (images or links written in Markdown).
- CSV exports can't carry spreadsheet formulas from document text. The same now holds for the download
  icon on the app's tables (obligations, key dates, documents, matters, audit), which saved whatever was shown:
  cells that start with `=`, `+`, `-` or `@` are shown, and saved, with a leading apostrophe.

### Fixed
- Contracts whose clauses are headed "(1) DEFINITIONS", "(2) PAYMENT" were split into passages but the headings
  were lost, so answers could not cite the clause by name. They are now cited as "(2) PAYMENT", in the
  app and the web demo. Upload affected documents again to refresh citations.
- Dates written "on or before the 1st day of March, 2027" (or "15th day of June 2027") were not read: the
  duty had no deadline and the date never reached key dates, the calendar export or version comparison. They
  are now read, in the app and the web demo. Upload affected documents again to refresh obligations.
- Obligations: duties worded "The Consultant needs to submit reports", "The Tenant has to vacate" or "have to" were
  ignored unless they carried a figure or date, and even then typed as plain terms. They now count as obligations
  ("does not have to" does not), in the app and the web demo. Upload affected documents again to refresh obligations.
- Obligations: "The Employee shall be entitled to twenty (20) days of paid leave per year" was listed as a
  Payment because it contains "paid". "Paid leave", "paid vacation", "paid time off", "paid holidays" and paid
  sick, parental, maternity or paternity leave no longer count as payments (the row is filed under Other unless
  the sentence names another topic). Same in the web demo. Upload affected documents again to refresh obligations.
- Obligations: a prohibition whose own words name no topic ("Licensee shall not, at any time, reverse engineer
  the Software") took the category of the clause heading, so under "Payment" it was listed as a Payment item.
  It is now a Restriction, in the app and the web demo. Upload affected documents again to refresh obligations.
- Word files: text inside text boxes (a callout, a form field, a payment term set in a side box) was dropped,
  so questions, obligations and comparison never saw it. Each text box is now read once (not twice, as Word
  also stores a fallback copy), as its own paragraph straight after the paragraph it is anchored to. Upload
  affected Word files again.
- Obligations were filed under the wrong category when the clause heading named another topic: every sentence
  under "Term and Termination" became Termination, so "Each party agrees to keep Confidential Information secret
  for five (5) years after termination" and "Provider shall not subcontract without consent" were listed as
  Termination. A sentence is now categorised by its own words (Confidentiality, Liability and Termination in
  that order of priority), and the heading is used only when the sentence names nothing; "subcontract" counts as
  a Restriction. Same in the web demo. Upload affected documents again to refresh their obligations.
- Obligations: a sentence such as "Delivery shall occur by 5:00 p.m. Eastern Time on the due date." was cut
  after "p.m.", so the obligation lost its deadline text and the rest became a stray fragment. "p.m.", "a.m.",
  "U.K.", "L.L.C.", "L.P.", "Prof.", "Jr.", "Sr.", "Messrs." and "Ave." no longer end a sentence, in the app and
  the web demo.
- Contracts whose clauses are headed "Sec. 3." / "SEC. 3" or "Paragraph 4" were not split clause by clause:
  the whole document became one passage, with no section cited in answers, obligations or comparison. These
  headings now split and are cited as "Sec. 3. Rent" / "Paragraph 4. Rent", in the app and the web demo. A
  wrapped cross-reference such as "Sec. 4 of the Code" is still not a heading. Upload affected documents again.
- Rates written "2 per cent" / "2 per-cent" or in words ("five percent", "five (5) per cent") were not read as
  rates: "The fee is 2 per cent of revenue." dropped out of obligations and version comparison missed changes
  from "2 per cent" to "3 per cent". They are now read, in the app and the web demo; "three percent (3%)" is
  still one figure. Upload affected documents again to refresh their obligations.
- Duties worded "is to" / "are to" ("The Licensee is to pay royalties quarterly", "The Sellers are to
  deliver the Goods within 10 days") were missing from obligations unless they happened to carry a
  figure, and then were not typed as duties. They are now read as obligations with their party, in the app
  and the web demo; "is to be construed/deemed/governed" and "is to the benefit" are left alone. Upload
  affected documents again to refresh their obligations.
- Contracts whose headings are plain Title Case lines ("Payment Terms" alone on a line, body on the next, as
  Word's Heading styles export) were not split clause by clause: the whole document became one passage,
  with no section cited in answers, obligations or comparison. Three or more such headings now split the
  contract, cited as "Payment Terms", in the app and the web demo. Fewer than three are ignored, so a stray
  name or address line is not mistaken for a heading. Upload affected documents again to refresh.
- Contracts with **bold** Markdown headings ("**1. Duties**") or unnumbered headings in capitals ("PAYMENT OF
  RENT" on its own line, body on the next) were not split clause by clause: whole documents became one
  passage, clauses were cited with no heading, and the asterisks leaked into obligations text. Both styles
  now split into clauses cited as "1. Duties" / "Payment of Rent", in the app and the web demo. A capitalised
  line followed by a blank line is still treated as a title page. Upload affected documents again.
- Prohibitions and rights not worded with "shall" or "must" were missing from obligations: "The Tenant is not
  permitted to keep pets", "The Employee is prohibited from / forbidden from soliciting clients", "The Supplier
  agrees not to disclose..." and "The Seller undertakes not to sell..." were dropped entirely, and "has the right
  to" / "is permitted to" were not read as rights. They now appear, with their party, in the app and the web
  demo. Upload affected documents again to refresh their obligations.
- Amounts in other dollars and currencies lost their marker: "A$3,000" (Australian) showed as "$3,000",
  and "4,000 NZD", "¥500,000" or "₹2,00,000" were not read at all. "A$", "C$", "US$", "NZ$", "HK$", "S$",
  ¥, ₹ and the common ISO codes (NZD, JPY, CNY, INR, SGD, HKD, SEK, NOK, DKK, ZAR, AED) are now read in
  full, in the app and the web demo. Upload affected documents again to refresh their obligations.
- A sentence that merely began with its clause's title ("Liability is capped at USD 2.5 million." under
  "Liability") lost that word in obligations and version comparison, showing "is capped at...". The
  title is now removed only when it is a real heading. Upload affected documents again to refresh.
- Amounts with spaces or apostrophes between thousands ("€1 500", "CHF 1'200", "12 345 678 EUR") were
  cut at the first group, so "€1 500" showed as "€1" in obligations, key figures and version
  comparison. They are read in full now, in the app and the web demo. Upload affected documents
  again to refresh their obligations.
- Periods counted in "working days", "banking days", "consecutive days" and the like ("20 working
  days of leave") were missed, and amounts written with continental separators ("EUR 1.200,50",
  "CHF 3.500") were cut short at the first point, reading €1,200.50 as "EUR 1.200". Both are read in
  full now, in obligations, key figures and version comparison, in the app and the web demo. Upload
  affected documents again to refresh their obligations.
- Periods written with a hyphen ("30-day cure period", "five-day grace period", "ninety (90)-day
  notice") and notice given in hours ("24 hours' notice") were missed by obligations, key
  figures and version comparison. They are read now, in the app and the web demo. Upload
  affected documents again to refresh their obligations.
- Periods of "sixteen", "seventeen" and "nineteen" days/weeks/months/years were not recognised, and
  amounts written after the figure ("5,000 dollars", "2.5 million euros", "750 GBP") were missed by
  obligations, comparison and key terms. Both now read, in the app and the web demo.
- Schedules, exhibits, annexes and appendices ("Schedule A", "EXHIBIT B - SERVICE LEVELS") were
  folded into the clause above them, so their obligations and dates were cited under the wrong
  section. They are now clauses of their own, in the app and the web demo. Upload affected
  documents again to refresh.
- Dates written with dots ("01.02.2027", "31.12.2027") were missing from key dates, the
  calendar export and version comparison. They are read day first, in the app and the web
  demo. Contracts whose clauses are lettered with a title ("(a) Payment.") are now cited by
  that heading instead of showing no section. Upload affected documents again to refresh.
- Dates written with an abbreviated month ("Dec. 31, 2027", "5 Sept 2027") or without the
  comma ("March 3 2027") were missing from key dates, the calendar export and version
  comparison. They are read now, in the app and the web demo. Upload affected documents
  again to refresh their key dates.
- Amounts with decimals were cut short: "$1.5 million" was read as "$1", "£1.2m" as "£1" and
  "$2.5M" as "$2" in obligations, key figures and version comparison. Decimals and the
  `m`, `mm`, `bn`, `k` abbreviations are now kept. Dates written "March 3rd, 2027" or
  "3rd of June, 2027" are now key dates, and "is obliged to" counts as a duty. Upload
  affected documents again to refresh their obligations.
- Dates written day first with slashes ("31/12/2027") were missing from key dates and the
  calendar export; they are now read when the day cannot be a month. "03/04/2027" is still
  read the US way. Upload affected documents again to refresh their key dates.
- Contracts whose clauses are headed `Clause 1 Definitions` / `CLAUSE 3. TERMINATION` are read
  clause by clause and cited by heading, in the app and the web demo (they used to load as
  one block). Upload such documents again.
- The web demo now reads `1. SERVICES` / `1.1` contracts clause by clause, as the product does.
- Questions find clauses the embedding model missed: keyword ranking is now
  combined with vector search.
- Word files no longer lose tables, list numbers or tracked insertions.
- Word files: text in page headers and footers and in footnotes and endnotes is now read
  (headers first, notes at the end, labelled "Footnote 1:"). Upload such files again.
- Running headers and page numbers no longer appear inside clauses.
- `ARTICLE` / `4.1` contracts are read clause by clause; cross-references that
  wrap onto a new line no longer start a false clause.
- Obligations recognise a contract's own party names, more currencies, written
  periods ("sixty days") and more date formats.
- Contracts numbered `1) Term`, `§ 2 Payment`, `II. FEES`, `Article One` or with Markdown
  `## 3. Fees` headings are read clause by clause and cited by heading (they used to
  load as one block). Upload such documents again.
- Contracts with a plain heading line (`3. LIABILITY`) above dotted sub-clauses (`1.1`, `2.1`)
  no longer fold that heading into the clause before it; the last heading, with no sub-clauses,
  now starts its own clause and is cited by name. Upload such documents again.
- Re-uploading a file no longer creates a duplicate.
- Sign-in lockouts survive a restart, and an admin password reset lifts them.
- OCR and database settings in `.env` are honoured.
