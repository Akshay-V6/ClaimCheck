import { isFlagged, markRanges } from "./layout";
import type { Opinion, Review, Sentence, Verdict } from "./types";

const HEADINGS: Record<Verdict, string> = {
  supported: "The sources support this",
  contradicted: "A source contradicts this",
  unverifiable: "No source says this",
  not_a_claim: "Not a claim",
};

const ANSWERS = { supported: "supported", contradicted: "contradicted", unverifiable: "not settled by the sources" };

const PROBLEMS = {
  missing: "It gave no quote to back this up, so it was not counted.",
  short: "Its quote was too short to check, so it was not counted.",
  invented: "Its quote is not in your sources, so it was not counted.",
};

function SecondOpinion({ sentence, opinion }: { sentence: Sentence; opinion: Opinion }) {
  if (opinion.problem === "unreadable") return <p>The local model’s answer could not be read.</p>;
  const overruled = opinion.accepted && opinion.verdict !== sentence.verdict;
  return (
    <>
      <p>
        The local model says this is {ANSWERS[opinion.verdict]}. {opinion.reason}
      </p>
      {opinion.quote && <q>{opinion.quote}</q>}
      {!opinion.accepted && (
        <p>{opinion.problem ? PROBLEMS[opinion.problem] : "Its quote could not be checked, so it was not counted."}</p>
      )}
      {overruled && <p>The mark stays, because the conflict with the source is a direct one.</p>}
    </>
  );
}

interface Props {
  sentence: Sentence | null;
  onReview: (sentence: Sentence, review: Review) => void;
}

export function EvidencePanel({ sentence, onReview }: Props) {
  if (!sentence) {
    return (
      <aside className="evidence">
        <h2>Evidence</h2>
        <p>Select any sentence to see the passages behind it.</p>
      </aside>
    );
  }
  const { opinion } = sentence;
  const toggle = (value: Review) => onReview(sentence, sentence.review === value ? null : value);
  return (
    <aside className="evidence" aria-live="polite">
      <h2 className={sentence.verdict}>{HEADINGS[sentence.verdict]}</h2>
      <blockquote>{sentence.text}</blockquote>

      {sentence.findings.length > 0 && (
        <ul className="reasons">
          {sentence.findings.map((f, i) => (
            <li key={i}>{f.message}</li>
          ))}
        </ul>
      )}
      {isFlagged(sentence) && sentence.findings.length === 0 && (
        <p>No single fact stands out, but the sources give this wording little support.</p>
      )}

      {opinion && (
        <section className="opinion">
          <h3>Second opinion</h3>
          <SecondOpinion sentence={sentence} opinion={opinion} />
        </section>
      )}

      {isFlagged(sentence) && (
        <div className="review">
          <button type="button" className="button" aria-pressed={sentence.review === "confirmed"} onClick={() => toggle("confirmed")}>
            It’s a problem
          </button>
          <button type="button" className="button" aria-pressed={sentence.review === "dismissed"} onClick={() => toggle("dismissed")}>
            It’s fine
          </button>
        </div>
      )}

      <h3>{sentence.evidence.length ? "Closest passages" : "No passage comes close"}</h3>
      <ol className="passages">
        {sentence.evidence.map((e, i) => (
          <li key={i}>
            <p>
              {markRanges(e.text, e.matches).map((p, j) => (p.marked ? <strong key={j}>{p.text}</strong> : p.text))}
            </p>
            <cite>
              {e.source}, {e.locator}
            </cite>
          </li>
        ))}
      </ol>
    </aside>
  );
}
