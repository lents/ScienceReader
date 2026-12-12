# ScienceReader (MVP)

Parser for scientific papers: PDF/text -> metadata, sections, key numbers -> **validation against the source text** -> human review -> JSON.
Same seams as `docextraction-harness` (swappable model class, validator that owns confidence, review step), in Python.

```bash
.venv\Scripts\python parse.py samples\paper_demo.txt            # offline, replays captured model answer
.venv\Scripts\python parse.py samples\paper_demo.txt --review   # + human-in-the-loop on flagged fields
.venv\Scripts\python parse.py paper.pdf --claude-code           # real PDF + your Claude Code login (Max/Pro), no API key;
                                                                # run from a normal terminal, not inside Claude Code
.venv\Scripts\python parse.py paper.pdf --live                  # real PDF + Anthropic API (ANTHROPIC_API_KEY, billed separately from Max)
.venv\Scripts\python demo_sampling.py abstract.txt              # webinar slide 14: 5 runs, which fields differ
```

The offline sample reproduces the webinar hook: the model "extracts" `p = 0.16` from a sentence that says `0.016`.
The validator catches it (value not in its own quote), the reviewer sees the quote and fixes it, the audit trail is kept.

## What is deterministic vs model
| Step | Who |
|---|---|
| Text, section headings, table count (pymupdf) | code |
| title/authors/year/DOI/sample size/results + verbatim quote (nullable fields) | model (`extractors.py`) |
| Quote verbatim in text, value in quote, whole-number match, DOI format, required fields, confidence | code (`validator.py`) |
| Accept / edit / null flagged fields, audit trail | human (`review.py`) |

## Not in the MVP
Tables/formulas extraction (webinar: December), scanned PDFs (needs OCR/vision), eval set + GROBID comparison (episode 2), web UI for review.
