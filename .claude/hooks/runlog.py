"""Shared helpers for the run-record hooks: where the log lives and how to write to it."""

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

SECRET = re.compile(
    r"(?i)((?:password|passwd|secret|token|api[_-]?key|authorization)\s*[=:]\s*|bearer\s+)\S+"
    r"|\b(?:gh[pousr]_|sk-|xox[abp]-|AKIA)[A-Za-z0-9_\-]{8,}"
)


def project_dir():
    return Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())


def log_path(session_id):
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", session_id or "unknown")
    return project_dir() / ".agent-runs" / f"{safe}.jsonl"


def redact(text, limit=500):
    text = SECRET.sub(lambda m: (m.group(1) or "") + "[REDACTED]", str(text))
    return text if len(text) <= limit else text[:limit] + "…"


def append(session_id, record):
    path = log_path(session_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), **record}
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    return path
