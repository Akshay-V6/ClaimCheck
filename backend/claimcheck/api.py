"""HTTP API. It also serves the built interface when one is present."""

from __future__ import annotations

import json
import os
from collections.abc import AsyncIterator
from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Literal

import httpx
from fastapi import FastAPI, File, Form, HTTPException, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import __version__, judge
from .engine import check_report
from .export import to_markdown
from .ingest import UnreadableFile, read_source
from .scorer import CONFLICTS, Sensitivity
from .store import Store

MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_SOURCES = 20
MAX_REPORT_CHARACTERS = 200_000
ROOT = Path(__file__).resolve().parents[2]

store = Store(Path(os.getenv("CLAIMCHECK_DB", ROOT / "data" / "claimcheck.db")))
app = FastAPI(title="ClaimCheck", version=__version__)


class Review(BaseModel):
    review: Literal["confirmed", "dismissed"] | None


async def _read(upload: UploadFile) -> bytes:
    data = await upload.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise UnreadableFile(f"{upload.filename} is larger than {MAX_FILE_BYTES // 1024 // 1024} MB.")
    return data


def _find(check_id: str) -> dict:
    check = store.get(check_id)
    if check is None:
        raise HTTPException(404, "This check no longer exists.")
    return check


@app.get("/api/status")
async def status() -> dict:
    async with httpx.AsyncClient() as client:
        ready = await judge.available(client)
    return {"version": __version__, "judge": {"available": ready, "model": judge.OLLAMA_MODEL}}


@app.post("/api/checks", status_code=201)
async def create_check(
    sources: Annotated[list[UploadFile], File()],
    report: Annotated[str, Form()] = "",
    report_file: Annotated[UploadFile | None, File()] = None,
    title: Annotated[str, Form(max_length=200)] = "",
    sensitivity: Annotated[Sensitivity, Form()] = "balanced",
) -> dict:
    if len(sources) > MAX_SOURCES:
        raise HTTPException(422, f"Add at most {MAX_SOURCES} sources.")
    try:
        if report_file is not None:
            blocks = await run_in_threadpool(
                read_source, report_file.filename or "report.txt", await _read(report_file)
            )
            report = "\n\n".join(b.text for b in blocks)
            title = title or (report_file.filename or "")
        evidence = []
        for upload in sources:
            evidence += await run_in_threadpool(read_source, upload.filename or "source.txt", await _read(upload))
    except UnreadableFile as error:
        raise HTTPException(422, str(error)) from error
    # Browsers send CRLF line endings in form fields, which would shift every offset.
    report = report.replace("\r\n", "\n").strip()
    if not report:
        raise HTTPException(422, "Add a report to check.")
    if len(report) > MAX_REPORT_CHARACTERS:
        raise HTTPException(422, f"The report is too long. The limit is {MAX_REPORT_CHARACTERS:,} characters.")
    sentences = await run_in_threadpool(check_report, report, evidence, sensitivity)
    first_line = report.splitlines()[0].lstrip("# ").strip()
    names = list(dict.fromkeys(b.source for b in evidence))
    return _find(store.create((title or first_line)[:80], report, names, sensitivity, sentences))


@app.get("/api/checks")
def list_checks() -> list[dict]:
    return store.list()


@app.get("/api/checks/{check_id}")
def get_check(check_id: str) -> dict:
    return _find(check_id)


@app.delete("/api/checks/{check_id}", status_code=204)
def delete_check(check_id: str) -> Response:
    if not store.delete(check_id):
        raise HTTPException(404, "This check no longer exists.")
    return Response(status_code=204)


@app.patch("/api/checks/{check_id}/sentences/{sentence_id}")
def review_sentence(check_id: str, sentence_id: int, body: Review) -> dict:
    sentence = store.update_sentence(check_id, sentence_id, review=body.review)
    if sentence is None:
        raise HTTPException(404, "This sentence no longer exists.")
    return sentence


@app.get("/api/checks/{check_id}/export", response_class=PlainTextResponse)
def export_check(check_id: str) -> PlainTextResponse:
    return PlainTextResponse(
        to_markdown(_find(check_id)),
        media_type="text/markdown",
        headers={"Content-Disposition": f'attachment; filename="claimcheck-{check_id}.md"'},
    )


@app.post("/api/checks/{check_id}/judge")
async def judge_check(check_id: str) -> StreamingResponse:
    """Ask the local model about each flagged sentence. Streams one JSON object per line."""
    flagged = [s for s in _find(check_id)["sentences"] if s["verdict"] in ("contradicted", "unverifiable")]

    async def stream() -> AsyncIterator[str]:
        async with httpx.AsyncClient() as client:
            for s in flagged:
                try:
                    opinion = await judge.ask(client, s["text"], [e["text"] for e in s["evidence"]])
                except judge.JudgeUnavailable as error:
                    yield json.dumps({"error": str(error)}) + "\n"
                    return
                changes: dict = {"opinion": asdict(opinion)}
                # A plain number or opposite-word conflict is a fact, so the model cannot clear it.
                proven = any(f["kind"] in CONFLICTS for f in s["findings"])
                if opinion.accepted and not proven:
                    changes["verdict"] = opinion.verdict
                updated = store.update_sentence(check_id, s["id"], **changes)
                if updated is None:
                    return
                yield json.dumps({"sentence": updated}) + "\n"

    return StreamingResponse(stream(), media_type="application/x-ndjson")


_ui = Path(os.getenv("CLAIMCHECK_UI", ROOT / "frontend" / "dist"))
if _ui.is_dir():
    app.mount("/assets", StaticFiles(directory=_ui / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def interface(path: str) -> FileResponse:
        if path.startswith("api/"):
            raise HTTPException(404, "Not found.")
        return FileResponse(_ui / "index.html")
