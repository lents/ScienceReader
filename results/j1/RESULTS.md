# Judge j1: first real run on dev (step 6)

Command: `.venv\Scripts\python judge.py --tag j1 --backend claude-code -v` (run twice, see below).
Backend: claude-code. Judge prompt: `judge_prompt.md` as saved here (four-part Russian claim, before any edits).
Cache of raw judge answers: `judge_runs/j1/` (32 files).

## Run log

**Run 1.** 32 items to run, 0 cached. 25 got a verdict; 7 failed with a JSON parse error ("Expecting ',' delimiter"). Cause: the judge wrote unescaped double quotes inside the `reasoning` string.

Fix (in `judge.py`, saved here): a lenient `parse_answer` that recovers reasoning and verdict by position, and a format instruction asking the judge not to use double quotes in reasoning. The criteria in `judge_prompt.md` were not changed.

**Run 2.** Same command, same tag. 25 cached, 7 run, all 7 returned PASS:
2608.07852v2-1, 2608.07852v2-2, 2608.17981v3-2, 2608.17981v3-3, 2608.31036v1-1, 2609.12303v1-1, 2609.15818v2-1.

Note: the 25 items from run 1 were judged with the old format wording, the 7 from run 2 with the new one. The criteria were identical.

## Final scores (all 32 items, split=dev, 95% Wilson intervals)

```
human FAIL: 2   human PASS: 30
                judge FAIL   judge PASS
  human FAIL          1           1
  human PASS          3          27

TPR  (real FAILs the judge caught)     1/2   =  50%  [9%-91%]
TNR  (real PASSes the judge let by)   27/30  =  90%  [74%-97%]
raw agreement  28/32  =  88%  [72%-95%]
origin=model: real FAILs 2, caught 1; real PASSes 30, let by 27
```

Before the 7 reruns (25 items): TPR 1/2 = 50% [9%-91%], TNR 20/23 = 87% [68%-95%], agreement 21/25 = 84% [65%-94%].
The 7 added items were all human PASS and judge PASS, so TPR did not move; TNR and agreement rose and the intervals narrowed.

## Disagreements (human vs judge), unchanged by the rerun

1. **2608.07852v2-3**: human PASS / judge FAIL. Human reason empty. The judge's own reasoning says the claim matches the abstract and Section 3.4.3 exactly, so the FAIL looks inconsistent with its reasoning. Check `judge_runs/j1/2608.07852v2-3.json`.
2. **2608.17981v3-1**: human PASS / judge FAIL. Human reason empty. Recirculation claim (training-free, deep layer into shallow layer, lower perplexity).
3. **2609.12303v1-2**: human FAIL / judge PASS. Human: it is wrong that there was no experiment; extrapolation was used, but real results were also calculated. The judge accepted the claim that byte models asymptotically overtake token models.
4. **2609.15818v2-3**: human PASS / judge FAIL. Human reason empty. Atria Dawn Preview claim (5 of 16 benchmarks); the judge checked it part by part.

## Caveats for the presentation

- Only 2 real FAILs in 32 items, so TPR still has an interval of 9%-91%. Say this aloud; do not quote 50% alone.
- Raw agreement (88%) is inflated by the PASS majority (30 of 32). A judge that always said PASS would score 94%.
- The TNR gain from 87% to 90% comes only from 7 extra PASS items, not from a better judge.
- 3 of 4 disagreements are the judge failing a claim the human passed. Before editing the prompt, decide for each who is right (step 6 of `webinar_3_prep.md`). If a human label is corrected, note "corrected after review" in `reason`.
- The test split was not looked at.

## Files saved with this result

- `items.json`: items and human labels as they were at the end of this run.
- `judge_prompt.md`: judge prompt used.
- `judge.py`: judge script with the lenient parser and the format instruction.
- `extraction_models.py`: the extraction prompt (INSTRUCTIONS) that produced the claims.
