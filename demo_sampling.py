"""Webinar slide 14: one extraction, N runs. Shows that a single run proves nothing.

python demo_sampling.py samples/paper_demo.txt [--runs 5] [--field sample_size] [--backend claude-code|api]

Backend: `api` if ANTHROPIC_API_KEY is set, otherwise `claude-code` (your Claude Code login, no key).
Sampling params (temperature/top_p) are not sent: current Claude models fix them, so the run-to-run
spread you see is the real behaviour of the deployed model. Fields that disagree across runs are
exactly the ones the parser should send to a human.
"""
from __future__ import annotations

import argparse
import os
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from scienceparser.extractors import ClaudeCodeExtractor, ClaudeExtractor
from scienceparser.reader import clip, read_document

sys.stdout.reconfigure(encoding="utf-8")


def flat(d: dict) -> dict[str, str]:
    out = {k: str(d.get(k)) for k in ("title", "year", "doi", "journal", "sample_size", "main_result")}
    for r in d.get("results", []):
        out[f"result:{r['name']}"] = str(r["value"])
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("file", help=".txt or .pdf")
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--field", help="only show fields containing this text")
    ap.add_argument("--backend", choices=["api", "claude-code"],
                    default="api" if os.environ.get("ANTHROPIC_API_KEY") else "claude-code")
    ap.add_argument("--workers", type=int, default=3, help="parallel requests")
    a = ap.parse_args()

    text, _, _ = read_document(a.file)
    text, clipped = clip(text)
    if clipped:
        print(f"WARNING: long document, only the first {len(text):,} characters are sent to the model")
    ex = ClaudeExtractor() if a.backend == "api" else ClaudeCodeExtractor()
    print(f"{a.runs} runs via {a.backend} ... (this takes a while)", flush=True)

    def one(i: int) -> dict:
        r = flat(ex.extract_raw(text))
        print(f"  run {i + 1} done", flush=True)
        return r

    with ThreadPoolExecutor(a.workers) as pool:
        runs = list(pool.map(one, range(a.runs)))

    keys = sorted({k for r in runs for k in r})
    unstable = shown = 0
    print()
    for k in keys:
        if a.field and a.field not in k:
            continue
        c = Counter(r.get(k, "<absent>") for r in runs)
        shown += 1
        unstable += len(c) > 1
        print(f"{'  ' if len(c) == 1 else '!!'} {k[:45]:45} " + " | ".join(f"{v[:40]} x{n}" for v, n in c.most_common()))
    print(f"\n{unstable} of {shown} fields differ across {a.runs} runs of the same prompt.")


if __name__ == "__main__":
    main()
