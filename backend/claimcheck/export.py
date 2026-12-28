"""Write a check as Markdown that can be pasted into a review or a ticket."""

from __future__ import annotations

_TITLES = {"contradicted": "Contradicted by the sources", "unverifiable": "Not found in the sources"}


def to_markdown(check: dict) -> str:
    claims = [s for s in check["sentences"] if s["verdict"] != "not_a_claim"]
    flagged = [s for s in claims if s["verdict"] in _TITLES and s["review"] != "dismissed"]
    dismissed = sum(s["review"] == "dismissed" for s in claims)
    lines = [
        f"# Claim check: {check['title']}",
        "",
        f"{len(flagged)} of {len(claims)} sentences need attention. Sources: {', '.join(check['sources'])}.",
    ]
    if dismissed:
        lines += [
            "",
            f"{dismissed} flagged {'sentence was' if dismissed == 1 else 'sentences were'} dismissed by a reviewer.",
        ]
    for verdict, title in _TITLES.items():
        group = [s for s in flagged if s["verdict"] == verdict]
        if not group:
            continue
        lines += ["", f"## {title}"]
        for s in group:
            lines += ["", f"> {s['text']}", ""]
            lines += [f"- {f['message']}" for f in s["findings"]] or [
                "- The wording has little support in the sources."
            ]
            if s["evidence"]:
                e = s["evidence"][0]
                lines.append(f"- Closest source, {e['source']}, {e['locator']}: “{e['text']}”")
    return "\n".join(lines) + "\n"
