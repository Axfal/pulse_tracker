"""Offline-first queue and real-time background sync service for Pulse Tracker."""

from __future__ import annotations

import base64
import json
import logging
import threading
import urllib.error
import urllib.request
from typing import Any

from PySide6.QtCore import QObject, QTimer, Signal

from pulse_tracker.core.analytics import compute_dashboard_snapshot
from pulse_tracker.core.auth import AuthSession
from pulse_tracker.core.database import DatabaseManager, utc_now
from pulse_tracker.core.models import ScreenshotRecord, Timeframe
from pulse_tracker.tracking.platform_tracker import ActiveWindowInfo
from pulse_tracker.tracking.screenshot import ScreenshotVault

logger = logging.getLogger(__name__)


class SyncService(QObject):
    """Queues desktop telemetry/screenshots offline and flushes to Vercel + NeonDB when online."""

    sync_status_changed = Signal(bool, int, str)  # is_online, pending_count, status_text
    policy_synced = Signal(dict)
    auth_rejected = Signal(str)

    def __init__(
        self,
        db: DatabaseManager,
        vault: ScreenshotVault,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.db = db
        self.vault = vault
        self._auth: AuthSession | None = None
        self._worker_busy = False
        self._lock = threading.Lock()
        self._last_online = False

        self._timer = QTimer(self)
        self._timer.setInterval(10_000)
        self._timer.timeout.connect(self.trigger_sync)

    def attach_user(self, session: AuthSession) -> None:
        self._auth = session
        if session.api_token and session.api_base_url:
            self._timer.start()
            self.trigger_sync()
        else:
            self.sync_status_changed.emit(False, 0, "Local Mode")

    def detach_user(self) -> None:
        self._timer.stop()
        self._auth = None

    def enqueue_telemetry_snapshot(
        self,
        current_window: ActiveWindowInfo | None = None,
        is_idle: bool = False,
        flush_now: bool = False,
    ) -> None:
        """Queue current day sessions and app/web-app totals for sync."""
        if self._auth is None or not self._auth.api_token or not self._auth.api_base_url:
            return
        uid = self._auth.user.id
        now = utc_now()
        snap = compute_dashboard_snapshot(self.db, uid, Timeframe.DAILY, ref_dt=now)
        work_date = now.strftime("%Y-%m-%d")

        sessions_list = list(snap.sessions)
        active_sess = self.db.get_active_session(uid)
        if active_sess is not None and all(s.id != active_sess.id for s in sessions_list):
            sessions_list.append(active_sess)

        sessions_payload = []
        for s in sessions_list:
            sessions_payload.append(
                {
                    "client_session_id": s.id,
                    "status": s.status.value,
                    "checkin_at": s.checkin_at.isoformat(),
                    "checkout_at": s.checkout_at.isoformat() if s.checkout_at else None,
                    "active_seconds": round(s.active_seconds, 2),
                    "idle_seconds": round(s.idle_seconds, 2),
                    "break_seconds": round(s.break_seconds, 2),
                    "current_app": current_window.app_name if current_window else "",
                    "current_window": current_window.window_title if current_window else "",
                    "current_web_app": current_window.web_app if current_window else "",
                    "is_idle": is_idle,
                }
            )

        app_usages = []
        for app in snap.top_apps:
            app_usages.append(
                {
                    "work_date": work_date,
                    "app_name": app.app_name,
                    "category": app.category,
                    "is_browser": app.is_browser,
                    "browser_name": app.app_name if app.is_browser else "",
                    "web_app": "",
                    "active_seconds": round(app.active_seconds, 2),
                    "idle_seconds": round(app.idle_seconds, 2),
                    "total_seconds": round(app.total_seconds, 2),
                }
            )

        for wa in snap.web_apps:
            app_usages.append(
                {
                    "work_date": work_date,
                    "app_name": wa.browser_name,
                    "category": wa.category,
                    "is_browser": True,
                    "browser_name": wa.browser_name,
                    "web_app": wa.web_app,
                    "active_seconds": round(wa.active_seconds, 2),
                    "idle_seconds": round(wa.idle_seconds, 2),
                    "total_seconds": round(wa.total_seconds, 2),
                }
            )

        from datetime import timedelta

        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        day_end = day_start + timedelta(days=1)
        break_start = min(day_start, active_sess.checkin_at) if active_sess else day_start
        break_rows = self.db.list_break_intervals_in_range(uid, break_start, day_end)
        breaks_payload = [
            {
                "client_break_id": b["id"],
                "client_session_id": b["session_id"],
                "started_at": b["started_at"].isoformat() if b["started_at"] else now.isoformat(),
                "ended_at": b["ended_at"].isoformat() if b["ended_at"] else None,
                "duration_seconds": round(float(b["duration_seconds"]), 2),
                "reason": b["reason"],
            }
            for b in break_rows
        ]

        hourly_payload = [
            {
                "hour_start": b.start_at.isoformat(),
                "active_seconds": round(b.active_seconds, 2),
                "idle_seconds": round(b.idle_seconds, 2),
                "break_seconds": round(b.break_seconds, 2),
            }
            for b in snap.buckets
            if (b.active_seconds > 0 or b.idle_seconds > 0 or b.break_seconds > 0)
        ]

        self.db.enqueue_sync_item(
            uid,
            "telemetry",
            {
                "sessions": sessions_payload,
                "app_usages": app_usages,
                "breaks": breaks_payload,
                "hourly_buckets": hourly_payload,
            },
        )
        pending = self.db.count_pending_sync_items(uid)
        self.sync_status_changed.emit(
            self._last_online,
            pending,
            f"{'Online' if self._last_online else 'Offline'} • {pending} queued",
        )
        if flush_now:
            self.trigger_sync()

    def enqueue_screenshot(self, record: ScreenshotRecord) -> None:
        """Queue a newly captured screenshot for upload when online."""
        if self._auth is None or not self._auth.api_token or not self._auth.api_base_url:
            return
        raw_bytes = self.vault.load_image_bytes(record, self._auth.vault_key)
        if not raw_bytes:
            return
        b64 = base64.b64encode(raw_bytes).decode("ascii")
        self.db.enqueue_sync_item(
            self._auth.user.id,
            "screenshot",
            {
                "client_shot_id": f"{record.id}_{record.captured_at.strftime('%Y%m%d%H%M%S')}",
                "captured_at": record.captured_at.isoformat(),
                "app_name": record.app_name,
                "window_title": record.window_title,
                "is_idle": record.is_idle,
                "width": record.width,
                "height": record.height,
                "image_base64": b64,
            },
        )
        self.trigger_sync()

    def trigger_sync(self) -> None:
        if self._auth is None or not self._auth.api_token or not self._auth.api_base_url:
            return
        with self._lock:
            if self._worker_busy:
                return
            self._worker_busy = True

        auth = self._auth
        t = threading.Thread(target=self._run_sync_cycle, args=(auth,), daemon=True)
        t.start()

    def _run_sync_cycle(self, auth: AuthSession) -> None:
        is_online = False
        auth_error_msg = ""
        try:
            base = auth.api_base_url.rstrip("/")
            token = auth.api_token

            # 1. Fetch latest Admin policy (emit to GUI thread for thread-safe DB/settings merge)
            policy_data = self._http_json("GET", f"{base}/api/sync/policy", None, token)
            is_online = True
            if isinstance(policy_data, dict) and "idle_threshold_seconds" in policy_data:
                self.policy_synced.emit(policy_data)

            # 2. Flush pending queue items
            pending_rows = self.db.list_pending_sync_items(auth.user.id, limit=40)
            for row in pending_rows:
                item_id = int(row["id"])
                kind = str(row["kind"])
                payload = json.loads(str(row["payload_json"]))
                endpoint = (
                    f"{base}/api/sync/screenshots"
                    if kind == "screenshot"
                    else f"{base}/api/sync/telemetry"
                )
                try:
                    self._http_json("POST", endpoint, payload, token)
                    self.db.mark_sync_item_sent(item_id)
                except urllib.error.HTTPError as exc:
                    self.db.increment_sync_attempt(item_id)
                    if exc.code in (401, 403):
                        auth_error_msg = "Session rejected by Admin (disabled or expired)."
                        logger.warning("Sync auth rejected (%s) for %s", exc.code, kind)
                        break
                    logger.debug("Sync HTTP %s for %s item %s", exc.code, kind, item_id)
                    is_online = False
                    break
                except Exception as exc:
                    self.db.increment_sync_attempt(item_id)
                    logger.debug("Sync failed for %s item %s: %s", kind, item_id, exc)
                    is_online = False
                    break
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                auth_error_msg = "Session rejected by Admin (disabled or expired)."
                logger.warning("Policy sync auth rejected (%s)", exc.code)
            is_online = False
        except Exception as exc:
            logger.debug("Sync cycle offline/error: %s", exc)
            is_online = False
        finally:
            self._last_online = is_online
            rem = self.db.count_pending_sync_items(auth.user.id)
            if auth_error_msg:
                self.auth_rejected.emit(auth_error_msg)
                label = f"Auth Rejected • {rem} queued"
            else:
                label = (
                    "Online • Synced"
                    if (is_online and rem == 0)
                    else f"{'Online' if is_online else 'Offline'} • {rem} queued"
                )
            self.sync_status_changed.emit(is_online, rem, label)
            with self._lock:
                self._worker_busy = False

    @staticmethod
    def _http_json(
        method: str, url: str, payload: dict[str, Any] | None, token: str
    ) -> dict[str, Any]:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {
            "Accept": "application/json",
            "Authorization": f"Bearer {token}",
        }
        if data is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=10.0) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else {}
