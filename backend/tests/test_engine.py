import pytest

from claimcheck.engine import check_report
from claimcheck.evidence import SourceBlock
from claimcheck.ingest import UnreadableFile, read_source
from claimcheck.quantities import agrees, find_quantities
from claimcheck.text import split_sentences


def first(text):
    return find_quantities(text)[0]


@pytest.mark.parametrize(
    ("text", "value", "kind"),
    [
        ("$1.2 million", 1_200_000, "money"),
        ("$8.6m", 8_600_000, "money"),
        ("₹6.5 crore", 65_000_000, "money"),
        ("45 per cent", 45, "percent"),
        ("twenty-five", 25, "number"),
        ("4:30 PM", 990, "time"),
        ("16:30", 990, "time"),
        ("59½", 59.5, "number"),
        ("in 2024", 2024, "year"),
    ],
)
def test_quantities(text, value, kind):
    q = first(text)
    assert (q.value, q.kind) == (pytest.approx(value), kind)


@pytest.mark.parametrize("text", ["COVID-19", "open seven days a week", "24/7 support"])
def test_numbers_that_are_not_claims(text):
    assert find_quantities(text) == []


def test_rounding_is_allowed_but_invented_precision_is_not():
    rounded, exact = first("1.2 million"), first("1,234,567")
    assert agrees(rounded, exact)
    assert not agrees(exact, rounded)


def test_sentence_offsets_survive_bullets_and_abbreviations():
    text = "Dr. Rao agreed.\n- First point here\n- Second point, e.g. this one. Done!"
    spans = split_sentences(text)
    assert [s.text for s in spans] == [
        "Dr. Rao agreed.",
        "First point here",
        "Second point, e.g. this one.",
        "Done!",
    ]
    assert all(text[s.start : s.end] == s.text for s in spans)


def test_example_report_verdicts(example_files):
    sources = [b for name, data in example_files.items() if name != "report.md" for b in read_source(name, data)]
    results = check_report(example_files["report.md"].decode(), sources)
    flagged = {s["text"][:22]: s["verdict"] for s in results if s["verdict"] in ("contradicted", "unverifiable")}
    assert flagged == {
        "Net profit rose to ₹3.": "contradicted",
        "The company sold more ": "contradicted",
        "The warehouse uses an ": "unverifiable",
        "The board also approve": "contradicted",
        "The Kothrud store in P": "contradicted",
    }


def test_calculated_percentage_is_explained():
    source = [SourceBlock("a.txt", "Staff grew from 120 to 144 people during the year.")]
    result = check_report("Staff grew by 20% during the year.", source)[0]
    assert [f["kind"] for f in result["findings"]] == ["derived"]


def test_csv_and_json_keep_missing_values():
    rows = read_source("s.csv", b"Name,Sales\nPune,\n")
    assert (rows[0].text, rows[0].locator) == ("Name: Pune; Sales: not recorded", "row 2")
    entries = read_source("s.json", b'{"openLate": false, "tags": ["a", "b"]}')
    assert [e.text for e in entries] == ["open Late: no", "tags: a, b"]


@pytest.mark.parametrize(
    ("name", "data"), [("a.exe", b"x"), ("a.txt", b"  "), ("a.pdf", b"nope"), ("a.json", b"{"), ("a.docx", b"no")]
)
def test_bad_files_give_readable_errors(name, data):
    with pytest.raises(UnreadableFile, match=name):
        read_source(name, data)
