import type { Sentence } from "./types";

export interface Piece {
  text: string;
  sentence?: Sentence;
}

export interface Block {
  kind: "heading" | "bullet" | "text";
  pieces: Piece[];
  sentences: Sentence[];
}

/** Split a report into paragraphs while keeping each sentence tied to its place in the text. */
export function layoutReport(report: string, sentences: Sentence[]): Block[] {
  const blocks: Block[] = [];
  let offset = 0;
  for (const line of report.split("\n")) {
    const lineStart = offset;
    const lineEnd = offset + line.length;
    offset = lineEnd + 1;
    if (!line.trim()) continue;
    const marker = /^\s*(#{1,6}|[-*•–])\s+/.exec(line);
    const inside = sentences.filter((s) => s.start >= lineStart && s.end <= lineEnd);
    const pieces: Piece[] = [];
    let cursor = lineStart + (marker?.[0].length ?? 0);
    for (const sentence of inside) {
      if (sentence.start > cursor) pieces.push({ text: report.slice(cursor, sentence.start) });
      pieces.push({ text: report.slice(sentence.start, sentence.end), sentence });
      cursor = sentence.end;
    }
    if (cursor < lineEnd) pieces.push({ text: report.slice(cursor, lineEnd) });
    const kind = !marker ? "text" : marker[1]!.startsWith("#") ? "heading" : "bullet";
    blocks.push({ kind, pieces, sentences: inside });
  }
  return blocks;
}

/** Cut text at the given ranges. Overlapping ranges are merged. */
export function markRanges(text: string, ranges: [number, number][]): { text: string; marked: boolean }[] {
  const parts: { text: string; marked: boolean }[] = [];
  let cursor = 0;
  for (const [start, end] of [...ranges].sort((a, b) => a[0] - b[0])) {
    const from = Math.max(start, cursor);
    if (end <= from) continue;
    if (from > cursor) parts.push({ text: text.slice(cursor, from), marked: false });
    parts.push({ text: text.slice(from, end), marked: true });
    cursor = end;
  }
  if (cursor < text.length) parts.push({ text: text.slice(cursor), marked: false });
  return parts;
}

/** Findings the server used as proof of a problem, as opposed to helpful context. */
const PROBLEMS = new Set(["number_conflict", "number_missing", "name_missing", "opposite", "negation", "direction"]);

export function problemRanges(sentence: Sentence): [number, number][] {
  return sentence.findings.flatMap((f) =>
    PROBLEMS.has(f.kind) && f.start !== null && f.end !== null ? [[f.start, f.end] as [number, number]] : [],
  );
}

export const isFlagged = (s: Sentence) => s.verdict === "contradicted" || s.verdict === "unverifiable";
export const needsAttention = (s: Sentence) => isFlagged(s) && s.review !== "dismissed";

export function mainReason(sentence: Sentence): string {
  const problem = sentence.findings.find((f) => PROBLEMS.has(f.kind)) ?? sentence.findings.find((f) => f.kind !== "derived");
  return problem?.message ?? "The sources give this wording little support.";
}
