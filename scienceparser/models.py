from __future__ import annotations

from dataclasses import dataclass, field, asdict


@dataclass
class Result:
    """A claimed number with the verbatim sentence it came from."""
    name: str
    value: str | None
    quote: str | None


@dataclass
class Flag:
    field: str
    reason: str
    severity: str = "review"  # review | critical


@dataclass
class Extraction:
    # filled by the model
    title: str | None = None
    authors: list[str] = field(default_factory=list)
    year: int | None = None
    doi: str | None = None
    journal: str | None = None
    sample_size: str | None = None
    main_result: str | None = None
    results: list[Result] = field(default_factory=list)
    # filled by the reader (deterministic, no model)
    sections: list[str] = field(default_factory=list)
    tables: int = 0
    # filled by the validator
    confidence: float = 0.0
    checks: list[str] = field(default_factory=list)
    needs_review: list[Flag] = field(default_factory=list)
    # filled by the human
    reviewed: bool = False
    audit: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_model_json(d: dict) -> "Extraction":
        e = Extraction()
        for k in ("title", "authors", "year", "doi", "journal", "sample_size", "main_result"):
            if d.get(k) is not None:
                setattr(e, k, d[k])
        e.results = [Result(**r) for r in d.get("results", [])]
        return e


def _s():
    return {"type": ["string", "null"]}


# JSON schema handed to the model. Every field is nullable: "not in the paper" is a valid answer.
EXTRACTION_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["title", "authors", "year", "doi", "journal", "sample_size", "main_result", "results"],
    "properties": {
        "title": _s(),
        "authors": {"type": "array", "items": {"type": "string"}},
        "year": {"type": ["integer", "null"]},
        "doi": _s(),
        "journal": _s(),
        "sample_size": _s(),
        "main_result": _s(),
        "results": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["name", "value", "quote"],
                "properties": {"name": {"type": "string"}, "value": _s(), "quote": _s()},
            },
        },
    },
}

INSTRUCTIONS = (
    "Extract metadata and key numeric results from the scientific paper text.\n"
    "Rules: copy values exactly as written (do not round, reformat or recompute numbers). "
    "For every entry in `results` give `quote` - a sentence copied verbatim from the paper that contains the value. "
    "`value` is ONE number copied as written, with its unit/percent sign (e.g. '4.1B', '71.4%'), never a phrase, range or computed ratio; "
    "give one result per number and quote the single sentence (or table caption) it appears in - do not merge passages. "
    "`sample_size` must be copied verbatim from the paper too (a single sentence or phrase, never a summary). "
    "`main_result` is the exception: it is a short structured summary in Russian, written as four labelled parts on separate lines:\n"
    "Главное: one sentence with the key takeaway/conclusion of the paper, including its main limitation or caveat if the paper states one.\n"
    "ЧТО сделали: one or two sentences - what the authors did (method, object of study, scope).\n"
    "ЧТО получили: one or two sentences with the main findings; every number must be copied exactly as written in the paper "
    "(no rounding or recomputing) and must be present in the text. Give 1-3 of the most important numbers, with what they measure and the comparison/baseline.\n"
    "ПОЧЕМУ это важно: one or two sentences on the significance, and the limits stated by the authors. "
    "Technical terms may be briefly explained in parentheses on first use. Use only what the paper states: no outside knowledge, no hype, no invented claims. "
    "Keep model/dataset names and standard abbreviations in their original form.\n"
    "If a field is not stated in the paper, return null. Never guess."
)
