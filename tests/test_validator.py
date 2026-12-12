"""Level-1 checks: narrow assertions on known cases. No model calls, runs in a second.

  python tests/test_validator.py       # plain run
  python -m pytest tests               # if pytest is installed

Each test pins ONE thing we know to be true about samples/paper_demo.txt
(printed: p = 0.016; the captured model answer in paper_demo.model.json says 0.16).
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scienceparser.models import Extraction, Result  # noqa: E402
from scienceparser.reader import read_document  # noqa: E402
from scienceparser.validator import validate  # noqa: E402

PAPER = ROOT / "samples" / "paper_demo.txt"
CAPTURED = json.loads((ROOT / "samples" / "paper_demo.model.json").read_text(encoding="utf-8"))
TEXT = read_document(str(PAPER))[0]


def check(answer: dict) -> Extraction:
    e = Extraction.from_model_json(copy.deepcopy(answer))
    validate(e, TEXT)
    return e


def flags(e: Extraction, field_prefix: str, severity: str | None = None) -> list:
    return [f for f in e.needs_review
            if f.field.startswith(field_prefix) and (severity is None or f.severity == severity)]


def fixed_answer() -> dict:
    """The captured answer with the p-value corrected to what the paper actually prints."""
    a = copy.deepcopy(CAPTURED)
    for r in a["results"]:
        if r["name"] == "p-value":
            r["value"] = "0.016"
    return a


def test_pvalue_0_16_is_flagged_critical():
    """The planted error: the paper prints p = 0.016, the model said 0.16."""
    e = check(CAPTURED)
    assert flags(e, "results[2]", "critical"), "0.16 must be a critical flag"


def test_correct_numbers_are_not_flagged():
    e = check(CAPTURED)
    for i in (0, 1, 3):  # 71.4%, 58.9%, 0.42
        assert not flags(e, f"results[{i}]"), f"results[{i}] is correct and must pass"


def test_corrected_answer_is_clean_and_confident():
    e = check(fixed_answer())
    assert not e.needs_review, [f.reason for f in e.needs_review]
    assert e.confidence >= 0.9


def test_invented_number_is_flagged():
    a = fixed_answer()
    a["results"].append({"name": "invented", "value": "99.9%", "quote": "Accuracy reached 99.9% in all groups."})
    e = check(a)
    assert flags(e, "results[4]", "critical"), "a number absent from the paper must be critical"


def test_invented_doi_is_flagged():
    a = fixed_answer()
    a["doi"] = "10.9999/fake.2024.0001"
    e = check(a)
    assert flags(e, "doi", "critical")


def test_null_journal_is_not_an_error():
    """The paper names no journal; null is the right answer and must not be flagged."""
    e = check(fixed_answer())
    assert e.journal is None and not flags(e, "journal")


def test_confidence_drops_when_answer_gets_worse():
    assert check(CAPTURED).confidence < check(fixed_answer()).confidence


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"  PASS  {name}")
        except AssertionError as exc:
            failed += 1
            print(f"  FAIL  {name}: {exc}")
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
    raise SystemExit(1 if failed else 0)
