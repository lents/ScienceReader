"""Confidence is computed HERE from checks against the source text - never from the model's own opinion.

Core check (webinar rule #1): every number the model returns must literally occur in the document,
and every quote must be a verbatim passage that contains it.
"""
from __future__ import annotations

import re
from datetime import date

from .models import Extraction, Flag

REQUIRED = ["title", "authors", "year"]
DOI = re.compile(r"^10\.\d{4,9}/\S+$")


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("−", "-").replace(" ", " ")).strip().lower()


def squash(s: str) -> str:
    """Whitespace- and hyphen-insensitive form for text containment (PDF line breaks add '- ' and newlines)."""
    return re.sub(r"[\s\-]", "", norm(s))


def validate(e: Extraction, text: str) -> None:
    src = norm(text)
    ssrc = squash(text)
    conf = 0.95

    def flag(f: str, why: str, sev: str = "review") -> None:
        e.needs_review.append(Flag(f, why, sev))

    for f in REQUIRED:
        if getattr(e, f) in (None, "", []):
            flag(f, "required field missing")
            conf -= 0.08

    if e.title:
        if squash(e.title) in ssrc:
            e.checks.append("title found in text")
        else:
            flag("title", "title not found verbatim in text")
            conf -= 0.08

    if e.year is not None and not (1900 <= e.year <= date.today().year + 1):
        flag("year", f"implausible year {e.year}")
        conf -= 0.08

    if e.doi:
        if DOI.match(e.doi) and squash(e.doi) in ssrc:
            e.checks.append("DOI well-formed and present in text")
        else:
            flag("doi", "DOI malformed or not present in text", "critical")
            conf -= 0.12

    if e.sample_size and squash(e.sample_size) not in ssrc:
        flag("sample_size", f"'{e.sample_size}' not found in text")
        conf -= 0.10

    # main_result is a free-form summary now: it cannot be verbatim, so check that its numbers exist in the paper
    if e.main_result:
        missing = [n for n in dict.fromkeys(re.findall(r"\d[\d.,]*\d|\d", e.main_result))
                   if not re.search(rf"(?<![\d.,]){re.escape(norm(n))}(?!\d)", src)]
        if missing:
            flag("main_result", f"numbers not found in text: {', '.join(missing)}")
            conf -= 0.10

    with_value = [(i, r) for i, r in enumerate(e.results) if r.value is not None]
    ok = 0
    for i, r in with_value:
        where = f"results[{i}] {r.name}"
        v = norm(r.value)
        whole = re.search(rf"(?<![\d.,]){re.escape(v)}(?!\d)", src)
        if r.quote is None or squash(r.quote) not in ssrc:
            if whole:  # number really is in the paper, but the quote was stitched together (typically table cells)
                flag(where, "quote is not verbatim (likely from a table) - value itself is in the text; check the row")
                conf -= 0.03
            else:
                flag(where, "quote is not verbatim and value not found in the paper", "critical")
                conf -= 0.12
        elif v not in norm(r.quote):
            flag(where, f"value '{r.value}' not in its own quote", "critical")
            conf -= 0.12
        elif not whole:
            flag(where, f"value '{r.value}' not found as a whole number in text", "critical")
            conf -= 0.12
        else:
            ok += 1
    if with_value and ok == len(with_value):
        e.checks.append(f"all {ok} numeric results grounded in text")

    e.confidence = round(max(0.3, min(conf, 0.97)), 2)
