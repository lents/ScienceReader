"""Episode 3: an LLM judge for main_result, and a check of the judge itself against human labels.

  python judge.py --sample 3 --backend claude-code     # collect candidate main_result texts into judge_data/items.json
  python judge.py --tag j1 --backend claude-code -v    # judge the labelled dev items, cache, score vs human labels
  python judge.py --tag j1                             # score cached verdicts only (no model calls; safe on air)
  python judge.py --tag j9 --split test --final        # ONE final run on the held-out papers

Items (judge_data/items.json): {id, paper, origin: model|synthetic, main_result, verdict: PASS|FAIL|null, reason, split}.
  - you label `verdict` by hand from the PDF (null = not labelled yet, skipped);
  - `origin: synthetic` marks texts you wrote yourself as known-bad examples (reversed direction, invented claim ...);
  - `split` is per PAPER, so the same paper never sits in both dev and test.
The judge prompt lives in judge_prompt.md: edit it, run with a new --tag, compare.
FAIL is the positive class: TPR = share of real FAILs the judge caught, TNR = share of real PASSes it let through.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from scienceparser.reader import clip, read_document

sys.stdout.reconfigure(encoding="utf-8")

DATA, RUNS, PAPERS, PROMPT = Path("judge_data"), Path("judge_runs"), Path("samples"), Path("judge_prompt.md")
ITEMS = DATA / "items.json"
SCHEMA = {  # reasoning is generated BEFORE the verdict: field order matters
    "type": "object", "additionalProperties": False, "required": ["reasoning", "verdict"],
    "properties": {"reasoning": {"type": "string"}, "verdict": {"type": "string", "enum": ["PASS", "FAIL"]}},
}


# ---------- statistics ----------
def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 0.0
    p, d = k / n, 1 + z * z / n
    c, m = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (c - m) / d), min(1.0, (c + m) / d)


def pct(k: int, n: int) -> str:
    if n == 0:
        return "   n/a"
    lo, hi = wilson(k, n)
    return f"{k:>3}/{n:<3} = {k / n:4.0%}  [{lo:.0%}-{hi:.0%}]"


def confusion(pairs: list[tuple[str, str]]) -> dict[str, int]:
    """pairs = (human, judge). FAIL is positive."""
    c = Counter(pairs)
    return {"tp": c[("FAIL", "FAIL")], "fn": c[("FAIL", "PASS")], "fp": c[("PASS", "FAIL")], "tn": c[("PASS", "PASS")]}


# ---------- items ----------
def load_items() -> list[dict]:
    return json.loads(ITEMS.read_text(encoding="utf-8")) if ITEMS.exists() else []


def save_items(items: list[dict]) -> None:
    DATA.mkdir(exist_ok=True)
    ITEMS.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def norm_text(s: str) -> str:
    return re.sub(r"\W+", " ", s.lower()).strip()


def find_paper(stem: str) -> Path | None:
    for ext in (".pdf", ".txt"):
        p = PAPERS / (stem + ext)
        if p.exists():
            return p
    return None


def paper_text(stem: str) -> str:
    path = find_paper(stem)
    if path is None:
        raise FileNotFoundError(f"paper not found in {PAPERS}: {stem}")
    return clip(read_document(str(path))[0])[0]


# ---------- backends ----------
def build_prompt(paper: str, claim: str) -> str:
    return (f"{PROMPT.read_text(encoding='utf-8')}\n\nReturn ONLY a JSON object (no prose, no code fences) matching this "
            f"JSON schema, with reasoning first. Inside the reasoning string do not use double quote characters: "
            f"quote the paper with single quotes or «», and write newlines as spaces:\n{json.dumps(SCHEMA)}\n\n<paper>\n{paper}\n</paper>\n\n<claim>\n{claim}\n</claim>")


def parse_answer(raw: str) -> dict:
    """Parse the judge's JSON. The reasoning often quotes the paper with unescaped double quotes, which breaks
    json.loads; in that case recover reasoning and verdict by their positions (verdict is the last field)."""
    body = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip())
    try:
        return json.loads(body)
    except json.JSONDecodeError:
        pass
    m = re.search(r'"reasoning"\s*:\s*"(.*)"\s*,\s*"verdict"\s*:\s*"(PASS|FAIL)"\s*\}?\s*$', body, re.S)
    if not m:
        raise ValueError(f"unparseable judge answer: {body[:200]!r}")
    return {"reasoning": m.group(1).replace('\\"', '"').replace("\\n", "\n"), "verdict": m.group(2)}


class FakeJudge:
    """Rehearsal only: FAIL if the claim contains a number that does not occur in the paper. Not a real judge."""

    def judge(self, paper: str, claim: str) -> dict:
        have = set(re.findall(r"\d+(?:\.\d+)?", paper))
        missing = [n for n in re.findall(r"\d+(?:\.\d+)?", claim) if n not in have]
        return {"reasoning": f"numbers not found in the paper: {missing}" if missing else "all numbers occur in the paper",
                "verdict": "FAIL" if missing else "PASS"}


class ClaudeCodeJudge:
    def __init__(self, model: str | None = None):
        self.exe = shutil.which("claude") or "claude"
        self.model = model or os.environ.get("JUDGE_MODEL")

    def judge(self, paper: str, claim: str) -> dict:
        cmd = [self.exe, "-p", "--output-format", "json", "--tools", "", "--no-session-persistence"]
        if self.model:
            cmd += ["--model", self.model]
        p = subprocess.run(cmd, input=build_prompt(paper, claim), capture_output=True, text=True, encoding="utf-8", timeout=600)
        if p.returncode != 0:
            raise RuntimeError(f"claude CLI failed: {p.stderr.strip() or p.stdout.strip()}")
        out = json.loads(p.stdout)
        if out.get("is_error"):
            raise RuntimeError(f"claude CLI error: {out.get('result')}")
        return parse_answer(out["result"])


class ApiJudge:
    def __init__(self, model: str | None = None):
        import anthropic
        self.client = anthropic.Anthropic()
        self.model = model or os.environ.get("JUDGE_MODEL", "claude-opus-5-5")

    def judge(self, paper: str, claim: str) -> dict:
        r = self.client.messages.create(
            model=self.model, max_tokens=4000, system=PROMPT.read_text(encoding="utf-8"),
            messages=[{"role": "user", "content": f"<paper>\n{paper}\n</paper>\n\n<claim>\n{claim}\n</claim>"}],
            output_config={"format": {"type": "json_schema", "schema": SCHEMA}},
        )
        if r.stop_reason == "refusal":
            raise RuntimeError("model refused")
        return json.loads(next(b.text for b in r.content if b.type == "text"))


BACKENDS = {"fake": FakeJudge, "claude-code": ClaudeCodeJudge, "api": ApiJudge}


# ---------- sampling candidates ----------
def assign_splits(items: list[dict]) -> None:
    """Split by paper (every third paper -> test), only for papers that have no split yet."""
    papers = sorted({i["paper"] for i in items})
    known = {i["paper"]: i["split"] for i in items if i.get("split")}
    for n, p in enumerate(papers):
        known.setdefault(p, "test" if n % 3 == 2 else "dev")
    for i in items:
        i["split"] = known[i["paper"]]


def add_candidate(items: list[dict], paper: str, text: str | None, origin: str = "model") -> bool:
    if not text or any(i["paper"] == paper and norm_text(i["main_result"]) == norm_text(text) for i in items):
        return False
    n = sum(i["paper"] == paper for i in items)
    items.append({"id": f"{paper}-{n + 1}", "paper": paper, "origin": origin, "main_result": text.strip(),
                  "verdict": None, "reason": "", "split": None})
    return True


def sample(runs: int, backend: str, only: list[str] | None) -> None:
    from scienceparser.extractors import ClaudeCodeExtractor, ClaudeExtractor
    items = load_items()
    stems = only or sorted(p.stem for p in Path("gold").glob("*.json") if json.loads(p.read_text(encoding="utf-8")).get("done"))
    for stem in stems:  # free candidates first: what earlier eval runs already returned
        for f in sorted(Path("eval_runs").glob(f"*/{stem}.json")):
            add_candidate(items, stem, json.loads(f.read_text(encoding="utf-8")).get("main_result"))
    if runs:
        ex = ClaudeExtractor() if backend == "api" else ClaudeCodeExtractor()

        def one(job: tuple[str, int]) -> tuple[str, str | None]:
            stem, i = job
            try:
                got = ex.extract_raw(paper_text(stem)).get("main_result")
            except Exception as exc:
                print(f"  FAILED {stem} run {i + 1}: {exc}", flush=True)
                return stem, None
            print(f"  {stem} run {i + 1} done", flush=True)
            return stem, got

        with ThreadPoolExecutor(3) as pool:
            for stem, got in pool.map(one, [(s, i) for s in stems for i in range(runs)]):
                add_candidate(items, stem, got)
    assign_splits(items)
    save_items(items)
    left = sum(i["verdict"] is None for i in items)
    print(f"{len(items)} items in {ITEMS} ({left} still need a verdict). Label them from the PDF; add your own bad examples with origin 'synthetic'.")


# ---------- judging + scoring ----------
def run_judge(tag: str, backend: str, items: list[dict], force: bool) -> None:
    (RUNS / tag).mkdir(parents=True, exist_ok=True)
    judge = BACKENDS[backend]()
    todo = [i for i in items if force or not (RUNS / tag / f"{i['id']}.json").exists()]
    print(f"  {len(items) - len(todo)} cached, {len(todo)} to run")
    texts: dict[str, str] = {}

    def one(i: dict) -> None:
        try:
            paper = texts.setdefault(i["paper"], paper_text(i["paper"]))
            r = judge.judge(paper, i["main_result"])
        except Exception as exc:
            print(f"  FAILED {i['id']}: {exc}", flush=True)
            return
        (RUNS / tag / f"{i['id']}.json").write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"  {i['id']:28} {r.get('verdict')}", flush=True)

    with ThreadPoolExecutor(3) as pool:
        list(pool.map(one, todo))


def score(tag: str, items: list[dict], split: str, verbose: bool) -> None:
    pairs, rows, bad, missing = [], [], 0, 0
    for i in items:
        f = RUNS / tag / f"{i['id']}.json"
        if not f.exists():
            missing += 1
            continue
        r = json.loads(f.read_text(encoding="utf-8"))
        if r.get("verdict") not in ("PASS", "FAIL"):
            bad += 1
            continue
        pairs.append((i["verdict"], r["verdict"]))
        rows.append((i, r))
    c = confusion(pairs)
    n_fail, n_pass = c["tp"] + c["fn"], c["tn"] + c["fp"]
    print(f"\n=== judge {tag}: {len(pairs)} items, split={split} (95% Wilson intervals) ===")
    if missing or bad:
        print(f"  skipped: {missing} without a cached verdict, {bad} with an invalid answer")
    print(f"\nhuman FAIL: {n_fail}   human PASS: {n_pass}")
    print(f"                judge FAIL   judge PASS\n  human FAIL  {c['tp']:>9}   {c['fn']:>9}\n  human PASS  {c['fp']:>9}   {c['tn']:>9}\n")
    print(f"TPR  (real FAILs the judge caught)   {pct(c['tp'], n_fail)}")
    print(f"TNR  (real PASSes the judge let by)  {pct(c['tn'], n_pass)}")
    agree = c["tp"] + c["tn"]
    print(f"raw agreement {pct(agree, len(pairs))}   <- do not quote alone: if almost all items are PASS, a judge that always says PASS looks great")
    for origin in sorted({i["origin"] for i, _ in rows}):
        sub = confusion([(i["verdict"], r["verdict"]) for i, r in rows if i["origin"] == origin])
        f_, p_ = sub["tp"] + sub["fn"], sub["tn"] + sub["fp"]
        print(f"  origin={origin:9} real FAILs {f_}, caught {sub['tp']}; real PASSes {p_}, let by {sub['tn']}")
    if n_fail == 0:
        print("\n  WARNING: no human FAIL items, so TPR cannot be measured. Add known-bad examples (origin 'synthetic').")
    dis = [(i, r) for i, r in rows if i["verdict"] != r["verdict"]]
    if dis and verbose:
        print("\n--- disagreements (human vs judge) ---")
        for i, r in dis:
            print(f"{i['id']}: human {i['verdict']} / judge {r['verdict']}\n  text:   {i['main_result'][:160]}\n  human:  {i['reason'][:160]}\n  judge:  {r['reasoning'][:260]}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", type=int, metavar="RUNS", help="collect candidates: earlier eval_runs + RUNS new model runs per paper")
    ap.add_argument("--papers", help="comma-separated paper stems for --sample (default: all done gold papers)")
    ap.add_argument("--tag", default="j1", help="name of the judge experiment (folder under judge_runs/)")
    ap.add_argument("--backend", choices=list(BACKENDS), help="run the judge first; omit to score the cache only")
    ap.add_argument("--split", choices=["dev", "test", "all"], default="dev")
    ap.add_argument("--final", action="store_true", help="required to touch the test split")
    ap.add_argument("--force", action="store_true", help="re-run even if cached")
    ap.add_argument("-v", "--verbose", action="store_true", help="print every disagreement")
    a = ap.parse_args()

    if a.sample is not None:
        sample(a.sample, a.backend or "claude-code", a.papers.split(",") if a.papers else None)
        return 0
    if a.split != "dev" and not a.final:
        print("The test split is for ONE final run. Add --final when you are done editing the prompt.")
        return 1
    items = [i for i in load_items() if i.get("verdict") in ("PASS", "FAIL") and (a.split == "all" or i.get("split") == a.split)]
    if not items:
        print("no labelled items for this split. Run --sample, then fill in `verdict` (PASS/FAIL) in judge_data/items.json")
        return 1
    if a.backend:
        run_judge(a.tag, a.backend, items, a.force)
    score(a.tag, items, a.split, a.verbose)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
