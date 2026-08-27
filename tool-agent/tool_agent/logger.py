from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_lock = threading.Lock()
_log_path = Path("./logs/tool_calls.log")


def configure_logging(path: str | Path) -> None:
    global _log_path
    _log_path = Path(path)


def get_log_path() -> Path:
    return _log_path


def log_tool_call(tool_name: str, **payload: Any) -> None:
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "tool": tool_name,
        "payload": payload,
    }
    path = _log_path
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record, default=str)
    with _lock:
        with path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
