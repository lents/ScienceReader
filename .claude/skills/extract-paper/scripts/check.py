"""Validate an agent-written extraction JSON against the paper, with ScienceReader's own validator.

    python check.py <paper.pdf|paper.txt> <extraction.json>

Exit code 0: no critical flags. 1: critical flags (or the JSON does not match the format). 2: usage.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]  # .claude/skills/extract-paper/scripts/check.py -> repo root
sys.path.insert(0, str(ROOT))

from scienceparser.models import Extraction  # noqa: E402
from scienceparser.reader import read_document  # noqa: E402
from scienceparser.validator import validate  # noqa: E402


def main(argv: list[str]) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    if len(argv) != 3:
        print(__doc__)
        return 2
    paper, out = argv[1], argv[2]
    text, _sections, _tables = read_document(paper)
    try:
        e = Extraction.from_model_json(json.loads(Path(out).read_text(encoding="utf-8")))
    except (json.JSONDecodeError, TypeError) as err:
        print(f"!! [critical] format: {out} does not match the extraction format ({err})")
        return 1
    validate(e, text)
    print(f"confidence {e.confidence:.2f}  (computed by the validator, not the model)")
    for c in e.checks:
        print(f"ok  {c}")
    for f in e.needs_review:
        print(f"!!  [{f.severity}] {f.field}: {f.reason}")
    return 1 if any(f.severity == "critical" for f in e.needs_review) else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
