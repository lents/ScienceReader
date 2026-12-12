"""Checks for the number comparison in eval.py. Runs without a model.

  python tests/test_eval.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from eval import vkey  # noqa: E402


def test_times_sign_is_ignored():
    assert vkey("1.7×") == vkey("1.7")


def test_footnote_asterisk_is_ignored():
    assert vkey("*0.25") == vkey("0.25")


def test_real_differences_are_kept():
    assert vkey("0.16") != vkey("0.016")
    assert vkey("71.4%") != vkey("71.4")  # percent sign stays: it is part of the value


def test_spaces_and_case_are_ignored():
    assert vkey("30 H") == vkey("30h")


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"  PASS  {name}")
        except AssertionError:
            failed += 1
            print(f"  FAIL  {name}")
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
    raise SystemExit(1 if failed else 0)
