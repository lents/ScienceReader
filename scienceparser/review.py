"""Human-in-the-loop: walk through flagged fields, accept / edit / null each, keep an audit trail."""
from __future__ import annotations

from datetime import datetime

from .models import Extraction


def _result(e: Extraction, f: str):
    return e.results[int(f[f.index("[") + 1:f.index("]")])] if f.startswith("results[") else None


def _get(e: Extraction, f: str):
    r = _result(e, f)
    return r.value if r else getattr(e, f)


def _set(e: Extraction, f: str, v) -> None:
    r = _result(e, f)
    if r:
        r.value = v
    elif f == "year":
        e.year = int(v) if v else None
    else:
        setattr(e, f, v)


def review(e: Extraction, ask=input) -> Extraction:
    pending = list(e.needs_review)
    if not pending:
        print("Nothing to review.")
        return e
    print(f"\n{len(pending)} item(s) need a human.  [Enter]=accept as is | e=edit | n=set null\n")
    for fl in pending:
        field_name = fl.field.split(" ")[0]
        print(f"  ! {fl.field}  ({fl.severity}): {fl.reason}")
        r = _result(e, field_name)
        if r and r.quote:
            print(f"    quote:   {r.quote!r}")
        print(f"    current: {_get(e, field_name)!r}")
        a = ask("    > ").strip().lower()
        before = _get(e, field_name)
        if a == "e":
            _set(e, field_name, ask("    new value: ").strip())
            action = "edited"
        elif a == "n":
            _set(e, field_name, None)
            action = "nulled"
        else:
            action = "accepted"
        e.audit.append({"field": fl.field, "reason": fl.reason, "action": action,
                        "before": before, "after": _get(e, field_name),
                        "at": datetime.now().isoformat(timespec="seconds")})
    e.reviewed = True
    return e
