"""Checks for judge.py that need no model.

  python tests/test_judge.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import judge  # noqa: E402
from scienceparser.reader import read_document  # noqa: E402

PAPER = read_document(str(ROOT / "samples" / "paper_demo.txt"))[0]


def test_confusion_counts_fail_as_positive():
    c = judge.confusion([("FAIL", "FAIL"), ("FAIL", "PASS"), ("PASS", "FAIL"), ("PASS", "PASS"), ("PASS", "PASS")])
    assert c == {"tp": 1, "fn": 1, "fp": 1, "tn": 2}


def test_always_pass_judge_has_high_agreement_but_zero_tpr():
    pairs = [("PASS", "PASS")] * 9 + [("FAIL", "PASS")]
    c = judge.confusion(pairs)
    assert c["tp"] == 0 and c["tn"] == 9  # 90% raw agreement, yet it catches no real FAIL


def test_wilson_interval_is_wide_for_small_samples():
    lo, hi = judge.wilson(6, 6)
    assert round(lo, 2) == 0.61 and hi == 1.0


def test_fake_judge_flags_a_number_missing_from_the_paper():
    j = judge.FakeJudge()
    assert j.judge(PAPER, "71.4% of words after four weeks")["verdict"] == "PASS"
    assert j.judge(PAPER, "99.9% of words after four weeks")["verdict"] == "FAIL"


def test_candidates_are_deduplicated_per_paper():
    items: list[dict] = []
    assert judge.add_candidate(items, "a", "Spaced practice helps.")
    assert not judge.add_candidate(items, "a", "spaced  practice helps")
    assert judge.add_candidate(items, "b", "Spaced practice helps.")


def test_split_is_per_paper():
    items = []
    for p in ("a", "b", "c", "d"):
        judge.add_candidate(items, p, "x1")
        judge.add_candidate(items, p, "x2")
    judge.assign_splits(items)
    by_paper = {}
    for i in items:
        by_paper.setdefault(i["paper"], set()).add(i["split"])
    assert all(len(s) == 1 for s in by_paper.values())
    assert {"dev", "test"} <= {i["split"] for i in items}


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
