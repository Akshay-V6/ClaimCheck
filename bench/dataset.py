"""Download RAGTruth and turn its human span labels into one label per sentence.

RAGTruth (Niu et al., 2024, MIT licence): https://github.com/ParticleMedia/RAGTruth
Its source passages include news articles, so the raw data is downloaded, never committed.
"""

from __future__ import annotations

import json
import sys
import urllib.request
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "backend"))

from claimcheck.checks import compare  # noqa: E402
from claimcheck.evidence import EvidenceIndex  # noqa: E402
from claimcheck.ingest import from_json, from_text  # noqa: E402
from claimcheck.scorer import CONFLICTS  # noqa: E402
from claimcheck.text import split_sentences  # noqa: E402

DATA = ROOT / "data"
URL = "https://raw.githubusercontent.com/ParticleMedia/RAGTruth/main/dataset/"
LABELS = ("supported", "contradicted", "unverifiable")


def download() -> None:
    DATA.mkdir(exist_ok=True)
    for name in ("response.jsonl", "source_info.jsonl"):
        if not (DATA / name).exists():
            print(f"Downloading {name} ...")
            urllib.request.urlretrieve(URL + name, DATA / name)


def _lines(name: str) -> Iterator[dict]:
    with open(DATA / name, encoding="utf-8") as handle:
        yield from map(json.loads, handle)


def load() -> list[tuple[dict, list[dict]]]:
    """Each source with the model responses written from it.

    Truncated and refused responses are dropped from training. The test split is kept whole so
    that scores are comparable with published ones.
    """
    download()
    grouped = {s["source_id"]: (s, []) for s in _lines("source_info.jsonl")}
    for response in _lines("response.jsonl"):
        if response["quality"] == "good" or response["split"] == "test":
            grouped[response["source_id"]][1].append(response)
    return [g for g in grouped.values() if g[1]]


def build_index(source: dict) -> EvidenceIndex:
    info = source["source_info"]
    if source["task_type"] == "Summary":
        return EvidenceIndex.build(from_text("article", info))
    if source["task_type"] == "QA":
        return EvidenceIndex.build(from_text("passages", f"{info['question']}\n\n{info['passages']}"))
    return EvidenceIndex.build(from_json("record", json.dumps(info)))


def sentence_label(start: int, end: int, spans: list[dict]) -> int:
    touching = [s["label_type"] for s in spans if min(end, s["end"]) - max(start, s["start"]) > 1]
    if any("Conflict" in t for t in touching):
        return 1
    return 2 if touching else 0


def _extract(group: tuple[dict, list[dict]]) -> list[tuple]:
    source, responses = group
    index = build_index(source)
    rows = []
    for r in responses:
        spans = split_sentences(r["response"])
        for i, s in enumerate(spans):
            c = compare(s.text, index, position=i / max(1, len(spans) - 1))
            label = sentence_label(s.start, s.end, r["labels"])
            conflict = any(f.kind in CONFLICTS for f in c.findings)
            rows.append(
                (c.features, label, r["id"], source["source_id"], source["task_type"], r["split"], conflict, s.text)
            )
    return rows


def features() -> dict[str, np.ndarray]:
    with ProcessPoolExecutor() as pool:
        rows = [row for rows in pool.map(_extract, load(), chunksize=16) for row in rows]
    names = list(rows[0][0])
    columns = list(zip(*rows, strict=True))
    return {
        "names": np.array(names),
        "x": np.array([[f[n] for n in names] for f in columns[0]], dtype=np.float32),
        "y": np.array(columns[1]),
        "response": np.array(columns[2]),
        "source": np.array(columns[3]),
        "task": np.array(columns[4]),
        "split": np.array(columns[5]),
        "conflict": np.array(columns[6]),
        "text": np.array(columns[7]),
    }
