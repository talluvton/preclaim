/**
 * How a draft's text becomes the form's numbered items, for the preview and the Markdown
 * export. The PDF uses the same rules (backend/services/pdf_service.py: numbered_items,
 * list_items), and backend/tests/numbering_cases.json is checked against both, so the
 * preview, the Markdown and the PDF number every draft alike.
 */

// Numbering the user typed: "3." or "3)" and a space at the start of a line. A date
// ("5.11.2026"), an amount ("3,200") or a year ("2026.") never matches.
const TYPED_NUMBER = /^([0-9]{1,3})[.)]\s+/;

function typedNumber(line: string): number | null {
  const match = TYPED_NUMBER.exec(line.trimStart());
  return match ? Number(match[1]) : null;
}

/** A paragraph whose first line starts with a typed number is split before each line that
 * starts with the next number (3., then 4., ...). Other line breaks stay. */
function splitNumbered(paragraph: string): string[] {
  const lines = paragraph.split("\n");
  let number = typedNumber(lines[0]);
  if (number === null) return [paragraph];
  const items = [[lines[0]]];
  for (const line of lines.slice(1)) {
    if (typedNumber(line) === number + 1) {
      number += 1;
      items.push([line]);
    } else {
      items[items.length - 1].push(line);
    }
  }
  return items.map((item) => item.join("\n").trim());
}

/** The item without a typed number that repeats the number the list gives it. */
function withoutTypedNumber(item: string, ...numbers: number[]): string {
  const match = TYPED_NUMBER.exec(item);
  const rest = match ? item.slice(match[0].length).trim() : "";
  return match && numbers.includes(Number(match[1])) && rest ? rest : item;
}

/** The numbered items of a narrative section whose first item is number `start`:
 * paragraphs separated by a blank line, and lines the user numbered consecutively. A typed
 * number equal to the item's number in the claim or in its section is dropped. */
export function numberedItems(text: string, start = 1): string[] {
  const items = text
    .split(/\n\s*\n/)
    .map((p) => p.trim())
    .filter(Boolean)
    .flatMap(splitNumbered);
  return items.map((item, i) => withoutTypedNumber(item, start + i, i + 1));
}

/** One item per line (documents, witnesses), without a typed number equal to its own. */
export function listItems(text: string): string[] {
  return text
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean)
    .map((line, i) => withoutTypedNumber(line, i + 1));
}
