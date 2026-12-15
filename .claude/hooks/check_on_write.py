"""PostToolUse hook: whenever the agent writes agent_out/<name>.json, run the validator on it.

This is what makes the check mandatory: the skill only *tells* the agent to run check.py,
the hook runs it regardless. Exit code 2 sends stderr back to the agent as feedback.
The paper is looked up as samples/<name>.pdf or samples/<name>.txt.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # .claude/hooks/check_on_write.py -> repo root
CHECK = ROOT / ".claude" / "skills" / "extract-paper" / "scripts" / "check.py"


def main() -> int:
    sys.stdin.reconfigure(encoding="utf-8")
    try:
        event = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    out = Path((event.get("tool_input") or {}).get("file_path") or "")
    if out.parent.name != "agent_out" or out.suffix != ".json":
        return 0  # not an extraction result: nothing to check

    paper = next((p for p in (ROOT / "samples" / (out.stem + ext) for ext in (".pdf", ".txt")) if p.exists()), None)
    if paper is None:
        print(f"[hook] no samples/{out.stem}.pdf or .txt: cannot validate {out.name}", file=sys.stderr)
        return 2

    r = subprocess.run([sys.executable, str(CHECK), str(paper), str(out)],
                       capture_output=True, text=True, encoding="utf-8")
    if r.returncode == 0:
        return 0
    sys.stderr.write("[hook] validator found critical problems, fix them from the paper:\n" + r.stdout + r.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
