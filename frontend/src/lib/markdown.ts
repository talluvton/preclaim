import { claimOutline } from "@/lib/claimOutline";
import { DOCUMENT_TITLE, type ClaimDraft } from "@/types/documents";

/** The statement of claim as Markdown, in the form's order, warning labels first. */
export function toMarkdown(claim: ClaimDraft, claimAmount: string | null, labels: string[]): string {
  // Single line breaks would be merged by Markdown renderers; keep them as hard breaks.
  const keepLines = (text: string) => text.trim().replace(/([^\n])\n(?!\n)/g, "$1  \n");

  const parts: string[] = [];
  if (labels.length > 0) parts.push(labels.map((label) => `> **${label}**`).join("\n>\n"));
  parts.push(
    DOCUMENT_TITLE.split("\n")
      .map((line) => `# ${line}`)
      .join("\n"),
  );
  for (const section of claimOutline(claim, claimAmount)) {
    const body: string[] = [];
    for (const [label, value] of section.rows ?? []) body.push(`- **${label}:** ${keepLines(value)}`);
    const items = section.items ?? [];
    items.forEach((item, i) => body.push(`${(section.start ?? 1) + i}. ${keepLines(item)}`));
    if (section.items && items.length === 0 && section.empty) body.push(section.empty);
    parts.push(`## ${section.title}\n\n${body.join("\n")}`);
  }
  return parts.join("\n\n") + "\n";
}

/** Download a file (text gets a BOM so that Windows editors detect Hebrew correctly). */
export function downloadText(text: string, filename: string, type: string): void {
  downloadBlob(new Blob(["﻿", text], { type: `${type};charset=utf-8` }), filename);
}

export function downloadBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
