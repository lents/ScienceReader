from __future__ import annotations

from .extractors import Extractor
from .models import Extraction, Flag
from .reader import clip, read_document
from .validator import validate


def run(path: str, extractor: Extractor, max_chars: int | None = None) -> tuple[Extraction, str]:
    text, sections, tables = read_document(path)
    for_model, clipped = clip(text, max_chars) if max_chars else clip(text)
    e = extractor.extract(for_model, path)
    e.sections, e.tables = sections, tables
    validate(e, text)  # always against the FULL text
    if clipped:
        msg = (f"long document: model saw only the first {len(for_model):,} of {len(text):,} characters; "
               "later sections (results, tables) were not analysed")
        print(f"  WARNING: {msg}")
        e.needs_review.insert(0, Flag("document", msg, "critical"))
        e.confidence = min(e.confidence, 0.6)
    return e, text
