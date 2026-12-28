"""Analytics and aggregation engine for Daily, Weekly, Monthly, and Yearly tracking views."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any

from pulse_tracker.core.database import DatabaseManager, utc_now
from pulse_tracker.core.models import (
    ActivityBucket,
    AppUsageSummary,
    BrowserUsageSummary,
    DailyWorkTicket,
    DashboardSnapshot,
    Timeframe,
    User,
    WebAppUsageSummary,
)
from pulse_tracker.tracking.platform_tracker import detect_web_app


def format_duration(seconds: float, include_seconds: bool = True) -> str:
    """Format a duration in seconds as e.g. '2h 14m 08s' or '14m 08s'."""
    total = max(0, int(round(seconds)))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        if include_seconds:
            return f"{hours}h {minutes:02d}m {secs:02d}s"
        return f"{hours}h {minutes:02d}m"
    if minutes > 0:
        if include_seconds:
            return f"{minutes}m {secs:02d}s"
        return f"{minutes}m"
    return f"{secs}s"


def get_timeframe_bounds(
    timeframe: Timeframe, ref_dt: datetime | None = None
) -> tuple[datetime, datetime, list[ActivityBucket]]:
    """Return (start_dt, end_dt, empty_buckets) for the requested timeframe."""
    now = ref_dt or utc_now()
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    if timeframe == Timeframe.DAILY:
        start = day_start
        end = day_start + timedelta(days=1)
        buckets = [
            ActivityBucket(
                label=f"{h:02d}:00",
                start_at=start + timedelta(hours=h),
                end_at=start + timedelta(hours=h + 1),
            )
            for h in range(24)
        ]
        return start, end, buckets

    if timeframe == Timeframe.WEEKLY:
        start = day_start - timedelta(days=6)
        end = day_start + timedelta(days=1)
        buckets = []
        for i in range(7):
            b_start = start + timedelta(days=i)
            b_end = b_start + timedelta(days=1)
            buckets.append(
                ActivityBucket(
                    label=b_start.strftime("%a %d"),
                    start_at=b_start,
                    end_at=b_end,
                )
            )
        return start, end, buckets

    if timeframe == Timeframe.MONTHLY:
        start = day_start - timedelta(days=29)
        end = day_start + timedelta(days=1)
        buckets = []
        for i in range(30):
            b_start = start + timedelta(days=i)
            b_end = b_start + timedelta(days=1)
            buckets.append(
                ActivityBucket(
                    label=b_start.strftime("%b %d"),
                    start_at=b_start,
                    end_at=b_end,
                )
            )
        return start, end, buckets

    # YEARLY: Jan 1 .. Dec 31 of reference year
    start = day_start.replace(month=1, day=1)
    end = start.replace(year=start.year + 1)
    buckets = []
    for m in range(1, 13):
        b_start = start.replace(month=m, day=1)
        b_end = start.replace(year=start.year + 1, month=1, day=1) if m == 12 else start.replace(
            month=m + 1, day=1
        )
        buckets.append(
            ActivityBucket(
                label=b_start.strftime("%b"),
                start_at=b_start,
                end_at=b_end,
            )
        )
    return start, end, buckets


def compute_dashboard_snapshot(
    db: DatabaseManager,
    user_id: int,
    timeframe: Timeframe,
    ref_dt: datetime | None = None,
) -> DashboardSnapshot:
    """Aggregate activity events, app ranks, browsers, sessions, and screenshots."""
    start, end, buckets = get_timeframe_bounds(timeframe, ref_dt=ref_dt)
    events = db.list_events_in_range(user_id, start, end)
    sessions = db.list_sessions_in_range(user_id, start, end)
    screenshots = db.list_screenshots(user_id, start=start, end=end, limit=250)

    total_active = 0.0
    total_idle = 0.0
    total_break = sum(s.break_seconds for s in sessions)

    # Distribute session breaks into matching buckets
    for sess in sessions:
        if sess.break_seconds <= 0:
            continue
        for b in buckets:
            if b.start_at <= sess.checkin_at < b.end_at:
                b.break_seconds += sess.break_seconds
                break

    app_stats: dict[str, dict[str, Any]] = {}
    browser_stats: dict[str, dict[str, Any]] = {}
    web_app_stats: dict[tuple[str, str], dict[str, Any]] = {}
    page_stats: dict[tuple[str, str], dict[str, Any]] = {}

    for ev in events:
        dur = max(0.0, ev.duration_seconds)
        if dur <= 0:
            continue

        if ev.is_idle:
            total_idle += dur
        else:
            total_active += dur

        # Proportional bucket allocation
        ev_start = max(ev.timestamp, start)
        ev_end = min(ev.end_timestamp, end)
        if ev_end <= ev_start:
            # Fallback to timestamp bucket if end_timestamp equals start
            for b in buckets:
                if b.start_at <= ev.timestamp < b.end_at:
                    if ev.is_idle:
                        b.idle_seconds += dur
                    else:
                        b.active_seconds += dur
                    break
        else:
            span = (ev_end - ev_start).total_seconds()
            scale = dur / span if span > 0 else 1.0
            for b in buckets:
                ov_start = max(ev_start, b.start_at)
                ov_end = min(ev_end, b.end_at)
                if ov_end > ov_start:
                    ov_dur = (ov_end - ov_start).total_seconds() * scale
                    if ev.is_idle:
                        b.idle_seconds += ov_dur
                    else:
                        b.active_seconds += ov_dur

        # Per-app aggregation
        a_entry = app_stats.setdefault(
            ev.app_name,
            {
                "category": ev.category,
                "is_browser": ev.is_browser,
                "active": 0.0,
                "idle": 0.0,
                "count": 0,
            },
        )
        if ev.is_idle:
            a_entry["idle"] += dur
        else:
            a_entry["active"] += dur
        a_entry["count"] += 1

        # Browser aggregation
        if ev.is_browser:
            b_name = ev.browser_name or ev.app_name
            b_entry = browser_stats.setdefault(
                b_name,
                {
                    "active": 0.0,
                    "idle": 0.0,
                    "pages": defaultdict(float),
                },
            )
            if ev.is_idle:
                b_entry["idle"] += dur
            else:
                b_entry["active"] += dur

            clean_page = (ev.page_title or ev.window_title or "New Tab").strip()
            b_entry["pages"][clean_page] += dur

            w_app = ev.web_app.strip() if ev.web_app else ""
            w_cat = ev.category
            if not w_app:
                w_app, detected_cat = detect_web_app(clean_page)
                if detected_cat != "Browsers":
                    w_cat = detected_cat

            w_entry = web_app_stats.setdefault(
                (w_app, b_name),
                {
                    "web_app": w_app,
                    "browser": b_name,
                    "category": w_cat,
                    "active": 0.0,
                    "idle": 0.0,
                },
            )
            if ev.is_idle:
                w_entry["idle"] += dur
            else:
                w_entry["active"] += dur

            p_entry = page_stats.setdefault(
                (b_name, clean_page),
                {
                    "browser": b_name,
                    "web_app": w_app,
                    "page_title": clean_page,
                    "active": 0.0,
                    "idle": 0.0,
                },
            )
            if ev.is_idle:
                p_entry["idle"] += dur
            else:
                p_entry["active"] += dur

    grand_total = total_active + total_idle
    focus_score = (total_active / grand_total * 100.0) if grand_total > 0 else 0.0

    # Rank apps descending by total time
    sorted_apps = sorted(
        app_stats.items(),
        key=lambda item: item[1]["active"] + item[1]["idle"],
        reverse=True,
    )
    top_apps: list[AppUsageSummary] = []
    for idx, (app_name, info) in enumerate(sorted_apps, start=1):
        tot = info["active"] + info["idle"]
        pct = (tot / grand_total * 100.0) if grand_total > 0 else 0.0
        top_apps.append(
            AppUsageSummary(
                rank=idx,
                app_name=app_name,
                category=info["category"],
                is_browser=bool(info["is_browser"]),
                active_seconds=info["active"],
                idle_seconds=info["idle"],
                total_seconds=tot,
                percentage=pct,
                event_count=int(info["count"]),
            )
        )

    # Rank browser apps
    browser_total = sum(v["active"] + v["idle"] for v in browser_stats.values())
    sorted_browsers = sorted(
        browser_stats.items(),
        key=lambda item: item[1]["active"] + item[1]["idle"],
        reverse=True,
    )
    browser_apps: list[BrowserUsageSummary] = []
    for idx, (b_name, info) in enumerate(sorted_browsers, start=1):
        tot = info["active"] + info["idle"]
        pct = (tot / browser_total * 100.0) if browser_total > 0 else 0.0
        top_pages = sorted(info["pages"].items(), key=lambda x: x[1], reverse=True)[:5]
        browser_apps.append(
            BrowserUsageSummary(
                rank=idx,
                browser_name=b_name,
                active_seconds=info["active"],
                idle_seconds=info["idle"],
                total_seconds=tot,
                percentage=pct,
                top_pages=top_pages,
            )
        )

    sorted_pages = sorted(
        page_stats.values(),
        key=lambda item: item["active"] + item["idle"],
        reverse=True,
    )[:50]
    browser_pages = [
        {
            "rank": idx,
            "browser_name": p["browser"],
            "web_app": p.get("web_app", ""),
            "page_title": p["page_title"],
            "active_seconds": p["active"],
            "idle_seconds": p["idle"],
            "total_seconds": p["active"] + p["idle"],
        }
        for idx, p in enumerate(sorted_pages, start=1)
    ]

    sorted_web_apps = sorted(
        web_app_stats.values(),
        key=lambda item: item["active"] + item["idle"],
        reverse=True,
    )
    web_apps: list[WebAppUsageSummary] = []
    for idx, w in enumerate(sorted_web_apps, start=1):
        tot = w["active"] + w["idle"]
        pct = (tot / browser_total * 100.0) if browser_total > 0 else 0.0
        web_apps.append(
            WebAppUsageSummary(
                rank=idx,
                web_app=w["web_app"],
                browser_name=w["browser"],
                category=w["category"],
                active_seconds=w["active"],
                idle_seconds=w["idle"],
                total_seconds=tot,
                percentage=pct,
            )
        )

    first_checkin_at = min((s.checkin_at for s in sessions), default=None)
    closed_times = [s.checkout_at for s in sessions if s.checkout_at is not None]
    last_checkout_at = max(closed_times, default=None)

    return DashboardSnapshot(
        timeframe=timeframe,
        range_start=start,
        range_end=end,
        total_active_seconds=total_active,
        total_idle_seconds=total_idle,
        total_break_seconds=total_break,
        total_sessions=len(sessions),
        screenshot_count=len(screenshots),
        focus_score=focus_score,
        buckets=buckets,
        top_apps=top_apps,
        browser_apps=browser_apps,
        browser_pages=browser_pages,
        recent_screenshots=screenshots,
        sessions=sessions,
        web_apps=web_apps,
        first_checkin_at=first_checkin_at,
        last_checkout_at=last_checkout_at,
    )


def generate_daily_work_ticket(
    db: DatabaseManager,
    user: User,
    ref_dt: datetime | None = None,
) -> DailyWorkTicket:
    """Build a consolidated manager-ready Daily Work Ticket from all shifts on the day."""
    now = ref_dt or utc_now()
    snap = compute_dashboard_snapshot(db, user.id, Timeframe.DAILY, ref_dt=now)
    first_in = snap.first_checkin_at or now
    last_out = snap.last_checkout_at or now
    span_sec = max(0.0, (last_out - first_in).total_seconds())
    ticket_id = f"PT-{first_in.strftime('%Y%m%d')}-{user.username.upper()}"

    return DailyWorkTicket(
        ticket_id=ticket_id,
        date_label=first_in.strftime("%A, %b %d, %Y"),
        user_full_name=user.full_name,
        username=user.username,
        user_role=user.role,
        first_checkin_at=first_in,
        last_checkout_at=last_out,
        total_active_seconds=snap.total_active_seconds,
        total_idle_seconds=snap.total_idle_seconds,
        total_break_seconds=snap.total_break_seconds,
        total_span_seconds=span_sec,
        focus_score=snap.focus_score,
        shift_count=snap.total_sessions,
        screenshot_count=snap.screenshot_count,
        top_apps=snap.top_apps,
        web_apps=snap.web_apps,
        browser_apps=snap.browser_apps,
    )


def build_day_note(ticket: DailyWorkTicket) -> str:
    """Generate a short, complete executive Day Note summarizing attendance, focus, and top work."""
    top_app_str = (
        ", ".join(
            f"#{a.rank} {a.app_name} ({format_duration(a.total_seconds, False)})"
            for a in ticket.top_apps[:3]
        )
        or "None"
    )
    web_str = (
        ", ".join(
            f"{w.web_app} ({format_duration(w.total_seconds, False)})"
            for w in ticket.web_apps[:3]
        )
        if ticket.web_apps
        else "None"
    )
    return (
        f"Completed {ticket.shift_count} shift(s) today from "
        f"{ticket.first_checkin_at.strftime('%I:%M %p')} to "
        f"{ticket.last_checkout_at.strftime('%I:%M %p')}. "
        f"Logged {format_duration(ticket.total_active_seconds, False)} active work, "
        f"{format_duration(ticket.total_idle_seconds, False)} idle, and "
        f"{format_duration(ticket.total_break_seconds, False)} break "
        f"({ticket.focus_score:.1f}% focus, {ticket.screenshot_count} screenshots). "
        f"Top apps: {top_app_str}. Web apps: {web_str}."
    )


def format_ticket_text(ticket: DailyWorkTicket) -> str:
    """Render a short, summarized, manager-ready work ticket for clipboard/messaging."""
    top_apps_str = (
        " | ".join(
            f"#{a.rank} {a.app_name} ({format_duration(a.total_seconds, False)}, {a.percentage:.0f}%)"
            for a in ticket.top_apps[:5]
        )
        or "None"
    )
    web_apps_str = (
        " | ".join(
            f"#{w.rank} {w.web_app} [{w.browser_name}] ({format_duration(w.total_seconds, False)})"
            for w in ticket.web_apps[:5]
        )
        or "None"
    )
    lines = [
        f"PULSE TRACKER — DAILY WORK TICKET ({ticket.ticket_id})",
        f"{ticket.user_full_name} (@{ticket.username}, {ticket.user_role}) • {ticket.date_label}",
        f"Check-In: {ticket.first_checkin_at.strftime('%I:%M %p')}  |  "
        f"Check-Out: {ticket.last_checkout_at.strftime('%I:%M %p')}  |  "
        f"Shifts: {ticket.shift_count}",
        f"Active: {format_duration(ticket.total_active_seconds)}  |  "
        f"Idle: {format_duration(ticket.total_idle_seconds)}  |  "
        f"Break: {format_duration(ticket.total_break_seconds)}  |  "
        f"Focus: {ticket.focus_score:.1f}%  |  Shots: {ticket.screenshot_count}",
        f"Top Apps: {top_apps_str}",
        f"Web Apps: {web_apps_str}",
        f"Day Note: {build_day_note(ticket)}",
    ]
    return "\n".join(lines)
