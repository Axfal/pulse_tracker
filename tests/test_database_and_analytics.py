"""Tests for database sessions, heartbeat merging, analytics timeframes, and table exports."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from pulse_tracker.core.analytics import (
    compute_dashboard_snapshot,
    format_duration,
    format_ticket_text,
    generate_daily_work_ticket,
)
from pulse_tracker.core.auth import AuthService
from pulse_tracker.core.database import DatabaseManager
from pulse_tracker.core.exporter import export_csv, export_excel, export_json
from pulse_tracker.core.models import SessionStatus, Timeframe


def test_multiple_checkins_same_day_consolidate_first_checkin_last_checkout_and_ticket(
    db: DatabaseManager, auth_service: AuthService
) -> None:
    auth = auth_service.signup("Multi Shift", "multishift", "Pass1234!", "Pass1234!")
    uid = auth.user.id
    base = datetime.now().astimezone().replace(hour=9, minute=0, second=0, microsecond=0)

    # Shift 1: 09:00 -> 10:00 (LinkedIn in Chrome)
    s1 = db.create_work_session(uid, checkin_at=base)
    db.record_activity_heartbeat(
        user_id=uid,
        session_id=s1.id,
        timestamp=base,
        duration_seconds=1800.0,
        app_name="Google Chrome",
        window_title="Feed | LinkedIn - Google Chrome",
        category="Professional Networking",
        is_browser=True,
        browser_name="Google Chrome",
        page_title="Feed | LinkedIn",
        is_idle=False,
        web_app="LinkedIn",
    )
    db.checkout_session(uid, s1.id, checkout_at=base + timedelta(hours=1))

    # Shift 2: 11:00 -> 12:30 (Visual Studio Code + LinkedIn idle)
    s2 = db.create_work_session(uid, checkin_at=base + timedelta(hours=2))
    db.record_activity_heartbeat(
        user_id=uid,
        session_id=s2.id,
        timestamp=base + timedelta(hours=2),
        duration_seconds=3600.0,
        app_name="Visual Studio Code",
        window_title="app.py",
        category="Development",
        is_browser=False,
        browser_name="",
        page_title="",
        is_idle=False,
    )
    db.record_activity_heartbeat(
        user_id=uid,
        session_id=s2.id,
        timestamp=base + timedelta(hours=3),
        duration_seconds=300.0,
        app_name="Google Chrome",
        window_title="Feed | LinkedIn - Google Chrome",
        category="Professional Networking",
        is_browser=True,
        browser_name="Google Chrome",
        page_title="Feed | LinkedIn",
        is_idle=True,
        web_app="LinkedIn",
    )
    db.checkout_session(uid, s2.id, checkout_at=base + timedelta(hours=3, minutes=30))

    ticket = generate_daily_work_ticket(db, auth.user, ref_dt=base)
    assert ticket.first_checkin_at == base
    assert ticket.last_checkout_at == base + timedelta(hours=3, minutes=30)
    assert ticket.shift_count == 2
    assert ticket.total_active_seconds == 5400.0
    assert ticket.total_idle_seconds == 300.0
    assert ticket.top_apps[0].app_name == "Visual Studio Code"
    assert ticket.top_apps[1].app_name == "Google Chrome"
    assert ticket.web_apps[0].web_app == "LinkedIn"
    assert ticket.web_apps[0].active_seconds == 1800.0
    assert ticket.web_apps[0].idle_seconds == 300.0

    txt = format_ticket_text(ticket)
    assert "PULSE TRACKER — DAILY WORK TICKET" in txt
    assert "Day Note:" not in txt
    assert "LinkedIn [Google Chrome]" in txt
    assert "Visual Studio Code" in txt


def test_retroactive_idle_reclassification(
    db: DatabaseManager, auth_service: AuthService
) -> None:
    auth = auth_service.signup("Idle User", "idle_tester", "Pass1234!", "Pass1234!")
    uid = auth.user.id
    sess = db.create_work_session(uid)
    t0 = datetime.now().astimezone().replace(microsecond=0)

    # Record 120s of active time before AFK threshold triggers
    for i in range(6):
        db.record_activity_heartbeat(
            user_id=uid,
            session_id=sess.id,
            timestamp=t0 + timedelta(seconds=i * 20),
            duration_seconds=20.0,
            app_name="Visual Studio Code",
            window_title="app.py",
            category="Development",
            is_browser=False,
            browser_name="",
            page_title="",
            is_idle=False,
        )

    reclassified = db.reclassify_recent_active_to_idle(uid, sess.id, 110.0)
    assert round(reclassified, 1) == 110.0
    updated_sess = db.get_session_by_id(sess.id)
    assert updated_sess is not None
    assert round(updated_sess.active_seconds, 1) == 10.0
    assert round(updated_sess.idle_seconds, 1) == 110.0


def test_work_session_checkin_break_checkout_and_merging(
    db: DatabaseManager, auth_service: AuthService
) -> None:
    auth = auth_service.signup("Test User", "testuser", "Pass1234!", "Pass1234!")
    uid = auth.user.id

    sess = db.create_work_session(uid)
    assert sess.status == SessionStatus.CHECKED_IN

    t0 = datetime.now().astimezone().replace(microsecond=0)
    id1 = db.record_activity_heartbeat(
        user_id=uid,
        session_id=sess.id,
        timestamp=t0,
        duration_seconds=5.0,
        app_name="Visual Studio Code",
        window_title="main.py - Pulse Tracker",
        category="Development",
        is_browser=False,
        browser_name="",
        page_title="",
        is_idle=False,
    )
    id2 = db.record_activity_heartbeat(
        user_id=uid,
        session_id=sess.id,
        timestamp=t0 + timedelta(seconds=5),
        duration_seconds=5.0,
        app_name="Visual Studio Code",
        window_title="main.py - Pulse Tracker",
        category="Development",
        is_browser=False,
        browser_name="",
        page_title="",
        is_idle=False,
    )
    assert id1 == id2  # Merged consecutive heartbeats

    # Different app (Browser)
    id3 = db.record_activity_heartbeat(
        user_id=uid,
        session_id=sess.id,
        timestamp=t0 + timedelta(seconds=10),
        duration_seconds=120.0,
        app_name="Google Chrome",
        window_title="GitHub - Google Chrome",
        category="Development",
        is_browser=True,
        browser_name="Google Chrome",
        page_title="GitHub",
        is_idle=False,
    )
    assert id3 != id1

    # Idle event in browser
    db.record_activity_heartbeat(
        user_id=uid,
        session_id=sess.id,
        timestamp=t0 + timedelta(seconds=130),
        duration_seconds=60.0,
        app_name="Google Chrome",
        window_title="GitHub - Google Chrome",
        category="Development",
        is_browser=True,
        browser_name="Google Chrome",
        page_title="GitHub",
        is_idle=True,
    )

    on_brk = db.start_break(uid, sess.id)
    assert on_brk.status == SessionStatus.ON_BREAK
    resumed = db.resume_from_break(uid, sess.id)
    assert resumed.status == SessionStatus.CHECKED_IN
    done = db.checkout_session(uid, sess.id, notes="End of test shift")
    assert done.status == SessionStatus.CHECKED_OUT

    for tf, expected_buckets in (
        (Timeframe.DAILY, 24),
        (Timeframe.WEEKLY, 7),
        (Timeframe.MONTHLY, 30),
        (Timeframe.YEARLY, 12),
    ):
        snap = compute_dashboard_snapshot(db, uid, tf, ref_dt=t0)
        assert len(snap.buckets) == expected_buckets
        assert snap.total_active_seconds == 130.0
        assert snap.total_idle_seconds == 60.0
        assert snap.top_apps[0].rank == 1
        assert snap.top_apps[0].app_name == "Google Chrome"
        assert snap.top_apps[1].rank == 2
        assert snap.top_apps[1].app_name == "Visual Studio Code"
        assert len(snap.browser_apps) == 1
        assert snap.browser_apps[0].browser_name == "Google Chrome"
        assert snap.browser_apps[0].active_seconds == 120.0
        assert snap.browser_apps[0].idle_seconds == 60.0


def test_exports_csv_xlsx_json(
    db: DatabaseManager, auth_service: AuthService, tmp_path: Path
) -> None:
    auth = auth_service.signup("Export User", "exporter", "Pass1234!", "Pass1234!")
    sess = db.create_work_session(auth.user.id)
    now = datetime.now().astimezone()
    db.record_activity_heartbeat(
        user_id=auth.user.id,
        session_id=sess.id,
        timestamp=now,
        duration_seconds=300.0,
        app_name="Mozilla Firefox",
        window_title="Python Docs - Mozilla Firefox",
        category="Development",
        is_browser=True,
        browser_name="Mozilla Firefox",
        page_title="Python Docs",
        is_idle=False,
    )
    snap = compute_dashboard_snapshot(db, auth.user.id, Timeframe.WEEKLY, ref_dt=now)

    csv_path = export_csv(snap, auth.user, tmp_path / "report.csv")
    xlsx_path = export_excel(snap, auth.user, tmp_path / "report.xlsx")
    json_path = export_json(snap, auth.user, tmp_path / "report.json")

    assert csv_path.exists() and "Mozilla Firefox" in csv_path.read_text(encoding="utf-8-sig")
    assert xlsx_path.exists() and xlsx_path.stat().st_size > 1000
    assert json_path.exists() and "Mozilla Firefox" in json_path.read_text(encoding="utf-8")
    assert format_duration(3665) == "1h 01m 05s"


def test_sync_telemetry_includes_breaks_and_hourly_buckets(
    db: DatabaseManager, auth_service: AuthService, vault
) -> None:
    import json
    from unittest.mock import patch
    from pulse_tracker.core.sync_service import SyncService

    auth = auth_service.signup("Sync User", "syncuser", "Pass1234!", "Pass1234!")
    auth.api_token = "tok_test"
    auth.api_base_url = "http://127.0.0.1:3000"

    sess = db.create_work_session(auth.user.id)
    now = datetime.now().astimezone()
    db.record_activity_heartbeat(
        user_id=auth.user.id,
        session_id=sess.id,
        timestamp=now,
        duration_seconds=120.0,
        app_name="Visual Studio Code",
        window_title="app.py",
        category="Development",
        is_browser=False,
        browser_name="",
        page_title="",
        is_idle=False,
    )
    db.start_break(auth.user.id, sess.id, reason="Tea")
    db.resume_from_break(auth.user.id, sess.id)

    svc = SyncService(db, vault)
    with patch.object(svc, "trigger_sync"):
        svc.attach_user(auth)
        svc.enqueue_telemetry_snapshot(flush_now=False)

    items = db.list_pending_sync_items(auth.user.id)
    assert len(items) == 1
    payload = json.loads(str(items[0]["payload_json"]))
    assert len(payload["sessions"]) == 1
    assert len(payload["breaks"]) == 1
    assert payload["breaks"][0]["reason"] == "Tea"
    assert len(payload["hourly_buckets"]) >= 1
    assert payload["hourly_buckets"][0]["active_seconds"] >= 120.0
