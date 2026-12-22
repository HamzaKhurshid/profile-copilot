"""data/profile.json: everything fetched from GitHub, in one file. Only the backend reads it; the web page gets
its small public view from GET /api/v1/profile. It is written to a temp file and renamed, so a crash can never leave it half-written."""

import json
import os
import tempfile
from datetime import UTC, datetime

from app.config import PROFILE_FILE

INDEX_SCHEMA = 2  # bump when the index format changes; an older index is rebuilt once. Keep equal to scripts/common.py


def read_profile() -> dict | None:
    try:
        return json.loads(PROFILE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_profile(data: dict) -> None:
    PROFILE_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=PROFILE_FILE.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2, ensure_ascii=False)
        os.replace(tmp, PROFILE_FILE)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
