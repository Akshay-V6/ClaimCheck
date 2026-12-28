import { useEffect, useState } from "react";
import { getCheck, getStatus } from "./api";
import { CheckView } from "./CheckView";
import { Home } from "./Home";
import type { Check, Status } from "./types";

const currentId = () => /^#\/checks\/(\w+)$/.exec(window.location.hash)?.[1] ?? null;

export function App() {
  const [id, setId] = useState(currentId);
  const [check, setCheck] = useState<Check | null>(null);
  const [error, setError] = useState("");
  const [status, setStatus] = useState<Status | null>(null);

  useEffect(() => {
    const onChange = () => setId(currentId());
    window.addEventListener("hashchange", onChange);
    getStatus().then(setStatus, () => setStatus(null));
    return () => window.removeEventListener("hashchange", onChange);
  }, []);

  useEffect(() => {
    setError("");
    if (!id) return setCheck(null);
    let current = true;
    getCheck(id).then(
      (loaded) => current && setCheck(loaded),
      (e: Error) => current && setError(e.message),
    );
    return () => {
      current = false;
    };
  }, [id]);

  return (
    <>
      <header className="bar">
        <a href="#/" className="brand">
          ClaimCheck
        </a>
        {id && (
          <a href="#/" className="button">
            Check another report
          </a>
        )}
      </header>
      {!id && <Home />}
      {id && error && (
        <main className="message">
          <p role="alert">{error}</p>
          <a href="#/">Back to all checks</a>
        </main>
      )}
      {id && !error && check?.id === id && <CheckView key={id} initial={check} status={status} />}
    </>
  );
}
