"""Episode 2: score the parser against a hand-labelled gold set.

  python eval.py --init samples/a.pdf samples/b.pdf        # create empty gold/<stem>.json templates
  python eval.py --backend claude-code --tag opus-v1        # run the parser on every gold paper, cache, then score
  python eval.py --tag opus-v1                              # score cached predictions only (no model calls; safe on air)
  python eval.py --tag grobid --only title,authors,year,doi # score another tool's output dropped in eval_runs/grobid/

Gold file: gold/<stem>.json (see gold/GUIDE.md). Predictions: eval_runs/<tag>/<stem>.json (= parse.py output).
Only gold files with "done": true are scored.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

from scienceparser.reader import read_document
from scienceparser.validator import norm, squash

sys.stdout.reconfigure(encoding="utf-8")

GOLD, RUNS, PAPERS = Path("gold"), Path("eval_runs"), Path("samples")
SCALARS = ["title", "authors", "year", "doi", "journal", "sample_size"]
TEMPLATE = {
    "done": False, "split": "dev",
    "title": None, "authors": [], "year": None, "doi": None, "journal": None, "sample_size": None,
    "results": [{"value": "", "what": ""}], "also_ok": [], "notes": "",
}
ERRORS = {"wrong", "hallucinated", "missed"}


# ---------- normalisation / comparison ----------
def key(s) -> str:
    return re.sub(r"[^\w]+", "", norm(str(s)))


def surname(a: str) -> str:
    a = a.strip()
    if "," in a:
        return key(a.split(",")[0])
    parts = a.split()
    return key(parts[-1]) if parts else ""


def nums(s) -> set[str]:
    return {n.replace(",", "").rstrip(".") for n in re.findall(r"\d[\d,]*\.?\d*", str(s))}


def vkey(v) -> str:
    """Key for comparing numbers: ignore spaces, a leading '*' (PDF footnote mark) and a trailing '×' (speed-up factor)."""
    return norm(str(v)).replace(" ", "").lstrip("*").rstrip("×")


def empty(v) -> bool:
    return v in (None, "", [])


def same(field: str, p, g) -> bool:
    if field == "authors":
        return {surname(a) for a in p} == {surname(a) for a in g}
    if field == "year":
        return int(p) == int(g)
    if field == "journal":
        a, b = key(p), key(g)
        return a == b or a in b or b in a
    if field == "sample_size":
        pn, gn = nums(p), nums(g)
        return pn == gn if gn else key(p) == key(g)
    return key(p) == key(g)


def judge(field: str, p, g) -> str:
    if empty(g) and empty(p):
        return "correct_null"
    if empty(g):
        return "hallucinated"
    if empty(p):
        return "missed"
    return "correct" if same(field, p, g) else "wrong"


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 0.0
    p, d = k / n, 1 + z * z / n
    c, m = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (c - m) / d, (c + m) / d


def pct(k: int, n: int) -> str:
    if n == 0:
        return "   n/a"
    lo, hi = wilson(k, n)
    return f"{k:>3}/{n:<3} = {k / n:4.0%}  [{lo:.0%}-{hi:.0%}]"


# ---------- gold ----------
def find_paper(stem: str) -> Path | None:
    for ext in (".pdf", ".txt"):
        p = PAPERS / (stem + ext)
        if p.exists():
            return p
    return None


def lint(stem: str, g: dict, text: str) -> None:
    """Catch annotation typos: every gold value must literally occur in the paper."""
    src, ssrc = norm(text), squash(text)

    def warn(m: str) -> None:
        print(f"  LINT {stem}: {m}")

    if g.get("title") and squash(g["title"]) not in ssrc:
        warn("title not found in text")
    if g.get("doi") and squash(g["doi"]) not in ssrc:
        warn("doi not found in text")
    for r in g.get("results", []):
        v = norm(r["value"])
        if not re.search(rf"(?<![\d.,]){re.escape(v)}(?!\d)", src):
            warn(f"result '{r['value']}' not found as a whole number in text")


def init_templates(paths: list[str]) -> None:
    GOLD.mkdir(exist_ok=True)
    for p in paths:
        dest = GOLD / (Path(p).stem + ".json")
        if dest.exists():
            print(f"  exists, skipped: {dest}")
            continue
        dest.write_text(json.dumps(TEMPLATE, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"  created {dest}")


# ---------- prediction ----------
def predict(tag: str, backend: str, force: bool, papers: list[tuple[str, Path]]) -> None:
    from scienceparser.extractors import ClaudeCodeExtractor, ClaudeExtractor, FakeExtractor
    from scienceparser.pipeline import run
    ex = {"fake": FakeExtractor, "claude-code": ClaudeCodeExtractor, "api": ClaudeExtractor}[backend]()
    (RUNS / tag).mkdir(parents=True, exist_ok=True)
    for stem, path in papers:
        dest = RUNS / tag / (stem + ".json")
        if dest.exists() and not force:
            print(f"  cached  {stem}")
            continue
        print(f"  running {stem} ...", flush=True)
        try:
            e, _ = run(str(path), ex)
        except Exception as exc:  # one bad paper must not kill the batch
            print(f"  FAILED  {stem}: {exc}")
            continue
        dest.write_text(json.dumps(e.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")


# ---------- scoring ----------
def score(tag: str, papers: list[tuple[str, Path]], fields: list[str], split: str, verbose: bool) -> None:
    outcomes: dict[str, Counter] = {f: Counter() for f in fields}
    items: list[dict] = []          # for validator-as-classifier
    docs: list[dict] = []           # for calibration
    tp_res = n_pred_res = hit_gold = n_gold = 0
    unmatched: list[str] = []

    for stem, path in papers:
        pf = RUNS / tag / (stem + ".json")
        if not pf.exists():
            print(f"  no prediction for {stem}, skipped")
            continue
        g = json.loads((GOLD / (stem + ".json")).read_text(encoding="utf-8"))
        p = json.loads(pf.read_text(encoding="utf-8"))
        flags = p.get("needs_review", [])
        doc_items = []

        for f in fields:
            if f == "results":
                continue
            o = judge(f, p.get(f), g.get(f))
            outcomes[f][o] += 1
            bad = o in ERRORS
            fl = [x for x in flags if x["field"] == f]
            doc_items.append({"bad": bad, "flag": bool(fl), "crit": any(x["severity"] == "critical" for x in fl)})
            if verbose and bad:
                print(f"  {stem:20} {f:12} {o:12} pred={p.get(f)!r} gold={g.get(f)!r}")

        if "results" in fields:
            gold_vals = {vkey(r["value"]) for r in g.get("results", []) if r.get("value")}
            ok_vals = gold_vals | {vkey(x) for x in g.get("also_ok", [])}
            pred_vals = set()
            for i, r in enumerate(p.get("results", [])):
                if r.get("value") is None:
                    continue
                v = vkey(r["value"])
                pred_vals.add(v)
                good = v in ok_vals
                n_pred_res += 1
                tp_res += good
                fl = [x for x in flags if x["field"].startswith(f"results[{i}]")]
                doc_items.append({"bad": not good, "flag": bool(fl), "crit": any(x["severity"] == "critical" for x in fl)})
                if not good:
                    unmatched.append(f"{stem}: {r['name']} = {r['value']}   | {str(r.get('quote'))[:90]}")
            n_gold += len(gold_vals)
            hit_gold += len(gold_vals & pred_vals)

        items += doc_items
        if doc_items:
            docs.append({"stem": stem, "conf": p.get("confidence", 0.0),
                         "acc": sum(not x["bad"] for x in doc_items) / len(doc_items),
                         "clean": not any(x["bad"] for x in doc_items)})

    n_docs = len(docs)
    print(f"\n=== {tag}: {n_docs} papers, split={split} (95% Wilson intervals) ===\n")
    print(f"{'field':12} {'accuracy':28} {'hallucinated':>13} {'missed':>7} {'wrong':>6}")
    for f in fields:
        if f == "results":
            continue
        c = outcomes[f]
        n = sum(c.values())
        print(f"{f:12} {pct(c['correct'] + c['correct_null'], n):28} "
              f"{c['hallucinated']:>13} {c['missed']:>7} {c['wrong']:>6}")
    if "results" in fields:
        print(f"\nresults (numbers)   precision {pct(tp_res, n_pred_res)}")
        print(f"                    recall    {pct(hit_gold, n_gold)}   (recall = headline numbers from gold that the model found)")

    print("\n--- Validator as an error detector (positive = 'flagged') ---")
    for name, pred in (("any flag", lambda x: x["flag"]), ("critical only", lambda x: x["crit"])):
        tp = sum(x["bad"] and pred(x) for x in items)
        fp = sum((not x["bad"]) and pred(x) for x in items)
        fn = sum(x["bad"] and not pred(x) for x in items)
        print(f"{name:14} caught errors {pct(tp, tp + fn)} | useful flags {pct(tp, tp + fp)} | missed errors: {fn}")

    print("\n--- Calibration: does confidence mean accuracy? ---")
    print(f"{'confidence':12} {'papers':>6} {'mean conf':>10} {'mean item acc':>14} {'error-free papers':>18}")
    for lo, hi in ((0, .7), (.7, .85), (.85, .95), (.95, 1.01)):
        b = [d for d in docs if lo <= d["conf"] < hi]
        if b:
            print(f"{lo:.2f}-{min(hi, 1):.2f}   {len(b):>6} {sum(d['conf'] for d in b) / len(b):>10.2f} "
                  f"{sum(d['acc'] for d in b) / len(b):>14.2f} {sum(d['clean'] for d in b):>10}/{len(b)}")
    if docs:
        print(f"{'overall':12} {n_docs:>6} {sum(d['conf'] for d in docs) / n_docs:>10.2f} "
              f"{sum(d['acc'] for d in docs) / n_docs:>14.2f} {sum(d['clean'] for d in docs):>10}/{n_docs}")

    if unmatched:
        print("\n--- Model numbers NOT in gold (value/also_ok). Real errors, or correct numbers you did not list? ---")
        print("    If correct: add to that paper's also_ok and re-run. Do this ONLY after the blind headline labelling.")
        for u in unmatched:
            print("  ", u)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--init", nargs="+", metavar="PAPER", help="create gold templates for these papers")
    ap.add_argument("--init-all", action="store_true", help="create gold templates for every PDF in --papers (existing files are kept)")
    ap.add_argument("--tag", default="run1", help="name of the experiment, folder under eval_runs/")
    ap.add_argument("--backend", choices=["fake", "claude-code", "api"], help="run the parser first; omit to score cache only")
    ap.add_argument("--force", action="store_true", help="re-run even if cached")
    ap.add_argument("--only", help="comma-separated fields to score (default: all)")
    ap.add_argument("--split", choices=["dev", "test", "all"], default="all")
    ap.add_argument("-v", "--verbose", action="store_true", help="print every field-level error")
    ap.add_argument("--papers", default="samples", help="folder with the PDFs")
    a = ap.parse_args()

    global PAPERS
    PAPERS = Path(a.papers)
    if a.init or a.init_all:
        targets = list(a.init or [])
        if a.init_all:
            targets += sorted(str(p) for p in PAPERS.glob("*.pdf"))
        init_templates(targets)
        return 0

    fields = a.only.split(",") if a.only else SCALARS + ["results"]
    papers = []
    for gf in sorted(GOLD.glob("*.json")):
        g = json.loads(gf.read_text(encoding="utf-8"))
        if not g.get("done"):
            print(f"  not done, skipped: {gf.stem}")
            continue
        if a.split != "all" and g.get("split", "dev") != a.split:
            continue
        path = find_paper(gf.stem)
        if path is None:
            print(f"  paper not found in {PAPERS}: {gf.stem}")
            continue
        lint(gf.stem, g, read_document(str(path))[0])
        papers.append((gf.stem, path))
    if not papers:
        print("no finished gold files (set \"done\": true). Start with: python eval.py --init samples/x.pdf")
        return 1
    if a.backend:
        predict(a.tag, a.backend, a.force, papers)
    score(a.tag, papers, fields, a.split, a.verbose)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
