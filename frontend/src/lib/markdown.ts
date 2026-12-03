import { DOCUMENT_TITLE, SECTIONS, type ClaimDraft } from "@/types/documents";

/** The statement of claim as Markdown: the six sections in order, warning labels first. */
export function toMarkdown(claim: ClaimDraft, labels: string[]): string {
  // Single line breaks would be merged by Markdown renderers; keep them as hard breaks.
  const keepLines = (text: string) => text.trim().replace(/([^\n])\n(?!\n)/g, "$1  \n");

  const parts: string[] = [];
  if (labels.length > 0) parts.push(labels.map((label) => `> **${label}**`).join("\n>\n"));
  parts.push(
    DOCUMENT_TITLE.split("\n")
      .map((line) => `# ${line}`)
      .join("\n"),
  );
  for (const { key, title } of SECTIONS.slice(1)) {
    parts.push(`## ${title}\n\n${keepLines(claim[key])}`);
  }
  return parts.join("\n\n") + "\n";
}

/** Download text as a UTF-8 file (with BOM so that Windows editors detect Hebrew correctly). */
export function downloadText(text: string, filename: string, type: string): void {
  const url = URL.createObjectURL(new Blob(["﻿", text], { type: `${type};charset=utf-8` }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
