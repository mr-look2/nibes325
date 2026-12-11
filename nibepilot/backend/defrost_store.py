"""Read-only defrost monitoring. Times describe observations, never a schedule."""

from __future__ import annotations

from contextlib import closing
import math
from pathlib import Path
import sqlite3
import threading
import time
from typing import Any, Dict, Optional


def parse_defrost_state(value: Any) -> Optional[str]:
    text = str(value).strip().lower()
    return {
        "0": "off", "off": "off", "inactive": "off", "inaktiv": "off",
        "av": "off", "false": "off", "not defrosting": "off",
        "1": "active", "on": "active", "active": "active", "aktiv": "active",
        "true": "active", "defrosting": "active", "avfrostar": "active",
        "2": "passive", "passive": "passive", "passiv": "passive",
    }.get(text)


def parse_defrost_minutes(value: Any, unit: str = "min") -> Optional[float]:
    try:
        minutes = float(value)
    except (ValueError, TypeError):
        return None
    if isinstance(value, bool) or not math.isfinite(minutes) or minutes < 0:
        return None
    unit = str(unit or "min").strip().lower()
    if unit in ("s", "sec", "seconds", "sekunder"):
        minutes /= 60
    elif unit not in ("min", "minute", "minutes", "minuter"):
        return None
    # 65535 minutes is the u16 sentinel, not a 45-day schedule.
    return minutes if minutes < 65535 else None


class DefrostStore:
    """Keep the most recent cycle per sensor across process restarts.

    Missing reads / gaps invalidate the duration; they never end a cycle.
    Both active and passive phases belong to one continuous defrost cycle.
    """

    MAX_GAP_SECONDS = 180.0

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS defrost (
                source TEXT PRIMARY KEY, state TEXT, seen_at REAL,
                started_at REAL, start_known INTEGER, continuous INTEGER,
                last_started_at REAL, last_finished_at REAL,
                last_duration_seconds REAL, last_complete INTEGER
            )""")

    def observe(self, source: str, state: Optional[str], next_minutes: Optional[float] = None,
                now_ts: Optional[float] = None) -> Dict[str, Any]:
        now = time.time() if now_ts is None else float(now_ts)
        state = state if state in ("off", "active", "passive") else None
        result: Dict[str, Any] = {
            "state": state, "observed_at": now,
            "started_at": None, "last_started_at": None,
            "last_finished_at": None, "last_duration_seconds": None,
            "last_complete": None,
            "next_minutes": next_minutes if state not in ("active", "passive") else None,
        }
        if not source:
            return result
        with self._lock, closing(sqlite3.connect(self.path)) as conn, conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute("SELECT * FROM defrost WHERE source = ?", (source,)).fetchone()
            prev = dict(row) if row else {}
            started = prev.get("started_at")
            start_known = bool(prev.get("start_known"))
            continuous = bool(prev.get("continuous"))
            gap_ok = bool(row and 0 <= now - prev["seen_at"] <= self.MAX_GAP_SECONDS)
            last_started = prev.get("last_started_at")
            last_finished = prev.get("last_finished_at")
            last_duration = prev.get("last_duration_seconds")
            last_complete = prev.get("last_complete")
            active = state in ("active", "passive")
            if started is not None:
                continuous = continuous and gap_ok and state is not None
                if state == "off":
                    last_started = started if start_known else None
                    # The end is only bounded by adjacent live observations.
                    last_finished = now if gap_ok and prev.get("state") in ("active", "passive") else None
                    last_complete = bool(start_known and continuous and last_finished is not None)
                    last_duration = round(now - started, 1) if last_complete else None
                    started = None
                    start_known = False
                    continuous = False
            elif active:
                started = now
                start_known = bool(gap_ok and prev.get("state") == "off")
                continuous = True

            conn.execute("""INSERT OR REPLACE INTO defrost VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                         (source, state, now, started, start_known, continuous,
                          last_started, last_finished, last_duration, last_complete))
            result.update(
                started_at=started if active and start_known and continuous else None,
                last_started_at=last_started, last_finished_at=last_finished,
                last_duration_seconds=last_duration,
                last_complete=None if last_complete is None else bool(last_complete),
            )
        return result
