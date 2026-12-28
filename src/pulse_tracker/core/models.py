"""Domain models for Pulse Tracker."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class Timeframe(str, Enum):
    """Supported reporting and analytics timeframes."""

    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    YEARLY = "yearly"

    @property
    def label(self) -> str:
        return self.value.capitalize()


class SessionStatus(str, Enum):
    """Work shift status states."""

    CHECKED_OUT = "checked_out"
    CHECKED_IN = "checked_in"
    ON_BREAK = "on_break"


@dataclass(slots=True)
class User:
    """Authenticated local user profile."""

    id: int
    full_name: str
    username: str
    role: str
    created_at: datetime
    last_login_at: datetime | None
    encryption_salt: bytes
    settings: dict[str, Any] = field(default_factory=dict)
    remote_id: int | None = None
    api_token: str = ""
    api_base_url: str = ""


@dataclass(slots=True)
class WorkSession:
    """Check-in / Check-out work shift record."""

    id: int
    user_id: int
    status: SessionStatus
    checkin_at: datetime
    checkout_at: datetime | None = None
    active_seconds: float = 0.0
    idle_seconds: float = 0.0
    break_seconds: float = 0.0
    notes: str = ""

    @property
    def total_tracked_seconds(self) -> float:
        return self.active_seconds + self.idle_seconds


@dataclass(slots=True)
class ActivityEvent:
    """Captured application / window / browser activity interval."""

    id: int
    user_id: int
    session_id: int
    timestamp: datetime
    end_timestamp: datetime
    duration_seconds: float
    app_name: str
    window_title: str
    category: str
    is_browser: bool
    browser_name: str
    page_title: str
    web_app: str = ""
    is_idle: bool = False
    status: str = "active"  # "active", "idle", "break"


@dataclass(slots=True)
class AppUsageSummary:
    """Ranked application usage summary."""

    rank: int
    app_name: str
    category: str
    is_browser: bool
    active_seconds: float
    idle_seconds: float
    total_seconds: float
    percentage: float
    event_count: int


@dataclass(slots=True)
class BrowserUsageSummary:
    """Browser application and top-tab summary."""

    rank: int
    browser_name: str
    active_seconds: float
    idle_seconds: float
    total_seconds: float
    percentage: float
    top_pages: list[tuple[str, float]] = field(default_factory=list)


@dataclass(slots=True)
class WebAppUsageSummary:
    """Tracked web application/site inside browsers (e.g., LinkedIn, GitHub, Gmail)."""

    rank: int
    web_app: str
    browser_name: str
    category: str
    active_seconds: float
    idle_seconds: float
    total_seconds: float
    percentage: float


@dataclass(slots=True)
class ActivityBucket:
    """Time-bucketed chart point (hourly, daily, or monthly)."""

    label: str
    start_at: datetime
    end_at: datetime
    active_seconds: float = 0.0
    idle_seconds: float = 0.0
    break_seconds: float = 0.0

    @property
    def total_seconds(self) -> float:
        return self.active_seconds + self.idle_seconds + self.break_seconds


@dataclass(slots=True)
class ScreenshotRecord:
    """Stored screenshot metadata."""

    id: int
    user_id: int
    session_id: int | None
    captured_at: datetime
    file_path: str
    is_encrypted: bool
    app_name: str
    window_title: str
    is_idle: bool
    width: int
    height: int
    file_size_bytes: int


@dataclass(slots=True)
class DashboardSnapshot:
    """Complete aggregated analytics payload for a timeframe."""

    timeframe: Timeframe
    range_start: datetime
    range_end: datetime
    total_active_seconds: float
    total_idle_seconds: float
    total_break_seconds: float
    total_sessions: int
    screenshot_count: int
    focus_score: float
    buckets: list[ActivityBucket]
    top_apps: list[AppUsageSummary]
    browser_apps: list[BrowserUsageSummary]
    browser_pages: list[dict[str, Any]]
    recent_screenshots: list[ScreenshotRecord]
    sessions: list[WorkSession]
    web_apps: list[WebAppUsageSummary] = field(default_factory=list)
    first_checkin_at: datetime | None = None
    last_checkout_at: datetime | None = None


@dataclass(slots=True)
class DailyWorkTicket:
    """Consolidated daily manager-ready work summary generated on checkout."""

    ticket_id: str
    date_label: str
    user_full_name: str
    username: str
    user_role: str
    first_checkin_at: datetime
    last_checkout_at: datetime
    total_active_seconds: float
    total_idle_seconds: float
    total_break_seconds: float
    total_span_seconds: float
    focus_score: float
    shift_count: int
    screenshot_count: int
    top_apps: list[AppUsageSummary] = field(default_factory=list)
    web_apps: list[WebAppUsageSummary] = field(default_factory=list)
    browser_apps: list[BrowserUsageSummary] = field(default_factory=list)
