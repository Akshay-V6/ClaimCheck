import { type DragEvent, type FormEvent, useEffect, useRef, useState } from "react";
import annualResults from "../../examples/annual-results.txt?raw";
import boardMinutes from "../../examples/board-minutes.md?raw";
import exampleReport from "../../examples/report.md?raw";
import stores from "../../examples/stores.csv?raw";
import { createCheck, deleteCheck, listChecks } from "./api";
import type { CheckSummary, Sensitivity } from "./types";

const ACCEPT = ".pdf,.docx,.txt,.md,.csv,.json";
const LEVELS: { value: Sensitivity; label: string; hint: string }[] = [
  { value: "thorough", label: "Thorough", hint: "Catches the most problems, with many false alarms." },
  { value: "balanced", label: "Balanced", hint: "A middle ground for most reports." },
  { value: "strict", label: "Strict", hint: "Flags less, but misses more real problems." },
];

const exampleSources = () => [
  new File([annualResults], "annual-results.txt"),
  new File([boardMinutes], "board-minutes.md"),
  new File([stores], "stores.csv"),
];

const day = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", year: "numeric" });

export function Home() {
  const [text, setText] = useState("");
  const [reportFile, setReportFile] = useState<File | null>(null);
  const [sources, setSources] = useState<File[]>([]);
  const [level, setLevel] = useState<Sensitivity>("balanced");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [dragging, setDragging] = useState(false);
  const [history, setHistory] = useState<CheckSummary[]>([]);
  const reportInput = useRef<HTMLInputElement>(null);
  const sourceInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    listChecks().then(setHistory, (e: Error) => setError(e.message));
  }, []);

  const addSources = (files: Iterable<File>) =>
    setSources((now) => {
      const added = [...files];
      const names = new Set(added.map((f) => f.name));
      return [...now.filter((f) => !names.has(f.name)), ...added];
    });

  async function run(report: string | File, files: File[]) {
    setBusy(true);
    setError("");
    try {
      const check = await createCheck(report, files, level);
      window.location.hash = `/checks/${check.id}`;
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!reportFile && !text.trim()) return setError("Add a report to check.");
    if (!sources.length) return setError("Add at least one source to check it against.");
    void run(reportFile ?? text, sources);
  }

  function drop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    addSources(event.dataTransfer.files);
  }

  async function remove(check: CheckSummary) {
    if (!window.confirm(`Delete the check of “${check.title}”? This cannot be undone.`)) return;
    try {
      await deleteCheck(check.id);
      setHistory((now) => now.filter((c) => c.id !== check.id));
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <main className="home">
      <h1>Check a report against its sources</h1>
      <p className="lede">
        ClaimCheck reads every sentence, finds the closest passage in your files and marks what the sources contradict or
        never say. Your files stay on this machine.
      </p>

      <form onSubmit={submit} className="desk">
        <section className="pane">
          <label htmlFor="report">Report</label>
          {reportFile ? (
            <ul className="files">
              <li>
                <span>{reportFile.name}</span>
                <button type="button" className="quiet" onClick={() => setReportFile(null)}>
                  Remove
                </button>
              </li>
            </ul>
          ) : (
            <textarea
              id="report"
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder="Paste the report, summary or AI answer you want to check."
            />
          )}
          <input
            ref={reportInput}
            type="file"
            accept={ACCEPT}
            hidden
            onChange={(e) => {
              setReportFile(e.target.files?.[0] ?? null);
              e.target.value = "";
            }}
          />
          <button type="button" className="quiet" onClick={() => reportInput.current?.click()}>
            Upload a file instead
          </button>
        </section>

        <section className="pane">
          <span className="label">Sources</span>
          <div
            className={dragging ? "drop over" : "drop"}
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={drop}
          >
            {sources.length > 0 && (
              <ul className="files">
                {sources.map((f) => (
                  <li key={f.name}>
                    <span>{f.name}</span>
                    <button
                      type="button"
                      className="quiet"
                      aria-label={`Remove ${f.name}`}
                      onClick={() => setSources((now) => now.filter((x) => x !== f))}
                    >
                      Remove
                    </button>
                  </li>
                ))}
              </ul>
            )}
            <input
              ref={sourceInput}
              type="file"
              accept={ACCEPT}
              multiple
              hidden
              onChange={(e) => {
                addSources(e.target.files ?? []);
                e.target.value = "";
              }}
            />
            <button type="button" className="button" onClick={() => sourceInput.current?.click()}>
              Add source files
            </button>
            <p>Or drop them here. PDF, Word, text, Markdown, CSV and JSON all work.</p>
          </div>

          <fieldset className="levels">
            <legend>Sensitivity</legend>
            <div>
              {LEVELS.map((l) => (
                <label key={l.value}>
                  <input type="radio" name="level" checked={level === l.value} onChange={() => setLevel(l.value)} />
                  <span>{l.label}</span>
                </label>
              ))}
            </div>
            <p>{LEVELS.find((l) => l.value === level)!.hint}</p>
          </fieldset>
        </section>

        <div className="actions">
          <button type="submit" className="button primary" disabled={busy}>
            {busy ? "Checking…" : "Check report"}
          </button>
          <button type="button" className="button" disabled={busy} onClick={() => run(exampleReport, exampleSources())}>
            Try an example
          </button>
          {error && <p role="alert">{error}</p>}
        </div>
      </form>

      {history.length > 0 && (
        <section className="history">
          <h2>Earlier checks</h2>
          <ul>
            {history.map((c) => {
              const flagged = (c.counts.contradicted ?? 0) + (c.counts.unverifiable ?? 0);
              return (
                <li key={c.id}>
                  <a href={`#/checks/${c.id}`}>{c.title}</a>
                  <span>{flagged ? `${flagged} flagged` : "Nothing flagged"}</span>
                  <time dateTime={c.created_at}>{day.format(new Date(c.created_at))}</time>
                  <button type="button" className="quiet" aria-label={`Delete ${c.title}`} onClick={() => remove(c)}>
                    Delete
                  </button>
                </li>
              );
            })}
          </ul>
        </section>
      )}
    </main>
  );
}
