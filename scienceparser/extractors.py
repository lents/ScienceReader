"""The model seam - the only place a provider is named (same idea as IVisionExtractor in the C# harness)."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Protocol

from .models import Extraction, EXTRACTION_SCHEMA, INSTRUCTIONS


class Extractor(Protocol):
    def extract(self, text: str, source: str) -> Extraction: ...


class FakeExtractor:
    """Offline: replays <source>.model.json (a captured model answer). Lets the demo run without a key."""

    def extract(self, text: str, source: str) -> Extraction:
        canned = Path(source).with_suffix(".model.json")
        return Extraction.from_model_json(json.loads(canned.read_text(encoding="utf-8")))


class ClaudeCodeExtractor:
    """Uses the local `claude -p` CLI, i.e. your Claude Code login (Pro/Max) - no API key needed.

    Everything goes through stdin (instructions + schema + paper) to avoid Windows quoting problems;
    tools are disabled so the model can only answer, not touch files.
    """

    def __init__(self, model: str | None = None):
        self.exe = shutil.which("claude") or "claude"
        self.model = model or os.environ.get("SCIENCE_MODEL")

    def extract_raw(self, text: str) -> dict:
        prompt = (f"{INSTRUCTIONS}\n\nReturn ONLY a JSON object (no prose, no code fences) matching this JSON schema:\n"
                  f"{json.dumps(EXTRACTION_SCHEMA)}\n\n<paper>\n{text}\n</paper>")
        cmd = [self.exe, "-p", "--output-format", "json", "--tools", "", "--no-session-persistence"]
        if self.model:
            cmd += ["--model", self.model]
        p = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8", timeout=600)
        if p.returncode != 0:
            raise RuntimeError(f"claude CLI failed: {p.stderr.strip() or p.stdout.strip()}")
        out = json.loads(p.stdout)
        if out.get("is_error"):
            raise RuntimeError(f"claude CLI error: {out.get('result')}")
        body = out["result"].strip()
        body = re.sub(r"^```(?:json)?\s*|\s*```$", "", body)
        return json.loads(body)

    def extract(self, text: str, source: str) -> Extraction:
        return Extraction.from_model_json(self.extract_raw(text))


class ClaudeExtractor:
    def __init__(self, model: str | None = None):
        import anthropic
        self.client = anthropic.Anthropic()
        self.model = model or os.environ.get("SCIENCE_MODEL", "claude-opus-5-5")

    def extract_raw(self, text: str) -> dict:
        r = self.client.messages.create(
            model=self.model,
            max_tokens=8000,
            system=INSTRUCTIONS,
            messages=[{"role": "user", "content": f"<paper>\n{text}\n</paper>"}],
            output_config={"format": {"type": "json_schema", "schema": EXTRACTION_SCHEMA}},
        )
        if r.stop_reason == "refusal":
            raise RuntimeError("model refused")
        return json.loads(next(b.text for b in r.content if b.type == "text"))

    def extract(self, text: str, source: str) -> Extraction:
        return Extraction.from_model_json(self.extract_raw(text))
