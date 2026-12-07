// The preview and Markdown numbering against the cases the PDF is tested with
// (backend/tests/numbering_cases.json). Run with `npm test` (Node 22+, no dependencies).
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { listItems, numberedItems } from "./numberedItems.ts";

const cases = JSON.parse(
  readFileSync(new URL("../../../backend/tests/numbering_cases.json", import.meta.url), "utf8"),
);

for (const c of cases.reasons) {
  test(`reasons: ${c.name}`, () => {
    // As in claimOutline.ts: the sections are numbered on, facts, then grounds, then relief.
    const items = [];
    for (const key of ["factual_background", "cause_of_action", "requested_relief"]) {
      items.push(...numberedItems(c[key], items.length + 1));
    }
    assert.deepEqual(items, c.expected);
  });
}

for (const c of cases.lists) {
  test(`lists: ${c.name}`, () => {
    assert.deepEqual(listItems(c.text), c.expected);
  });
}
