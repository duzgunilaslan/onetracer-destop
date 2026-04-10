#!/usr/bin/env python3
"""
Periodically syncs ActivityWatch data to OneTracker submission API.

Usage:
    # Interactive login (prompts for email/password):
    python scripts/aw_onetracker_sync.py

    # Login via CLI args:
    python scripts/aw_onetracker_sync.py --email admin@onedocs.com --password mypass

    # Login via env vars:
    ONETRACKER_EMAIL=admin@onedocs.com ONETRACKER_PASSWORD=mypass python scripts/aw_onetracker_sync.py

    # One-shot sync:
    python scripts/aw_onetracker_sync.py --once

    # Custom interval and lookback:
    python scripts/aw_onetracker_sync.py --interval 900 --lookback 12
"""

import argparse
import getpass
import hashlib
import logging
import os
import sys
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import requests
from aw_client import ActivityWatchClient
from aw_client.queries import browser_appnames

log = logging.getLogger("aw-onetracker-sync")

# Build a flat set of known browser app names (lowercased) for web/app classification
BROWSER_APPS: set = set()
for _names in browser_appnames.values():
    BROWSER_APPS.update(name.lower() for name in _names)

AUTH_BASE_URL = "https://karar-arama-auth-preprod.onedocs.ai"


# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------

def login(email: str, password: str) -> dict:
    """Login to Onedocs auth service and return token info."""
    url = f"{AUTH_BASE_URL}/api/v1/auth/login"
    resp = requests.post(url, json={"email": email, "password": password}, timeout=30)
    if resp.status_code == 422:
        sys.exit(f"ERROR: Invalid login data: {resp.json()}")
    resp.raise_for_status()
    data = resp.json()
    log.info("Login successful for %s", email)
    return {
        "access_token": data["access_token"],
        "refresh_token": data.get("refresh_token"),
        "token_type": data.get("token_type", "bearer"),
        "email": email,
    }


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

def load_config(args: argparse.Namespace) -> dict:
    # Get credentials
    email = args.email or os.environ.get("ONETRACKER_EMAIL")
    password = args.password or os.environ.get("ONETRACKER_PASSWORD")

    if not email:
        email = input("Email: ").strip()
    if not password:
        password = getpass.getpass("Password: ")

    if not email or not password:
        sys.exit("ERROR: Email and password are required")

    # Login to get token
    auth = login(email, password)

    return {
        "base_url": (
            args.base_url
            or os.environ.get("ONETRACKER_BASE_URL", "https://onetracker-preprod.onedocs.ai")
        ),
        "token": auth["access_token"],
        "user_id": auth["email"],
        "interval": args.interval or int(os.environ.get("SYNC_INTERVAL_SECONDS", "300")),
        "lookback": args.lookback or int(os.environ.get("SYNC_LOOKBACK_HOURS", "24")),
    }


# ---------------------------------------------------------------------------
# AFK helpers
# ---------------------------------------------------------------------------

def build_afk_intervals(afk_events: list) -> list:
    """Convert AFK events into sorted (start, end, status) intervals."""
    intervals = []
    for e in afk_events:
        start = e.timestamp
        dur = e.duration if isinstance(e.duration, timedelta) else timedelta(seconds=e.duration)
        end = start + dur
        status = e.data.get("status", "not-afk")
        intervals.append((start, end, status))
    return sorted(intervals, key=lambda x: x[0])


def compute_active_passive(
    event_start: datetime,
    event_end: datetime,
    afk_intervals: list,
) -> tuple:
    """Return (active_seconds, passive_seconds) for an event span."""
    active = 0.0
    passive = 0.0
    for afk_start, afk_end, status in afk_intervals:
        if afk_end <= event_start:
            continue
        if afk_start >= event_end:
            break
        overlap_start = max(event_start, afk_start)
        overlap_end = min(event_end, afk_end)
        if overlap_start < overlap_end:
            secs = (overlap_end - overlap_start).total_seconds()
            if status == "not-afk":
                active += secs
            else:
                passive += secs
    total = (event_end - event_start).total_seconds()
    covered = active + passive
    if covered < total:
        passive += total - covered
    return round(active, 2), round(passive, 2)


# ---------------------------------------------------------------------------
# Classification
# ---------------------------------------------------------------------------

def get_activity_type(app_name: str) -> str:
    return "web" if app_name.lower() in BROWSER_APPS else "app"


# ---------------------------------------------------------------------------
# Builders
# ---------------------------------------------------------------------------

def build_titles(events: list, afk_intervals: list) -> list:
    """Aggregate events by window title, computing durations."""
    agg: dict = defaultdict(lambda: {"duration": 0.0, "active": 0.0, "passive": 0.0})
    for e in events:
        title = e.data.get("title", "(no title)")
        dur = e.duration if isinstance(e.duration, timedelta) else timedelta(seconds=e.duration)
        start = e.timestamp
        end = start + dur
        secs = dur.total_seconds()
        act, pas = compute_active_passive(start, end, afk_intervals)
        agg[title]["duration"] += secs
        agg[title]["active"] += act
        agg[title]["passive"] += pas

    return [
        {
            "title": t,
            "duration": round(d["duration"], 2),
            "activeDuration": round(d["active"], 2),
            "passiveDuration": round(d["passive"], 2),
        }
        for t, d in agg.items()
    ]


