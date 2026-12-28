export type Verdict = "supported" | "contradicted" | "unverifiable" | "not_a_claim";
export type Sensitivity = "thorough" | "balanced" | "strict";
export type Review = "confirmed" | "dismissed" | null;

export interface Finding {
  kind: string;
  message: string;
  start: number | null;
  end: number | null;
}

export interface Evidence {
  source: string;
  locator: string;
  text: string;
  coverage: number;
  matches: [number, number][];
}

export interface Opinion {
  verdict: Exclude<Verdict, "not_a_claim">;
  quote: string;
  reason: string;
  accepted: boolean;
  problem?: "missing" | "short" | "invented" | "unreadable" | null;
}

export interface Sentence {
  id: number;
  start: number;
  end: number;
  text: string;
  verdict: Verdict;
  risk: number;
  findings: Finding[];
  evidence: Evidence[];
  opinion: Opinion | null;
  review: Review;
}

export interface Check {
  id: string;
  title: string;
  created_at: string;
  sensitivity: Sensitivity;
  report: string;
  sources: string[];
  sentences: Sentence[];
}

export interface CheckSummary {
  id: string;
  title: string;
  created_at: string;
  sources: string[];
  counts: Partial<Record<Verdict, number>>;
}

export interface Status {
  version: string;
  judge: { available: boolean; model: string };
}
