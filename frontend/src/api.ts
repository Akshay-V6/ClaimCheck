import type { Check, CheckSummary, Review, Sensitivity, Sentence, Status } from "./types";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, init);
  } catch {
    throw new Error("The ClaimCheck server did not respond. Check that it is running.");
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = body?.detail;
    throw new Error(typeof detail === "string" ? detail : `The server returned an error (${response.status}).`);
  }
  return response.status === 204 ? (undefined as T) : response.json();
}

export const getStatus = () => request<Status>("/status");
export const listChecks = () => request<CheckSummary[]>("/checks");
export const getCheck = (id: string) => request<Check>(`/checks/${id}`);
export const deleteCheck = (id: string) => request<void>(`/checks/${id}`, { method: "DELETE" });

export function createCheck(report: string | File, sources: File[], sensitivity: Sensitivity): Promise<Check> {
  const form = new FormData();
  if (typeof report === "string") form.set("report", report);
  else form.set("report_file", report);
  for (const source of sources) form.append("sources", source);
  form.set("sensitivity", sensitivity);
  return request<Check>("/checks", { method: "POST", body: form });
}

export const setReview = (checkId: string, sentenceId: number, review: Review) =>
  request<Sentence>(`/checks/${checkId}/sentences/${sentenceId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ review }),
  });

/** Ask the local model about every flagged sentence, reporting each answer as it arrives. */
export async function askJudge(checkId: string, onSentence: (s: Sentence) => void, signal: AbortSignal) {
  const response = await fetch(`/api/checks/${checkId}/judge`, { method: "POST", signal });
  if (!response.ok || !response.body) throw new Error("The second opinion could not be started.");
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    buffer += value ?? "";
    const lines = buffer.split("\n");
    buffer = lines.pop() ?? "";
    for (const line of lines.filter(Boolean)) {
      const message = JSON.parse(line);
      if (message.error) throw new Error(message.error);
      onSentence(message.sentence);
    }
    if (done) return;
  }
}