def build_activity(app_name: str, events: list, afk_intervals: list) -> dict:
    titles = build_titles(events, afk_intervals)
    earliest = min(e.timestamp for e in events)
    return {
        "activityId": str(uuid4()),
        "name": app_name,
        "type": get_activity_type(app_name),
        "titles": titles,
        "source": "auto",
        "originalTimestamp": earliest.isoformat(),
        "category": None,
    }


def build_group(date_str: str, day_events: list, afk_intervals: list) -> dict:
    apps: dict = defaultdict(list)
    for e in day_events:
        app_name = e.data.get("app", "unknown")
        apps[app_name].append(e)

    activities = [
        build_activity(app_name, evts, afk_intervals)
        for app_name, evts in apps.items()
    ]

    total_dur = sum(
        sum(t["duration"] for t in a["titles"])
        for a in activities
    )
    billable_dur = sum(
        sum(t.get("activeDuration", 0) for t in a["titles"])
        for a in activities
    )

    return {
        "groupId": str(uuid4()),
        "activityDate": date_str,
        "department": "Diğer",
        "createdAt": datetime.now(timezone.utc).isoformat(),
        "totalDuration": round(total_dur, 2),
        "billableDuration": round(billable_dur, 2),
        "activityCount": len(activities),
        "activities": activities,
    }


def make_dedupe_key(user_id: str, hostname: str, start: str, end: str) -> str:
    raw = f"{user_id}:{hostname}:{start}:{end}"
    return hashlib.sha256(raw.encode()).hexdigest()


def build_submission(
    user_id: str,
    hostname: str,
    groups: list,
    start: datetime,
    end: datetime,
) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    start_iso = start.isoformat()
    end_iso = end.isoformat()
    return {
        "userId": user_id,
        "submission": {
            "userId": user_id,
            "submissionId": str(uuid4()),
            "hostname": hostname,
            "submittedAt": now,
            "dateRange": {"start": start_iso, "end": end_iso},
            "groups": groups,
            "cancelledActivities": [],
            "metadata": {
                "version": 1,
                "syncedDevices": [hostname],
                "lastModifiedAt": now,
                "lastModifiedBy": "aw-onetracker-sync",
            },
            "dedupeKey": make_dedupe_key(user_id, hostname, start_iso, end_iso),
        },
    }


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------

def post_submission(base_url: str, token: str, payload: dict) -> dict:
    url = f"{base_url.rstrip('/')}/api/submissions"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    resp = requests.post(url, json=payload, headers=headers, timeout=30)
    resp.raise_for_status()
    return resp.json()


# ---------------------------------------------------------------------------
# Sync
# ---------------------------------------------------------------------------

def sync_once(awc: ActivityWatchClient, config: dict) -> None:
    end = datetime.now(timezone.utc)
    start = end - timedelta(hours=config["lookback"])

    hostname = awc.client_hostname
    window_bucket = f"aw-watcher-window_{hostname}"
    afk_bucket = f"aw-watcher-afk_{hostname}"

    try:
        window_events = awc.get_events(window_bucket, start=start, end=end, limit=-1)
    except Exception as exc:
        log.warning("Failed to fetch window events: %s", exc)
        return

    if not window_events:
        log.info("No window events in the last %dh, skipping.", config["lookback"])
        return

    try:
        afk_events = awc.get_events(afk_bucket, start=start, end=end, limit=-1)
    except Exception:
        afk_events = []
        log.warning("Could not fetch AFK events, proceeding without AFK data.")

    afk_intervals = build_afk_intervals(afk_events)

    events_by_date: dict = defaultdict(list)
    for e in window_events:
        local_dt = e.timestamp.astimezone()
        date_str = local_dt.date().isoformat()
        events_by_date[date_str].append(e)

    groups = [
        build_group(date_str, day_events, afk_intervals)
        for date_str, day_events in sorted(events_by_date.items())
    ]

    payload = build_submission(config["user_id"], hostname, groups, start, end)

    try:
        result = post_submission(config["base_url"], config["token"], payload)
        log.info(
            "Submission %s: %s (groups=%d, activities=%d)",
            result.get("action", "?"),
            result.get("submissionId", "?"),
            result.get("groupCount", 0),
            result.get("activityCount", 0),
        )
    except requests.exceptions.HTTPError as exc:
        log.error("OneTracker API error: %s — %s", exc, exc.response.text if exc.response else "")
    except requests.exceptions.RequestException as exc:
        log.error("OneTracker request failed: %s", exc)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Sync ActivityWatch data to OneTracker")
    p.add_argument("--once", action="store_true", help="Run once and exit")
    p.add_argument("--interval", type=int, default=None, help="Sync interval in seconds")
    p.add_argument("--lookback", type=int, default=None, help="Lookback window in hours")
    p.add_argument("--base-url", type=str, default=None, help="OneTracker base URL")
    p.add_argument("--email", type=str, default=None, help="Login email")
    p.add_argument("--password", type=str, default=None, help="Login password")
    return p.parse_args()


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    )

    args = parse_args()
    config = load_config(args)

    awc = ActivityWatchClient("aw-onetracker-sync", testing=False)

    if args.once:
        sync_once(awc, config)
        return

    log.info(
        "Starting sync loop (interval=%ds, lookback=%dh, user=%s)",
        config["interval"],
        config["lookback"],
        config["user_id"],
    )
    while True:
        try:
            sync_once(awc, config)
        except Exception:
            log.exception("Sync cycle failed")
        time.sleep(config["interval"])


if __name__ == "__main__":
    main()
