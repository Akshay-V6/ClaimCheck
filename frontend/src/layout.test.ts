import { describe, expect, it } from "vitest";
import { layoutReport, mainReason, markRanges } from "./layout";
import type { Sentence } from "./types";

const sentence = (report: string, text: string, extra: Partial<Sentence> = {}): Sentence => ({
  id: 0,
  start: report.indexOf(text),
  end: report.indexOf(text) + text.length,
  text,
  verdict: "supported",
  risk: 0,
  findings: [],
  evidence: [],
  opinion: null,
  review: null,
  ...extra,
});

describe("layoutReport", () => {
  it("keeps every character except Markdown markers", () => {
    const report = "# Title\n\nOne here. Two here.\n- A bullet";
    const parts = ["Title", "One here.", "Two here.", "A bullet"].map((t) => sentence(report, t));
    const blocks = layoutReport(report, parts);
    expect(blocks.map((b) => b.kind)).toEqual(["heading", "text", "bullet"]);
    expect(blocks.map((b) => b.pieces.map((p) => p.text).join(""))).toEqual(["Title", "One here. Two here.", "A bullet"]);
    expect(blocks[1]!.sentences).toHaveLength(2);
  });
});

describe("markRanges", () => {
  it("merges overlaps and keeps the full text", () => {
    const parts = markRanges("abcdefgh", [[4, 6], [1, 3], [2, 5]]);
    expect(parts.map((p) => p.text).join("")).toBe("abcdefgh");
    expect(parts.filter((p) => p.marked).map((p) => p.text).join("")).toBe("bcdef");
  });
});

describe("mainReason", () => {
  it("prefers a proven problem over missing words", () => {
    const finding = (kind: string, message: string) => ({ kind, message, start: null, end: null });
    const s = sentence("x", "x", { findings: [finding("words_missing", "words"), finding("number_conflict", "number")] });
    expect(mainReason(s)).toBe("number");
  });
});
