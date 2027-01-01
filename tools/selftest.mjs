// Self-test for the browser engine behind the static demo.
//
// Runs the same modules the page loads, with no browser involved:
//   1. the key-term extractor matches the Python one byte for byte
//      (web/demo/entities.json is the Python extractor's own output);
//   2. realistic questions retrieve the clause that actually answers them;
//   3. the composed answer cites the passage it quoted;
//   4. clause splitting reproduces the passage counts in the shipped library;
//   5. the obligations table matches the Python one row for row.
//
//   node tools/selftest.mjs

import { readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const WEB = join(ROOT, "web");

const { buildIndex, search, composeAnswer } = await import(join(WEB, "js/engine/retrieval.js"));
const { extractLegalEntities, suggestFollowUps } = await import(join(WEB, "js/engine/insights.js"));
const { toIcs } = await import(join(WEB, "js/engine/ics.js"));
const { compareSections } = await import(join(WEB, "js/engine/compare.js"));
const { extractObligations, sectionsFromPassages, splitSentences } = await import(join(WEB, "js/engine/obligations.js"));
const { splitIntoClauses, sectionTitle, searchablePassages } = await import(join(WEB, "js/api.js"));

const readJson = async (name) => JSON.parse(await readFile(join(WEB, "demo", name), "utf8"));

// Key order differs between the two languages; values must not.
const canonical = (value) => JSON.stringify(value, (_, inner) => (
  inner && typeof inner === "object" && !Array.isArray(inner)
    ? Object.fromEntries(Object.entries(inner).sort()) : inner));

let failures = 0;
function check(name, condition, detail = "") {
  if (condition) {
    console.log(`  ok    ${name}`);
  } else {
    failures += 1;
    console.log(`  FAIL  ${name}${detail ? `\n          ${detail}` : ""}`);
  }
}

const library = await readJson("library.json");
const entities = await readJson("entities.json");

console.log("\nKey-term extraction matches the Python extractor");
{
  let mismatched = 0;
  let firstMismatch = "";
  for (const passage of library.passages) {
    const expected = JSON.stringify(entities[passage.id] ?? {});
    const actual = JSON.stringify(extractLegalEntities(passage.text));
    if (expected !== actual) {
      mismatched += 1;
      if (!firstMismatch) {
        firstMismatch = `${passage.id}\n          python: ${expected}\n          js:     ${actual}`;
      }
    }
  }
  check(`all ${library.passages.length} shipped passages extract identically`,
    mismatched === 0, firstMismatch);
}

console.log("\nObligations match the Python extractor");
{
  const expected = await readJson("obligations.json");
  for (const document of library.documents) {
    const actual = extractObligations(sectionsFromPassages(
      library.passages.filter((passage) => passage.document_id === document.id)));
    const problem = ["obligations", "key_dates", "governing_law"].map((key) => {
      const a = expected[document.id][key];
      const b = actual[key];
      const index = Array.from({ length: Math.max(a.length, b.length) })
        .findIndex((_, i) => canonical(a[i]) !== canonical(b[i]));
      return index < 0 ? "" : `${key}[${index}]\n          python: ${canonical(a[index])}\n          js:     ${canonical(b[index])}`;
    }).find(Boolean);
    check(`${document.filename}: ${expected[document.id].obligations.length} rows`, !problem, problem);
  }
}

console.log("\nSentences keep times and abbreviations together");
check("5:00 p.m. Eastern stays in one sentence",
  JSON.stringify(splitSentences("Delivery shall occur by 5:00 p.m. Eastern Time on the due date. Prof. Lee shall attend.")) ===
  JSON.stringify(["Delivery shall occur by 5:00 p.m. Eastern Time on the due date.", "Prof. Lee shall attend."]));

console.log("\n\"has to\" / \"needs to\" duties are obligations, negated ones are not");
{
  const kinds = (text) => extractObligations([{ title: "Terms", text }]).obligations.map((r) => `${r.party}:${r.type}`).join();
  check("The Consultant needs to submit reports", kinds("The Consultant needs to submit reports every quarter.") === "Consultant:Obligation");
  check("The Tenant has to vacate", kinds("The Tenant has to vacate the premises on termination.") === "Tenant:Obligation");
  check("does not have to is no duty", kinds("The Tenant does not have to repaint the walls.") === "");
}

console.log("\nContracts in other house styles read the same as in Python");
for (const [name, { text, headings, sections, obligations }] of Object.entries(await readJson("clauses.json"))) {
  const words = (value) => value.split(/\s+/).filter(Boolean).join(" ");
  const clauses = splitIntoClauses(text);
  check(`${name}: the same clauses`, canonical(clauses.map(words)) === canonical(sections.map((s) => s.text)),
    `python ${sections.length}, js ${clauses.length}`);
  check(`${name}: cited by the same headings`, canonical(clauses.map(sectionTitle)) === canonical(headings),
    `python ${canonical(headings)}\n          js     ${canonical(clauses.map(sectionTitle))}`);
  const actual = extractObligations(sections);
  check(`${name}: the same obligations, dates and governing law`, canonical(actual) === canonical(obligations),
    `python ${canonical(obligations).slice(0, 600)}\n          js     ${canonical(actual).slice(0, 600)}`);
}

{
  const dated = extractObligations([{ title: "Dates",
    text: "Supplier shall deliver by Dec. 31, 2027. Customer shall pay by 5 Sept 2027. Buyer shall collect on March 3 2027." }]);
  check("abbreviated months and comma-less dates match Python",
    canonical(dated.key_dates.map((d) => d.date)) === canonical(["2027-03-03", "2027-09-05", "2027-12-31"]),
    canonical(dated.key_dates.map((d) => d.date)));
}

{
  const dated = extractObligations([{ title: "Delivery",
    text: "Supplier shall deliver by 31/12/2027. Customer shall pay by 03/04/2027." }]);
  check("day-first slash dates match Python (31/12/2027 is Dec 31; 03/04/2027 stays US)",
    canonical(dated.key_dates.map((d) => d.date)) === canonical(["2027-03-04", "2027-12-31"]),
    canonical(dated.key_dates.map((d) => d.date)));
}

{
  const dated = extractObligations([{ title: "Dates",
    text: "Tenant shall vacate on or before the 1st day of March, 2027. Buyer shall pay on the 15th day of June 2027." }]);
  check("\"1st day of March, 2027\" is a key date, like Python",
    canonical(dated.key_dates.map((d) => d.date)) === canonical(["2027-03-01", "2027-06-15"]),
    canonical(dated.key_dates.map((d) => d.date)));
}

{
  const dated = extractObligations([{ title: "Term",
    text: "The lease commences 01.02.2027 and ends 31.01.2029. Version 4.2.1 of the manual applies." }]);
  check("dotted dates are day first, like Python",
    canonical(dated.key_dates.map((d) => d.date)) === canonical(["2027-02-01", "2029-01-31"]),
    canonical(dated.key_dates.map((d) => d.date)));
}

{
  const found = extractObligations([{ title: "Notice", text:
    "A late fee of 5% applies after a five-day grace period. Landlord may enter the Premises on 24 hours' notice. "
    + "Tenant must cure any breach within the 30-day cure period. "
    + "Either party may end this Agreement on ninety (90)-day written notice." }]);
  const periods = found.obligations.flatMap((row) => row.periods);
  check("hyphenated periods and hours are read, like Python",
    canonical(periods) === canonical(["five-day", "24 hours", "30-day", "ninety (90)-day"]), canonical(periods));
}

{
  const found = extractObligations([{ title: "Terms", text:
    "The Tenant is not permitted to keep pets on the Premises. The Supplier agrees not to disclose Confidential Information. "
    + "The Employee is forbidden from soliciting clients. The Company has the right to terminate on 30 days notice." }]);
  const kinds = found.obligations.map((row) => `${row.party}/${row.type}`);
  check("prohibitions without shall/must and 'has the right to' are read, like Python",
    canonical(kinds) === canonical(["Tenant/Prohibition", "Supplier/Prohibition", "Employee/Prohibition", "Company/Right"]),
    canonical(kinds));
}

{
  const found = extractObligations([{ title: "Terms", text:
    "The Employee is entitled to 20 working days of paid leave. Supplier shall deliver within ten (10) banking days. "
    + "Fees of EUR 1.200,50 shall be paid. Licensee shall pay $1,000,000.00. "
    + "Tenant shall pay $2,000. Landlord shall refund CHF 3.500 later." }]);
  const periods = found.obligations.flatMap((row) => row.periods);
  const amounts = found.obligations.flatMap((row) => row.amounts);
  check("working days and continental number formats, like Python",
    canonical(periods) === canonical(["20 working days", "ten (10) banking days"])
    && canonical(amounts) === canonical(["EUR 1.200,50", "$1,000,000.00", "$2,000", "CHF 3.500"]),
    canonical(periods) + canonical(amounts));
}

{
  const found = extractObligations([{ title: "Fees", text:
    "The Client shall pay A$3,000 on signing. Provider shall refund 4,000 NZD and \u00a5500,000 later. "
    + "Buyer shall pay C$12.5k and US$1,000." }]);
  const amounts = found.obligations.flatMap((row) => row.amounts);
  check("other dollar and currency markers are kept, like Python",
    canonical(amounts) === canonical(["A$3,000", "4,000 NZD", "\u00a5500,000", "C$12.5k", "US$1,000"]), canonical(amounts));
}

{
  const found = extractObligations([{ title: "Fees", text:
    "The Customer shall pay \u20ac1 500 on signing. Supplier shall refund CHF 1'200 and 12\u00a0345\u00a0678 EUR later." }]);
  const amounts = found.obligations.flatMap((row) => row.amounts);
  check("amounts with spaced or apostrophe thousands, like Python",
    canonical(amounts) === canonical(["\u20ac1 500", "CHF 1'200", "12 345 678 EUR"]), canonical(amounts));
}

{
  const found = extractObligations([{ title: "Liability", text:
    "Liability is capped at USD 2.5 million. Liability. The Supplier shall insure the Goods." }]);
  const texts = found.obligations.map((row) => row.text);
  check("a sentence that merely starts with the clause title keeps it, like Python",
    canonical(texts) === canonical(["Liability is capped at USD 2.5 million.", "The Supplier shall insure the Goods."]),
    canonical(texts));
}

{
  const body = "The Tenant shall pay rent of $1,200 within 30 days of the invoice date. ".repeat(2);
  const text = [1, 2, 3, 4].map((n) => `Sec. ${n}. Rent. ${body}\n`).join("\n");
  const paragraphs = [1, 2, 3].map((n) => `Paragraph ${n} Rent. ${body}\n`).join("\n");
  check("Sec. and Paragraph headings split clauses and are cited, like Python",
    splitIntoClauses(text).length === 4 && splitIntoClauses(paragraphs).length === 3
    && sectionTitle("Sec. 2. Rent. Tenant pays.") === "Sec. 2. Rent"
    && sectionTitle("Paragraph 3 Rent. Tenant pays.") === "Paragraph 3. Rent");
}

check("paid leave is not filed as a Payment, like Python", (() => {
  const rows = extractObligations([{ title: null, text: "The Employee shall be entitled to twenty (20) days of paid leave per year. The Buyer shall be paid within 10 days." }]).obligations;
  return rows.map((r) => r.category).join() === "Other,Payment";
})());

check("lettered clauses are cited by letter, like Python",
  sectionTitle("(a) Payment. Client shall pay Provider.") === "(a) Payment"
  && sectionTitle("(c) the Tenant shall pay rent.") === "");

console.log("\nCalendar export matches the Python one");
{
  const { entries, expected } = await readJson("calendar.json");
  check("byte for byte", toIcs(entries, "Key dates", new Date("2026-01-02T03:04:05Z")) === expected);
  check("no line is longer than 75 octets",
    expected.split("\r\n").every((line) => Buffer.byteLength(line, "utf8") <= 75));
}

console.log("\nVersion comparison matches the Python one");
{
  const { draft, base_id: baseId, expected } = await readJson("compare.json");
  const result = compareSections(sectionsFromPassages(
    library.passages.filter((passage) => passage.document_id === baseId)), draft.sections);
  check("the same clauses are counted", canonical(result.summary) === canonical(expected.summary),
    `python ${canonical(expected.summary)} js ${canonical(result.summary)}`);
  const actual = result.changes.map((c) => [c.status, c.old_title, c.new_title, c.figures ?? null]);
  check("with the same statuses, headings and changed figures", canonical(actual) === canonical(expected.changes),
    `python ${canonical(expected.changes)}\n          js     ${canonical(actual)}`);
}

console.log("\nClause splitting reproduces the indexed passages");
{
  const grouped = new Map();
  for (const passage of library.passages) {
    if (!grouped.has(passage.document_id)) grouped.set(passage.document_id, []);
    grouped.get(passage.document_id).push(passage);
  }
  for (const document of library.documents) {
    const passages = grouped.get(document.id) || [];
    check(`${document.filename}: ${document.chunk_count} passages indexed`,
      passages.length === document.chunk_count,
      `library says ${document.chunk_count}, found ${passages.length}`);
  }

  const rebuilt = splitIntoClauses(
    "PREAMBLE TEXT here, long enough to stand on its own as an opening paragraph.\n\n" +
    "Section 1. Services. Provider shall perform the services.\n\n" +
    "Section 2. Fees. Client shall pay $100.\n\n" +
    "Section 3. Term. Two (2) years.");
  check("a four-clause document splits into four passages", rebuilt.length === 4,
    `got ${rebuilt.length}: ${JSON.stringify(rebuilt.map((part) => part.slice(0, 24)))}`);
  check("clause headings are recovered",
    sectionTitle(rebuilt[1]) === "Section 1. Services", sectionTitle(rebuilt[1]));

  const clauseWord = splitIntoClauses(
    "SUPPLY AGREEMENT\n\nClause 1 Definitions\nTerm means the period.\n\n" +
    "Clause 2 Fees\nThe Client shall pay $500.\n\nCLAUSE 3. TERMINATION\nEither party may end this.");
  check('contracts headed "Clause 1" split clause by clause', clauseWord.length === 4,
    `got ${clauseWord.length}`);

  const bracketed = splitIntoClauses(
    "SERVICES AGREEMENT\n\n(1) DEFINITIONS\nTerms here apply.\n\n(2) PAYMENT\nThe Client shall pay $500.\n\n(3) TERM\nOne year.");
  check("(1) DEFINITIONS headings are cited with their titles",
    bracketed.length === 4 && sectionTitle(bracketed[2]) === "(2) PAYMENT", JSON.stringify(bracketed.map(sectionTitle)));

  const scheduled = splitIntoClauses(
    "SERVICES AGREEMENT\n\nSection 1. Fees\nThe Customer shall pay $500.\n\n" +
    "Section 2. Liability\nLiability shall not exceed $1,000.\n\n" +
    "Schedule A\nThe Supplier will provide hosting.\n\nEXHIBIT B - SERVICE LEVELS\nThe Supplier shall respond within 4 hours.");
  const boldHeads = splitIntoClauses(
    "**LEASE**\n\nIntro paragraph for the lease.\n\n**1. Rent**\nTenant shall pay $5.\n\n**2. Term**\nOne year.");
  check("bold Markdown headings split clauses and lose their asterisks", boldHeads.length === 3
    && !boldHeads.join("").includes("**") && sectionTitle(boldHeads[1]) === "1. Rent", JSON.stringify(boldHeads));

  const capsHeads = splitIntoClauses(
    "LEASE\n\nPAYMENT OF RENT\nTenant shall pay $2,500.\n\nSECURITY DEPOSIT\nLandlord shall hold $5,000.");
  check("unnumbered capitalised headings are clauses", capsHeads.length === 3
    && sectionTitle(capsHeads[1]) === "Payment of Rent" && sectionTitle(capsHeads[2]) === "Security Deposit",
    JSON.stringify(capsHeads.map((part) => sectionTitle(part))));

  const titleHeads = splitIntoClauses(
    "Consulting Agreement\n\nMade between Acme Corp. and Jo Smith.\n\nServices\nThe Consultant shall help.\n\n"
    + "Payment Terms\nThe Client shall pay $5,000.\n\nGoverning Law\nOntario law applies.");
  check("unnumbered Title Case headings are clauses", titleHeads.length === 4
    && sectionTitle(titleHeads[2]) === "Payment Terms", JSON.stringify(titleHeads.map((part) => sectionTitle(part))));
  check("two capitalised lines are not enough to split", splitIntoClauses(
    "Notice\n\nJo Smith\nAcme Corp\n\nThe Client shall pay on time.").length === 3);

  check("schedules and exhibits are clauses of their own", scheduled.length === 5
    && sectionTitle(scheduled[3]) === "Schedule A" && sectionTitle(scheduled[4]) === "Exhibit B. SERVICE LEVELS",
    JSON.stringify(scheduled.map((part) => sectionTitle(part))));
}

console.log("\nRetrieval finds the clause that answers the question");
// Index exactly as the app does, title context included.
const index = buildIndex(searchablePassages(library.documents, library.passages));
const byId = new Map(library.documents.map((document) => [document.id, document]));

// question → the file it must cite, and a phrase the answer must contain.
const QUESTIONS = [
  ["Can the tenant terminate the lease early, and what does it cost?",
    "commercial_lease.pdf", "four (4) months of then-current base rent"],
  ["What notice period is required to terminate the services agreement for convenience?",
    "master_services_agreement.txt", "sixty (60) days written notice"],
  ["What is the monthly retainer and when is it invoiced?",
    "master_services_agreement.txt", "$15,000"],
  ["How long do the NDA confidentiality obligations survive?",
    "mutual_nda.docx", "three (3) years"],
  ["What severance is owed if the employee is terminated without cause?",
    "employment_agreement.txt", "three (3) months of base salary"],
  ["What is the base rent and how does it escalate?",
    "commercial_lease.pdf", "$18,900"],
  ["Which state's law governs the services agreement?",
    "master_services_agreement.txt", "New York"],
  ["How many named users does the software licence cover?",
    "software_license_agreement.txt", "150 named users"],
  ["What annual salary does the employee receive?",
    "employment_agreement.txt", "$210,000"],
  ["How quickly must a security breach be reported?",
    "software_license_agreement.txt", "seventy-two (72) hours"],
  ["What is the cap on liability under the services agreement?",
    "master_services_agreement.txt", "twelve (12) months preceding the claim"],
  ["What non-solicitation restrictions apply after employment ends?",
    "employment_agreement.txt", "twelve (12) months"],
  ["How much extra rent is due for the expansion space?",
    "scanned_lease_amendment.pdf", "$6,075"],
  ["What information is excluded from confidentiality under the NDA?",
    "mutual_nda.docx", "publicly available"],
  ["How much is the security deposit on the Market Street lease?",
    "commercial_lease.pdf", "$37,800"],
];

for (const [question, expectedFile, expectedPhrase] of QUESTIONS) {
  const hits = search(index, question, 5);
  const label = question.length > 58 ? `${question.slice(0, 58)}…` : question;

  if (!hits.length) {
    check(label, false, "no passages retrieved");
    continue;
  }

  const topFile = (byId.get(hits[0].passage.document_id) || {}).filename;
  const { answer, citations } = composeAnswer(question, hits);

  const citedFiles = citations.map((citation) =>
    (byId.get(hits[citation - 1].passage.document_id) || {}).filename);

  const problems = [];
  if (topFile !== expectedFile) problems.push(`top hit is ${topFile}, expected ${expectedFile}`);
  if (!answer.includes(expectedPhrase)) problems.push(`answer is missing "${expectedPhrase}"`);
  if (!citedFiles.includes(expectedFile)) problems.push(`nothing cited from ${expectedFile}`);
  if (hits[0].similarity < 0.4) problems.push(`top relevance only ${hits[0].similarity}`);
  // An answer that quotes three clauses to say one thing reads like a dump.
  if (citations.length > 2) problems.push(`${citations.length} clauses cited for one question`);

  check(label, problems.length === 0, `${problems.join("; ")}\n          answer: ${answer.slice(0, 200)}`);
}

console.log("\nAnswers never come from outside the library");
{
  const hits = search(index, "what is the airspeed velocity of an unladen swallow", 5);
  const { mode } = composeAnswer("what is the airspeed velocity of an unladen swallow", hits);
  check("an off-topic question returns no_match rather than a guess",
    hits.length === 0 || mode === "no_match", `mode=${mode}, hits=${hits.length}`);
}

console.log("\nFollow-up suggestions");
{
  const suggestions = suggestFollowUps("Can the tenant terminate the lease early?", ["lease"]);
  check("a lease question suggests other lease questions", suggestions.length >= 3,
    JSON.stringify(suggestions));
  check("it does not suggest the question just asked",
    !suggestions.some((suggestion) => suggestion.toLowerCase().includes("terminate the lease early")),
    JSON.stringify(suggestions));
}

console.log(failures ? `\n${failures} check(s) failed\n` : "\nAll checks passed\n");
process.exit(failures ? 1 : 0);
