"""ScienceReader MVP.  python parse.py <paper.pdf|paper.txt> [--live] [--review] [--out out]

Default is offline (replays <paper>.model.json); --live calls Claude (needs ANTHROPIC_API_KEY).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from scienceparser.extractors import ClaudeCodeExtractor, ClaudeExtractor, FakeExtractor
from scienceparser.pipeline import run
from scienceparser.review import review
from scienceparser.validator import validate

sys.stdout.reconfigure(encoding="utf-8")


def show(e) -> None:
    print(f"\n  {e.title}\n  {', '.join(e.authors)} ({e.year})  doi={e.doi}  journal={e.journal}")
    print(f"  sections: {', '.join(e.sections)} | tables: {e.tables}")
    print(f"  sample_size={e.sample_size}  main_result={e.main_result}")
    for r in e.results:
        print(f"    - {r.name}: {r.value}")
    print(f"\n  CONFIDENCE {e.confidence:.2f}   (computed by validator, not the model)")
    for c in e.checks:
        print(f"    ok  {c}")
    for f in e.needs_review:
        print(f"    !!  [{f.severity}] {f.field}: {f.reason}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("paper")
    ap.add_argument("--live", action="store_true", help="Anthropic API (needs ANTHROPIC_API_KEY)")
    ap.add_argument("--claude-code", action="store_true", help="use local `claude` CLI login (Max/Pro), no API key")
    ap.add_argument("--review", action="store_true", help="human-in-the-loop pass over flagged fields")
    ap.add_argument("--max-chars", type=int, help="send at most this many characters to the model (default 200000)")
    ap.add_argument("--out", default="out")
    a = ap.parse_args()

    ex = ClaudeCodeExtractor() if a.claude_code else ClaudeExtractor() if a.live else FakeExtractor()
    e, text = run(a.paper, ex, a.max_chars)
    show(e)
    if a.review:
        review(e)
        accepted = {x["field"] for x in e.audit if x["action"] == "accepted"}
        e.checks, e.needs_review = [], []
        validate(e, text)  # re-score the human-corrected data; explicitly accepted flags stay closed
        e.needs_review = [f for f in e.needs_review if f.field not in accepted]
        print("\n  After review:")
        show(e)
    out = Path(a.out)
    out.mkdir(exist_ok=True)
    dest = out / (Path(a.paper).stem + ".json")
    dest.write_text(json.dumps(e.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n  JSON -> {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
