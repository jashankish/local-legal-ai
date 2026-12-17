// Clause-by-clause comparison of two versions: a port of rag/compare.py.
//
// The product diffs with Python's difflib; this uses a longest common
// subsequence, which gives the same clause statuses and figure changes (held to
// that by tools/selftest.mjs) though word-level runs may split differently.

import { DATE, DURATION, MONEY, PERCENT } from "./insights.js";
import { values, withoutHeading } from "./obligations.js";

const SIMILAR = 0.5;

const headingName = (title) => (title ? title.trim().toLowerCase()
  .replace(/^(?:(?:section|article|chapter|part|clause)\s+)?[\divxl.]+\.?\s*/, "") : "");

function prepare(sections) {
  return sections.map((section) => {
    const text = withoutHeading(section.text, section.title).replace(/\s+/g, " ").trim();
    const words = text.split(" ").filter(Boolean);
    const counts = new Map();
    for (const word of words) counts.set(word, (counts.get(word) || 0) + 1);
    return { title: section.title || null, name: headingName(section.title), text, words, counts, joined: words.join(" ") };
  });
}

/** Words the two have in common, ignoring order: an upper bound on what a diff can keep. */
function sharedWords(a, b) {
  const [small, large] = a.counts.size <= b.counts.size ? [a, b] : [b, a];
  let shared = 0;
  for (const [word, count] of small.counts) shared += Math.min(count, large.counts.get(word) || 0);
  return shared;
}

/** Word-level operations turning `before` into `after`, plus the number of words kept. */
function diff(before, after) {
  const n = before.length;
  const m = after.length;
  const lengths = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));
  for (let i = n - 1; i >= 0; i -= 1) {
    for (let j = m - 1; j >= 0; j -= 1) {
      lengths[i][j] = before[i] === after[j] ? lengths[i + 1][j + 1] + 1
        : Math.max(lengths[i + 1][j], lengths[i][j + 1]);
    }
  }
  const runs = [];
  let removed = [];
  let added = [];
  const push = (op, word) => {
    const last = runs[runs.length - 1];
    if (last && last.op === op) last.text += ` ${word}`;
    else runs.push({ op, text: word });
  };
  const flush = () => {
    removed.forEach((word) => push("removed", word));
    added.forEach((word) => push("added", word));
    removed = [];
    added = [];
  };
  let i = 0;
  let j = 0;
  while (i < n || j < m) {
    if (i < n && j < m && before[i] === after[j]) {
      flush();
      push("same", before[i]);
      i += 1;
      j += 1;
    } else if (j >= m || (i < n && lengths[i + 1][j] >= lengths[i][j + 1])) {
      removed.push(before[i]);
      i += 1;
    } else {
      added.push(after[j]);
      j += 1;
    }
  }
  flush();
  return { runs, kept: lengths[0][0] };
}

function align(oldOnes, newOnes) {
  const candidates = [];
  oldOnes.forEach((before, i) => {
    newOnes.forEach((after, j) => {
      const sameName = Boolean(before.name) && before.name === after.name;
      const total = before.words.length + after.words.length;
      const toRatio = (kept) => (total ? (2 * kept) / total : 1);
      // Most pairs share too few words to be versions of each other: no need to diff them.
      if (!sameName && toRatio(sharedWords(before, after)) < SIMILAR) return;
      const ratio = before.joined === after.joined ? 1 : toRatio(diff(before.words, after.words).kept);
      if (sameName || ratio >= SIMILAR) candidates.push([sameName + ratio, -Math.abs(i - j), i, j]);
    });
  });
  candidates.sort((a, b) => b[0] - a[0] || b[1] - a[1] || b[2] - a[2] || b[3] - a[3]);
  const pairs = new Map();
  const used = new Set();
  for (const [, , i, j] of candidates) {
    if (!used.has(i) && !pairs.has(j)) {
      pairs.set(j, i);
      used.add(i);
    }
  }
  return pairs;
}

function figureChanges(before, after) {
  const figures = (text) => [MONEY, PERCENT, DURATION, DATE].flatMap((pattern) => values(pattern, text));
  const [was, now] = [figures(before), figures(after)];
  return { removed: was.filter((v) => !now.includes(v)), added: now.filter((v) => !was.includes(v)) };
}

export function compareSections(oldSections, newSections) {
  const oldOnes = prepare(oldSections);
  const newOnes = prepare(newSections);
  const pairs = align(oldOnes, newOnes);
  const matched = new Set(pairs.values());

  const entry = (status, before, after) => {
    const record = {
      status,
      old_title: before?.title ?? null,
      new_title: after?.title ?? null,
      old_text: before?.text ?? "",
      new_text: after?.text ?? "",
    };
    if (status === "changed") {
      record.segments = diff(before.words, after.words).runs;
      record.figures = figureChanges(record.old_text, record.new_text);
    }
    return record;
  };

  const changes = [];
  const removed = oldOnes.map((_, i) => i).filter((i) => !matched.has(i));
  newOnes.forEach((after, j) => {
    const i = pairs.get(j);
    if (i === undefined) {
      changes.push(entry("added", null, after));
      return;
    }
    while (removed.length && removed[0] < i) changes.push(entry("removed", oldOnes[removed.shift()], null));
    const same = oldOnes[i].words.join(" ") === after.words.join(" ");
    changes.push(entry(same ? "unchanged" : "changed", oldOnes[i], after));
  });
  removed.forEach((i) => changes.push(entry("removed", oldOnes[i], null)));

  const summary = Object.fromEntries(["changed", "added", "removed", "unchanged"]
    .map((status) => [status, changes.filter((c) => c.status === status).length]));
  return { summary, changes };
}
