"""Atomic JSON handoffs on the shared Docker volume (one writer per file)."""

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
STATE_DIR = Path(os.environ.get("STATE_DIR", ROOT / "runtime"))


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def write_json(path: Path, value: Any) -> None:
    """Readers see either the previous complete file or the next complete file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".pending-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as handle:
            json.dump(value, handle, separators=(",", ":"), allow_nan=False)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, 0o666)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def farm_config() -> dict:
    return read_json(ROOT / "common" / "farm.json")


def default_control() -> dict:
    return {"paused": False, "scenarios": {zone["id"]: "normal" for zone in farm_config()["zones"]}}


def age_seconds(timestamp: str | None) -> float | None:
    if not timestamp:
        return None
    try:
        return max(
            0,
            (
                datetime.now(timezone.utc) - datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
            ).total_seconds(),
        )
    except (ValueError, TypeError):
        return None
