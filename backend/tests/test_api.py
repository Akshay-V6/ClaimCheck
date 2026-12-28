import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from claimcheck import judge
from claimcheck.api import app

client = TestClient(app)


@pytest.fixture
def check(example_files):
    sources = [("sources", (n, d)) for n, d in example_files.items() if n != "report.md"]
    response = client.post("/api/checks", data={"report": example_files["report.md"].decode()}, files=sources)
    assert response.status_code == 201
    return response.json()


def test_create_read_list_delete(check):
    assert check["title"] == "Kaveri Cycles: year in review"
    assert all(check["report"][s["start"] : s["end"]] == s["text"] for s in check["sentences"])
    assert client.get(f"/api/checks/{check['id']}").json() == check
    listed = next(c for c in client.get("/api/checks").json() if c["id"] == check["id"])
    assert listed["counts"]["contradicted"] == 4
    assert client.delete(f"/api/checks/{check['id']}").status_code == 204
    assert client.get(f"/api/checks/{check['id']}").status_code == 404


def test_crlf_reports_keep_correct_offsets():
    files = [("sources", ("a.txt", b"Sales were 40 units in May."))]
    body = client.post(
        "/api/checks", data={"report": "Title here\r\n\r\nSales were 90 units in May."}, files=files
    ).json()
    last = body["sentences"][-1]
    assert body["report"][last["start"] : last["end"]] == last["text"]
    assert last["verdict"] == "contradicted"


def test_review_appears_in_export(check):
    flagged = next(s for s in check["sentences"] if s["verdict"] == "unverifiable")
    url = f"/api/checks/{check['id']}/sentences/{flagged['id']}"
    assert client.patch(url, json={"review": "dismissed"}).json()["review"] == "dismissed"
    text = client.get(f"/api/checks/{check['id']}/export").text
    assert flagged["text"] not in text
    assert "1 flagged sentence was dismissed" in text
    assert client.patch(url, json={"review": None}).json()["review"] is None
    assert client.patch(url, json={"review": "maybe"}).status_code == 422


def test_missing_report_and_bad_source_are_explained():
    ok = [("sources", ("a.txt", b"Some text."))]
    assert client.post("/api/checks", data={"report": " "}, files=ok).json()["detail"] == "Add a report to check."
    bad = client.post("/api/checks", data={"report": "x"}, files=[("sources", ("a.exe", b"x"))])
    assert bad.status_code == 422 and "not a supported type" in bad.json()["detail"]


EVIDENCE = ["Net profit was 3.9 crore, compared with 4.2 crore."]


def answer(quote, verdict="contradicted"):
    return json.dumps({"quote": quote, "reason": "Profit fell.", "verdict": verdict})


@pytest.mark.parametrize(
    ("raw", "problem"),
    [
        (answer("Net profit was 3.9 crore"), None),
        (answer("", "unverifiable"), None),
        (answer(""), "missing"),
        (answer("compared with"), "short"),
        (answer("profit rose sharply this year"), "invented"),
        ("not json", "unreadable"),
    ],
)
def test_judge_guard_names_the_problem(raw, problem):
    opinion = judge.check_opinion(raw, EVIDENCE)
    assert (opinion.problem, opinion.accepted) == (problem, problem is None)


@pytest.mark.parametrize(("second", "accepted"), [("Net profit was 3.9 crore", True), ("compared with", False)])
def test_judge_gets_exactly_one_retry(monkeypatch, second, accepted):
    replies, seen = [answer("compared with"), answer(second)], []

    async def chat(_client, messages):
        seen.append(len(messages))
        return replies[len(seen) - 1]

    monkeypatch.setattr(judge, "_chat", chat)
    assert asyncio.run(judge.ask(None, "Net profit rose.", EVIDENCE)).accepted is accepted
    assert seen == [1, 3]


def test_judge_cannot_clear_a_number_conflict(check, monkeypatch):
    async def agreeable(_client, _claim, evidence):
        quote = evidence[0] if evidence else ""
        return judge.Opinion("supported", quote, "Looks fine.", bool(quote))

    monkeypatch.setattr(judge, "ask", agreeable)
    lines = client.post(f"/api/checks/{check['id']}/judge").text.strip().splitlines()
    updated = [json.loads(line)["sentence"] for line in lines]
    assert len(updated) == 5
    assert all(s["verdict"] in ("contradicted", "unverifiable") for s in updated)
    assert all(s["opinion"]["verdict"] == "supported" for s in updated)


def test_judge_reports_when_ollama_is_down(check, monkeypatch):
    async def refused(*_args, **_kwargs):
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(httpx.AsyncClient, "post", refused)
    line = json.loads(client.post(f"/api/checks/{check['id']}/judge").text)
    assert "Ollama did not answer" in line["error"]
