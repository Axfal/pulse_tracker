"""Background monitoring coordinator for Check-In/Break/Check-Out, activity polling, and random screenshots."""

from __future__ import annotations

import logging
import random
from datetime import datetime, timedelta
from typing import Callable

from PySide6.QtCore import QObject, QTimer, Signal

from pulse_tracker.core.auth import AuthSession
from pulse_tracker.core.database import DatabaseManager, utc_now
from pulse_tracker.core.models import ScreenshotRecord, SessionStatus, WorkSession
from pulse_tracker.tracking.platform_tracker import ActiveWindowInfo, PlatformTracker, build_window_info
from pulse_tracker.tracking.screenshot import ScreenshotVault, capture_screen_image

logger = logging.getLogger(__name__)

_TRANSIENT_RETRY_SECONDS = 20
_MAX_TRANSIENT_RETRIES = 3


class ActivityMonitorService(QObject):
    """Coordinates live tracking timers, work session transitions, and random screenshot scheduling."""

    session_changed = Signal(object)       # WorkSession | None
    activity_recorded = Signal(object, bool)  # ActiveWindowInfo, is_idle
    screenshot_taken = Signal(object)      # ScreenshotRecord
    stats_tick = Signal()                  # Emitted every 1s while checked in/on break
    auto_lock_requested = Signal()

    def __init__(
        self,
        db: DatabaseManager,
        vault: ScreenshotVault,
        tracker: PlatformTracker | None = None,
        own_title_provider: Callable[[], str] | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.db = db
        self.vault = vault
        self.tracker = tracker or PlatformTracker()
        self.own_title_provider = own_title_provider

        self._auth: AuthSession | None = None
        self._session: WorkSession | None = None
        self._last_poll_at: datetime | None = None
        self._break_started_at: datetime | None = None
        self._next_screenshot_at: datetime | None = None
        self._scheduled_window: tuple[int, int] | None = None
        self._screenshot_retry_count: int = 0
        self._current_window: ActiveWindowInfo = build_window_info("Pulse Tracker", "Dashboard")
        self._current_is_idle: bool = False
        self._current_os_idle_seconds: float = 0.0
        self._idle_backfilled_for_streak: bool = False

        self._poll_timer = QTimer(self)
        self._poll_timer.timeout.connect(self._on_poll_tick)

        self._ui_timer = QTimer(self)
        self._ui_timer.setInterval(1000)
        self._ui_timer.timeout.connect(self._on_second_tick)

        self._screenshot_timer = QTimer(self)
        self._screenshot_timer.setSingleShot(True)
        self._screenshot_timer.timeout.connect(self._on_screenshot_timer)

    @property
    def current_session(self) -> WorkSession | None:
        return self._session

    @property
    def current_window(self) -> ActiveWindowInfo:
        return self._current_window

    @property
    def is_idle(self) -> bool:
        return self._current_is_idle

    @property
    def current_os_idle_seconds(self) -> float:
        return self._current_os_idle_seconds

    @property
    def next_screenshot_at(self) -> datetime | None:
        return self._next_screenshot_at

    def attach_user(self, auth_session: AuthSession) -> None:
        """Bind an authenticated user and restore any active session."""
        self._auth = auth_session
        existing = self.db.get_active_session(auth_session.user.id)
        self._session = existing
        self._last_poll_at = utc_now()
        if existing is not None:
            if existing.status == SessionStatus.ON_BREAK:
                self._break_started_at = self.db.get_open_break_start(existing.id) or utc_now()
            self._start_timers()
            if existing.status == SessionStatus.CHECKED_IN:
                self._schedule_next_screenshot()
        self.session_changed.emit(self._session)

    def detach_user(self) -> None:
        """Stop timers cleanly when signing out."""
        self._stop_timers()
        self._auth = None
        self._session = None
        self._break_started_at = None
        self._clear_screenshot_schedule()

    def check_in(self) -> WorkSession | None:
        """Start a new work shift and begin activity + random screenshot tracking."""
        if self._auth is None:
            return None
        if self._session and self._session.status in (SessionStatus.CHECKED_IN, SessionStatus.ON_BREAK):
            return self._session

        self._session = self.db.create_work_session(self._auth.user.id)
        self._last_poll_at = utc_now()
        self._break_started_at = None
        self._idle_backfilled_for_streak = False
        self._current_os_idle_seconds = 0.0
        self._screenshot_retry_count = 0
        self._start_timers()
        self._schedule_next_screenshot()
        self.session_changed.emit(self._session)
        # Immediate initial sample
        self._on_poll_tick(force_dt=0.5)
        return self._session

    def toggle_break(self) -> WorkSession | None:
        """Pause tracking for a break, or resume work from break."""
        if self._auth is None or self._session is None:
            return None
        if self._session.status == SessionStatus.CHECKED_IN:
            self._session = self.db.start_break(self._auth.user.id, self._session.id)
            self._break_started_at = utc_now()
            self._clear_screenshot_schedule()
        elif self._session.status == SessionStatus.ON_BREAK:
            self._session = self.db.resume_from_break(self._auth.user.id, self._session.id)
            self._break_started_at = None
            self._last_poll_at = utc_now()
            self._idle_backfilled_for_streak = False
            self._current_os_idle_seconds = 0.0
            self._screenshot_retry_count = 0
            self._schedule_next_screenshot()
        self.session_changed.emit(self._session)
        return self._session

    def check_out(self, notes: str = "") -> WorkSession | None:
        """Complete the active shift and stop tracking."""
        if self._auth is None or self._session is None:
            return None
        finished = self.db.checkout_session(self._auth.user.id, self._session.id, notes=notes)
        self._session = None
        self._break_started_at = None
        self._clear_screenshot_schedule()
        self._stop_timers()
        self.session_changed.emit(None)
        return finished

    def live_break_seconds(self) -> float:
        """Return total break seconds including any active ongoing break."""
        if self._session is None:
            return 0.0
        base = self._session.break_seconds
        if self._session.status == SessionStatus.ON_BREAK and self._break_started_at is not None:
            base += max(0.0, (utc_now() - self._break_started_at).total_seconds())
        return base

    def refresh_settings(self) -> None:
        """Apply updated user settings without starving an active screenshot schedule."""
        if self._auth is None:
            return
        cfg = self._auth.user.settings
        poll_sec = int(cfg.get("poll_interval_seconds", 2))
        self._poll_timer.setInterval(max(1, poll_sec) * 1000)

        if not self._is_screenshot_capture_allowed():
            self._clear_screenshot_schedule()
            return

        new_window = self._get_screenshot_window_minutes(cfg)
        if self._next_screenshot_at is None:
            self._schedule_next_screenshot()
        elif self._scheduled_window != new_window:
            # Clamp existing target into the updated window instead of resetting the countdown.
            now = utc_now()
            min_target = now + timedelta(minutes=new_window[0])
            max_target = now + timedelta(minutes=new_window[1])
            if self._next_screenshot_at > max_target:
                self._schedule_next_screenshot()
            elif self._next_screenshot_at < min_target and self._next_screenshot_at > now:
                self._scheduled_window = new_window
            else:
                self._scheduled_window = new_window

    def _start_timers(self) -> None:
        poll_sec = 2
        if self._auth is not None:
            poll_sec = int(self._auth.user.settings.get("poll_interval_seconds", 2))
        self._poll_timer.setInterval(max(1, poll_sec) * 1000)
        if not self._poll_timer.isActive():
            self._poll_timer.start()
        if not self._ui_timer.isActive():
            self._ui_timer.start()

    def _stop_timers(self) -> None:
        self._poll_timer.stop()
        self._ui_timer.stop()
        self._screenshot_timer.stop()

    def _clear_screenshot_schedule(self) -> None:
        self._screenshot_timer.stop()
        self._next_screenshot_at = None
        self._scheduled_window = None
        self._screenshot_retry_count = 0

    @staticmethod
    def _get_screenshot_window_minutes(cfg: dict) -> tuple[int, int]:
        min_min = max(1, int(cfg.get("screenshot_min_minutes", 1)))
        max_min = max(min_min, int(cfg.get("screenshot_max_minutes", 10)))
        return min_min, max_min

    def _is_screenshot_capture_allowed(self) -> bool:
        if self._auth is None or self._session is None:
            return False
        if self._session.status != SessionStatus.CHECKED_IN:
            return False
        cfg = self._auth.user.settings
        perm_granted = cfg.get("screenshot_permission_status") == "granted"
        return bool(cfg.get("screenshots_enabled", True) and perm_granted)

    def _schedule_next_screenshot(self, delay_seconds_override: int | None = None) -> None:
        if not self._is_screenshot_capture_allowed():
            self._clear_screenshot_schedule()
            return
        assert self._auth is not None
        cfg = self._auth.user.settings
        min_min, max_min = self._get_screenshot_window_minutes(cfg)
        delay_sec = (
            max(1, int(delay_seconds_override))
            if delay_seconds_override is not None
            else random.randint(min_min * 60, max_min * 60)
        )
        now = utc_now()
        self._scheduled_window = (min_min, max_min)
        self._next_screenshot_at = now + timedelta(seconds=delay_sec)
        self._screenshot_timer.start(delay_sec * 1000)
        logger.debug(
            "Scheduled next random screenshot in %ds (window=%d-%dm)",
            delay_sec,
            min_min,
            max_min,
        )

    def _on_screenshot_timer(self) -> None:
        """Handle dedicated single-shot screenshot timer expiration."""
        self._try_capture_scheduled_screenshot()

    def _try_capture_scheduled_screenshot(self) -> bool:
        """Capture if checked in, active, unlocked, and due; reschedule continuously."""
        if not self._is_screenshot_capture_allowed():
            self._clear_screenshot_schedule()
            return False
        assert self._auth is not None
        if self._auth.is_locked or self._current_is_idle:
            # Keep _next_screenshot_at due so capture fires promptly once user resumes activity.
            return False
        if self._next_screenshot_at is None or utc_now() < self._next_screenshot_at:
            return False

        record = self._perform_screenshot_capture()
        if record is not None:
            self._screenshot_retry_count = 0
            self._schedule_next_screenshot()
            return True

        self._screenshot_retry_count += 1
        if self._screenshot_retry_count <= _MAX_TRANSIENT_RETRIES:
            logger.warning(
                "Screenshot capture returned None (attempt %d/%d); retrying in %ds",
                self._screenshot_retry_count,
                _MAX_TRANSIENT_RETRIES,
                _TRANSIENT_RETRY_SECONDS,
            )
            self._schedule_next_screenshot(delay_seconds_override=_TRANSIENT_RETRY_SECONDS)
        else:
            logger.warning(
                "Screenshot capture failed %d consecutive times; resuming normal random interval",
                self._screenshot_retry_count,
            )
            self._screenshot_retry_count = 0
            self._schedule_next_screenshot()
        return False

    def _on_second_tick(self) -> None:
        self.stats_tick.emit()

    def _on_poll_tick(self, force_dt: float | None = None) -> None:
        if self._auth is None or self._session is None:
            return

        now = utc_now()
        cfg = self._auth.user.settings
        idle_threshold = max(15, int(cfg.get("idle_threshold_seconds", 120)))
        auto_lock_min = int(cfg.get("auto_lock_minutes", 15))

        idle_sec = self.tracker.get_idle_seconds()
        self._current_os_idle_seconds = idle_sec
        if auto_lock_min > 0 and idle_sec >= auto_lock_min * 60 and not self._auth.is_locked:
            self._auth.is_locked = True
            self.auto_lock_requested.emit()

        if self._session.status != SessionStatus.CHECKED_IN:
            self._last_poll_at = now
            return

        is_idle = idle_sec >= idle_threshold
        self._current_is_idle = is_idle

        dt_sec = force_dt
        if dt_sec is None:
            if self._last_poll_at is None:
                dt_sec = float(cfg.get("poll_interval_seconds", 2))
            else:
                raw_dt = (now - self._last_poll_at).total_seconds()
                max_cap = 43200.0 if is_idle else 30.0
                dt_sec = max(0.5, min(max_cap, raw_dt))
        self._last_poll_at = now

        if is_idle and not self._idle_backfilled_for_streak:
            # Retroactively reclassify the pre-threshold inactivity streak from active -> idle
            backfill = max(0.0, min(idle_sec - dt_sec, float(idle_threshold)))
            if backfill > 0.5:
                self.db.reclassify_recent_active_to_idle(
                    self._auth.user.id, self._session.id, backfill
                )
            self._idle_backfilled_for_streak = True
        elif not is_idle:
            self._idle_backfilled_for_streak = False

        own_title = self.own_title_provider() if self.own_title_provider else ""
        win_info = self.tracker.get_active_window(own_window_title=own_title)

        excluded = {a.lower() for a in cfg.get("excluded_apps", []) if isinstance(a, str)}
        if win_info.app_name.lower() in excluded:
            win_info = build_window_info("Private App", "Excluded from detailed logging")

        self._current_window = win_info
        self.db.record_activity_heartbeat(
            user_id=self._auth.user.id,
            session_id=self._session.id,
            timestamp=now,
            duration_seconds=dt_sec,
            app_name=win_info.app_name,
            window_title=win_info.window_title,
            category=win_info.category,
            is_browser=win_info.is_browser,
            browser_name=win_info.browser_name,
            page_title=win_info.page_title,
            is_idle=is_idle,
            status="idle" if is_idle else "active",
            web_app=win_info.web_app,
        )
        refreshed = self.db.get_session_by_id(self._session.id)
        if refreshed is not None:
            self._session = refreshed

        self.activity_recorded.emit(win_info, is_idle)

        # Safety-net trigger in case system sleep/wake or idle pause delayed the dedicated QTimer
        if (
            not is_idle
            and self._next_screenshot_at is not None
            and now >= self._next_screenshot_at
        ):
            self._try_capture_scheduled_screenshot()

    def _perform_screenshot_capture(self) -> ScreenshotRecord | None:
        if self._auth is None:
            return None
        if self._auth.user.settings.get("screenshot_permission_status") != "granted":
            return None
        img = capture_screen_image()
        if img is None:
            return None
        now = utc_now()
        encrypt = bool(self._auth.user.settings.get("encrypt_screenshots", True))
        path, is_enc, w, h, size_bytes = self.vault.save_screenshot(
            user_id=self._auth.user.id,
            image=img,
            captured_at=now,
            encrypt=encrypt,
            vault_key=self._auth.vault_key,
        )
        record = self.db.insert_screenshot(
            user_id=self._auth.user.id,
            session_id=self._session.id if self._session else None,
            captured_at=now,
            file_path=str(path),
            is_encrypted=is_enc,
            app_name=self._current_window.app_name,
            window_title=self._current_window.window_title,
            is_idle=self._current_is_idle,
            width=w,
            height=h,
            file_size_bytes=size_bytes,
        )
        self.screenshot_taken.emit(record)
        return record
        return record
