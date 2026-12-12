"""Deterministic PDF/text reading: full text, section headings, table count. No model involved."""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

HEADING = re.compile(
    r"^(?:\d+(?:\.\d+)*\.?\s+)?(abstract|introduction|background|related work|methods?|materials and methods|"
    r"results?|experiments?|evaluation|ablations?|discussion|conclusions?|limitations|references|acknowledg\w+)\.?\s*$", re.I)


MAX_MODEL_CHARS = 200_000  # ~60K tokens; longer documents (theses, surveys) only get their opening sent to the model


def clip(text: str, limit: int = MAX_MODEL_CHARS) -> tuple[str, bool]:
    """Cut at a paragraph boundary. Returns (text_for_model, was_clipped)."""
    if len(text) <= limit:
        return text, False
    cut = text.rfind("\n", 0, limit)
    return text[: cut if cut > limit * 0.8 else limit], True


def read_document(path: str) -> tuple[str, list[str], int]:
    p = Path(path)
    if p.suffix.lower() == ".pdf":
        import fitz  # pymupdf
        doc = fitz.open(p)
        text = "\n".join(page.get_text() for page in doc)
        tables = sum(len(page.find_tables().tables) for page in doc)
    else:
        text, tables = p.read_text(encoding="utf-8"), 0
    # NFKC folds ligatures (ﬁ -> fi); then undo end-of-line hyphenation so quotes can match verbatim.
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"(?<=[a-z])-\n(?=[a-z])", "", text)
    sections = [ln.strip() for ln in text.splitlines() if HEADING.match(ln.strip())]
    if "Abstract" not in sections and re.search(r"^abstract[.:\s]", text, re.I | re.M):
        sections.insert(0, "Abstract")  # arXiv style: heading is inline with the first sentence
    return text, sections, tables
