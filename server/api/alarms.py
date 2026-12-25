"""The alarms his PC and his phone share. Each rings by itself; this only passes on what was set.

A device sends every row it knows and gets back the newest of each, so one that was off catches up by itself.
"changed" is when a row was changed, in milliseconds. What the keys stand for:

  "wake"         how his calendar wakes him: {"on", "before", "free", "skip"}
  "mornings"     when that is: {"days": [["2026-12-24", 420, "Class at 08:00"], ...]}, worked out by the phone
  "quiet <key>"  that alarm was stopped, or snoozed until then: {"gone": true, "until": milliseconds or null}
  any other      an alarm: {"minute", "days", "label", "on", "date"}, or {"gone": true} once it was deleted
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request

from ..auth.api import require_session

MOST = 500  # rows
LONGEST = 4000  # characters in one of them
KEPT = 30 * 24 * 3600 * 1000  # so long a row that is gone is remembered, for a device that was off

router = APIRouter(prefix="/api/alarms", tags=["alarms"], dependencies=[Depends(require_session)])
_lock = threading.Lock()


@router.post("", summary="Swap alarms: send every row this device knows, get the newest of each")
def swap(rows: dict[str, dict], request: Request) -> dict[str, dict]:
    for key, row in rows.items():
        if type(row.get("changed")) is not int or not 0 < len(key) <= 80 or len(json.dumps(row)) > LONGEST:
            raise HTTPException(status_code=422, detail="that is not an alarm")
    path, now = Path(request.app.state.settings.data_dir) / "shared_alarms.json", int(time.time() * 1000)  # alarms.json beside it is the window's own
    with _lock:
        try:
            kept = json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):  # a broken file mends itself: the devices bring everything back
            kept = {}
        new = dict(kept)
        for key, row in rows.items():
            if row["changed"] > new.get(key, {}).get("changed", -1):
                new[key] = {**row, "changed": min(row["changed"], now)}  # a clock that runs ahead must not win for ever
        new = {key: row for key, row in new.items() if not row.get("gone") or row["changed"] > now - KEPT}
        if len(new) > MOST:
            raise HTTPException(status_code=413, detail="too many alarms")
        if new != kept:
            path.parent.mkdir(parents=True, exist_ok=True)
            part = path.with_suffix(".part")
            part.write_text(json.dumps(new), encoding="utf-8")
            part.replace(path)
    return new
