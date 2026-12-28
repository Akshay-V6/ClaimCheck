import { type KeyboardEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { askJudge, setReview } from "./api";
import { EvidencePanel } from "./EvidencePanel";
import { isFlagged, layoutReport, mainReason, markRanges, needsAttention, problemRanges } from "./layout";
import type { Check, Review, Sentence, Status } from "./types";

export function CheckView({ initial, status }: { initial: Check; status: Status | null }) {
  const [sentences, setSentences] = useState(initial.sentences);
  const [selectedId, setSelectedId] = useState<number | null>(() => initial.sentences.find(needsAttention)?.id ?? null);
  const [judging, setJudging] = useState(false);
  const [asked, setAsked] = useState(0);
  const [error, setError] = useState("");
  const page = useRef<HTMLElement>(null);
  const abort = useRef<AbortController | null>(null);

  const blocks = useMemo(() => layoutReport(initial.report, sentences), [initial.report, sentences]);
  const claims = sentences.filter((s) => s.verdict !== "not_a_claim");
  const flagged = sentences.filter(isFlagged);
  const open = flagged.filter(needsAttention);
  const selected = sentences.find((s) => s.id === selectedId) ?? null;

  const replace = (updated: Sentence) => setSentences((now) => now.map((s) => (s.id === updated.id ? updated : s)));

  const step = useCallback(
    (by: number) => {
      if (!flagged.length) return;
      const at = flagged.findIndex((s) => s.id === selectedId);
      const next = flagged[at < 0 ? 0 : (at + by + flagged.length) % flagged.length]!;
      setSelectedId(next.id);
      page.current?.querySelector(`[data-sentence="${next.id}"]`)?.scrollIntoView({ block: "center" });
    },
    [flagged, selectedId],
  );

  useEffect(() => {
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "j") step(1);
      if (e.key === "k") step(-1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [step]);

  useEffect(() => () => abort.current?.abort(), []);

  async function review(sentence: Sentence, value: Review) {
    setError("");
    try {
      replace(await setReview(initial.id, sentence.id, value));
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function judge() {
    abort.current = new AbortController();
    setJudging(true);
    setAsked(0);
    setError("");
    try {
      await askJudge(
        initial.id,
        (s) => {
          replace(s);
          setAsked((n) => n + 1);
        },
        abort.current.signal,
      );
    } catch (e) {
      if ((e as Error).name !== "AbortError") setError((e as Error).message);
    } finally {
      setJudging(false);
    }
  }

  return (
    <main className="check">
      <div className="summary">
        <h1>
          {open.length
            ? `${open.length} of ${claims.length} sentences need a look`
            : `Nothing left to look at in ${claims.length} sentences`}
        </h1>
        <p>
          Checked against {initial.sources.join(", ")}. A mark means “verify this”, not “this is false”.
        </p>
        <div className="tools">
          <button type="button" className="button" onClick={() => step(-1)} disabled={!flagged.length} title="Shortcut: K">
            Previous
          </button>
          <button type="button" className="button" onClick={() => step(1)} disabled={!flagged.length} title="Shortcut: J">
            Next
          </button>
          <a className="button" href={`/api/checks/${initial.id}/export`} download>
            Download summary
          </a>
          {status?.judge.available && flagged.length > 0 && (
            <button type="button" className="button" onClick={judge} disabled={judging}>
              {judging ? `Asking ${status.judge.model}: ${asked} of ${flagged.length}` : "Get a second opinion"}
            </button>
          )}
        </div>
        <ul className="legend">
          <li>
            <span className="claim contradicted">Contradicted</span> by a source
          </li>
          <li>
            <span className="claim unverifiable">Not found</span> in any source
          </li>
        </ul>
        {error && <p role="alert">{error}</p>}
      </div>

      <article className="proof" ref={page} aria-label="Marked report">
        {blocks.map((block, i) => (
          <div className={`row ${block.kind}`} key={i}>
            <Line kind={block.kind}>
              {block.pieces.map((piece, j) =>
                piece.sentence && piece.sentence.verdict !== "not_a_claim" ? (
                  <Claim
                    key={j}
                    sentence={piece.sentence}
                    selected={piece.sentence.id === selectedId}
                    onSelect={() => setSelectedId(piece.sentence!.id)}
                  />
                ) : (
                  piece.text
                ),
              )}
            </Line>
            <div className="margin">
              {block.sentences.filter(isFlagged).map((s) => (
                <button
                  key={s.id}
                  type="button"
                  className={`note ${s.verdict} ${s.review ?? ""}`}
                  aria-pressed={s.id === selectedId}
                  onClick={() => setSelectedId(s.id)}
                >
                  {s.review === "dismissed" ? "Dismissed" : mainReason(s)}
                </button>
              ))}
            </div>
          </div>
        ))}
      </article>

      <EvidencePanel sentence={selected} onReview={review} />
    </main>
  );
}

function Line({ kind, children }: { kind: string; children: React.ReactNode }) {
  if (kind === "heading") return <h2>{children}</h2>;
  return <p>{children}</p>;
}

function Claim({ sentence, selected, onSelect }: { sentence: Sentence; selected: boolean; onSelect: () => void }) {
  const onKeyDown = (e: KeyboardEvent) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      onSelect();
    }
  };
  const ranges = needsAttention(sentence) ? problemRanges(sentence) : [];
  return (
    <span
      role="button"
      tabIndex={0}
      data-sentence={sentence.id}
      aria-pressed={selected}
      className={`claim ${needsAttention(sentence) ? sentence.verdict : "supported"}`}
      onClick={onSelect}
      onKeyDown={onKeyDown}
    >
      {markRanges(sentence.text, ranges).map((p, i) => (p.marked ? <em key={i}>{p.text}</em> : p.text))}
    </span>
  );
}
