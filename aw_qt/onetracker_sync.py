"""OneTracker background sync worker for aw-qt."""
import hashlib
import logging
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import uuid4

import requests
from PyQt6.QtCore import QThread, pyqtSignal

logger = logging.getLogger(__name__)

AW_TOKEN = "aw_5e3340a6376d4edba30dee148ab6720d83c1d28a2de7a59feb63d30a5d67921d5a24a104c5e73c7f16a513b3ba820c50"
BASE_URL = "https://onetracker-preprod.onedocs.ai"
SYNC_INTERVAL_MS = 5 * 60 * 1000  # 5 dakika
LOOKBACK_HOURS = 24

BROWSER_APPS = {
    "chrome", "firefox", "safari", "edge", "opera", "brave", "chromium",
    "google chrome", "microsoft edge",
}


# ---------------------------------------------------------------------------
# Sync logic
# ---------------------------------------------------------------------------

def _build_afk_intervals(afk_events: list) -> list:
    intervals = []
    for e in afk_events:
        start = e.timestamp
        dur = e.duration if isinstance(e.duration, timedelta) else timedelta(seconds=e.duration)
        intervals.append((start, start + dur, e.data.get("status", "not-afk")))
    return sorted(intervals, key=lambda x: x[0])


def _active_passive(event_start, event_end, afk_intervals) -> tuple:
    active = passive = 0.0
    for afk_start, afk_end, status in afk_intervals:
        if afk_end <= event_start:
            continue
        if afk_start >= event_end:
            break
        ol_start = max(event_start, afk_start)
        ol_end = min(event_end, afk_end)
        if ol_start < ol_end:
            secs = (ol_end - ol_start).total_seconds()
            if status == "not-afk":
                active += secs
            else:
                passive += secs
    total = (event_end - event_start).total_seconds()
    passive += max(0.0, total - active - passive)
    return round(active, 2), round(passive, 2)


def _build_titles(events, afk_intervals) -> list:
    agg: dict = defaultdict(lambda: {"duration": 0.0, "active": 0.0, "passive": 0.0})
    for e in events:
        title = e.data.get("title", "(no title)")
        dur = e.duration if isinstance(e.duration, timedelta) else timedelta(seconds=e.duration)
        act, pas = _active_passive(e.timestamp, e.timestamp + dur, afk_intervals)
        agg[title]["duration"] += dur.total_seconds()
        agg[title]["active"] += act
        agg[title]["passive"] += pas
    return [
        {"title": t, "duration": round(d["duration"], 2),
         "activeDuration": round(d["active"], 2), "passiveDuration": round(d["passive"], 2)}
        for t, d in agg.items()
    ]


def _activity_type(app_name: str) -> str:
    return "web" if app_name.lower() in BROWSER_APPS else "app"


def _build_group(date_str: str, day_events: list, afk_intervals: list) -> dict:
    apps: dict = defaultdict(list)
    for e in day_events:
        apps[e.data.get("app", "unknown")].append(e)

    activities = []
    for app_name, evts in apps.items():
        earliest = min(e.timestamp for e in evts)
        activities.append({
            "activityId": str(uuid4()),
            "name": app_name,
            "type": _activity_type(app_name),
            "titles": _build_titles(evts, afk_intervals),
            "source": "auto",
            "originalTimestamp": earliest.isoformat(),
            "category": None,
        })

    total_dur = sum(sum(t["duration"] for t in a["titles"]) for a in activities)
    billable = sum(sum(t["activeDuration"] for t in a["titles"]) for a in activities)
    return {
        "groupId": str(uuid4()),
        "activityDate": date_str,
        "department": "Diğer",
        "createdAt": datetime.now(timezone.utc).isoformat(),
        "totalDuration": round(total_dur, 2),
        "billableDuration": round(billable, 2),
        "activityCount": len(activities),
        "activities": activities,
    }


def sync_once(email: str) -> None:
    """Fetch AW events and POST to OneTracker."""
    from aw_client import ActivityWatchClient  # type: ignore

    awc = ActivityWatchClient("aw-onetracker-sync", testing=False)
    now = datetime.now(timezone.utc)
    start = now - timedelta(hours=LOOKBACK_HOURS)
    hostname = awc.client_hostname

    try:
        window_events = awc.get_events(
            f"aw-watcher-window_{hostname}", start=start, end=now, limit=-1
        )
    except Exception as exc:
        logger.warning("Cannot fetch window events: %s", exc)
        return

    if not window_events:
        logger.info("No window events in last %dh, skipping sync.", LOOKBACK_HOURS)
        return

    try:
        afk_events = awc.get_events(
            f"aw-watcher-afk_{hostname}", start=start, end=now, limit=-1
        )
    except Exception:
        afk_events = []

    afk_intervals = _build_afk_intervals(afk_events)
    by_date: dict = defaultdict(list)
    for e in window_events:
        by_date[e.timestamp.astimezone().date().isoformat()].append(e)

    groups = [_build_group(d, evts, afk_intervals) for d, evts in sorted(by_date.items())]

    dedupe_key = hashlib.sha256(
        f"{email}:{hostname}:{start.isoformat()}:{now.isoformat()}".encode()
    ).hexdigest()

    payload = {
        "userId": email,
        "submission": {
            "userId": email,
            "submissionId": str(uuid4()),
            "hostname": hostname,
            "submittedAt": now.isoformat(),
            "dateRange": {"start": start.isoformat(), "end": now.isoformat()},
            "groups": groups,
            "cancelledActivities": [],
            "metadata": {
                "version": 1,
                "syncedDevices": [hostname],
                "lastModifiedAt": now.isoformat(),
                "lastModifiedBy": "aw-onetracker-sync",
            },
            "dedupeKey": dedupe_key,
        },
    }

    try:
        resp = requests.post(
            f"{BASE_URL}/api/submissions",
            json=payload,
            headers={
                "Authorization": f"Bearer {AW_TOKEN}",
                "Content-Type": "application/json",
            },
            timeout=30,
        )
        resp.raise_for_status()
        result = resp.json()
        logger.info(
            "OneTracker sync OK: %s groups, %s activities",
            result.get("groupCount", len(groups)),
            result.get("activityCount", 0),
        )
    except requests.exceptions.HTTPError as exc:
        logger.error("OneTracker API error: %s — %s", exc, exc.response.text if exc.response else "")
    except requests.exceptions.RequestException as exc:
        logger.error("OneTracker request failed: %s", exc)


# ---------------------------------------------------------------------------
# QThread worker
# ---------------------------------------------------------------------------

class SyncWorker(QThread):
    """Runs sync_once every SYNC_INTERVAL_MS in a background thread."""

    sync_done = pyqtSignal(str)   # emits status message
    sync_error = pyqtSignal(str)  # emits error message

    def __init__(self, email: str, parent=None) -> None:
        super().__init__(parent)
        self._email = email
        self._running = True

    def run(self) -> None:
        logger.info("SyncWorker started for %s", self._email)
        while self._running:
            try:
                sync_once(self._email)
                self.sync_done.emit(f"Sync OK ({self._email})")
            except Exception as exc:
                logger.exception("SyncWorker error")
                self.sync_error.emit(str(exc))
            # wait SYNC_INTERVAL_MS in small chunks so stop() is responsive
            for _ in range(SYNC_INTERVAL_MS // 1000):
                if not self._running:
                    break
                self.msleep(1000)

    def stop(self) -> None:
        self._running = False
        self.quit()
        self.wait(5000)
        logger.info("SyncWorker stopped")
