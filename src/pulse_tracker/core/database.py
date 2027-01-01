"""Thread-safe local SQLite storage engine for Pulse Tracker."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pulse_tracker.config import DEFAULT_SETTINGS, secure_file_permissions
from pulse_tracker.core.models import (
    ActivityEvent,
    ScreenshotRecord,
    SessionStatus,
    User,
    WorkSession,
)

SCHEMA_VERSION = 1


def utc_now() -> datetime:
    """Return current local-aware datetime normalized with timezone."""
    return datetime.now().astimezone()


def _dt_to_iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.astimezone()
    return dt.isoformat()


def _iso_to_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc).astimezone()
    return dt


class DatabaseManager:
    """Thread-safe SQLite repository with WAL journaling and parameterized queries."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            str(self.db_path),
            check_same_thread=False,
            isolation_level=None,
        )
        self._conn.row_factory = sqlite3.Row
        self._initialize()
        secure_file_permissions(self.db_path)

    def _initialize(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL;")
            cur.execute("PRAGMA foreign_keys=ON;")
            cur.execute("PRAGMA synchronous=NORMAL;")
            cur.executescript(
                """
                CREATE TABLE IF NOT EXISTS app_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    full_name TEXT NOT NULL,
                    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'Member',
                    created_at TEXT NOT NULL,
                    last_login_at TEXT,
                    encryption_salt BLOB NOT NULL,
                    wrapped_vault_key TEXT NOT NULL,
                    settings_json TEXT NOT NULL DEFAULT '{}',
                    remote_id INTEGER,
                    api_token TEXT NOT NULL DEFAULT '',
                    api_base_url TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS persistent_session (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    api_token TEXT NOT NULL DEFAULT '',
                    api_base_url TEXT NOT NULL DEFAULT '',
                    wrapped_vault_local TEXT NOT NULL,
                    saved_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sync_queue (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    kind TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    attempts INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    sent_at TEXT
                );

                CREATE INDEX IF NOT EXISTS idx_sync_queue_pending
                    ON sync_queue(user_id, status, id);

                CREATE TABLE IF NOT EXISTS work_sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    status TEXT NOT NULL,
                    checkin_at TEXT NOT NULL,
                    checkout_at TEXT,
                    active_seconds REAL NOT NULL DEFAULT 0.0,
                    idle_seconds REAL NOT NULL DEFAULT 0.0,
                    break_seconds REAL NOT NULL DEFAULT 0.0,
                    notes TEXT NOT NULL DEFAULT ''
                );

                CREATE INDEX IF NOT EXISTS idx_sessions_user_checkin
                    ON work_sessions(user_id, checkin_at);

                CREATE TABLE IF NOT EXISTS break_intervals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id INTEGER NOT NULL REFERENCES work_sessions(id) ON DELETE CASCADE,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    started_at TEXT NOT NULL,
                    ended_at TEXT,
                    duration_seconds REAL NOT NULL DEFAULT 0.0,
                    reason TEXT NOT NULL DEFAULT 'Break'
                );

                CREATE TABLE IF NOT EXISTS activity_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    session_id INTEGER NOT NULL REFERENCES work_sessions(id) ON DELETE CASCADE,
                    timestamp TEXT NOT NULL,
                    end_timestamp TEXT NOT NULL,
                    duration_seconds REAL NOT NULL,
                    app_name TEXT NOT NULL,
                    window_title TEXT NOT NULL,
                    category TEXT NOT NULL,
                    is_browser INTEGER NOT NULL DEFAULT 0,
                    browser_name TEXT NOT NULL DEFAULT '',
                    page_title TEXT NOT NULL DEFAULT '',
                    web_app TEXT NOT NULL DEFAULT '',
                    is_idle INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'active'
                );

                CREATE INDEX IF NOT EXISTS idx_events_user_time
                    ON activity_events(user_id, timestamp, end_timestamp);
                CREATE INDEX IF NOT EXISTS idx_events_session
                    ON activity_events(session_id, id DESC);

                CREATE TABLE IF NOT EXISTS screenshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    session_id INTEGER REFERENCES work_sessions(id) ON DELETE SET NULL,
                    captured_at TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    is_encrypted INTEGER NOT NULL DEFAULT 1,
                    app_name TEXT NOT NULL DEFAULT '',
                    window_title TEXT NOT NULL DEFAULT '',
                    is_idle INTEGER NOT NULL DEFAULT 0,
                    width INTEGER NOT NULL DEFAULT 0,
                    height INTEGER NOT NULL DEFAULT 0,
                    file_size_bytes INTEGER NOT NULL DEFAULT 0
                );

                CREATE INDEX IF NOT EXISTS idx_screenshots_user_time
                    ON screenshots(user_id, captured_at DESC);
                """
            )
            cur.execute(
                "INSERT OR REPLACE INTO app_meta(key, value) VALUES (?, ?)",
                ("schema_version", str(SCHEMA_VERSION)),
            )
            # Safe schema migration for existing DBs
            cols = {
                str(r["name"])
                for r in cur.execute("PRAGMA table_info(activity_events)").fetchall()
            }
            if "web_app" not in cols:
                cur.execute(
                    "ALTER TABLE activity_events ADD COLUMN web_app TEXT NOT NULL DEFAULT ''"
                )
            u_cols = {
                str(r["name"])
                for r in cur.execute("PRAGMA table_info(users)").fetchall()
            }
            if "remote_id" not in u_cols:
                cur.execute("ALTER TABLE users ADD COLUMN remote_id INTEGER")
            if "api_token" not in u_cols:
                cur.execute("ALTER TABLE users ADD COLUMN api_token TEXT NOT NULL DEFAULT ''")
            if "api_base_url" not in u_cols:
                cur.execute("ALTER TABLE users ADD COLUMN api_base_url TEXT NOT NULL DEFAULT ''")

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ------------------------------------------------------------------
    # Users
    # ------------------------------------------------------------------
    def count_users(self) -> int:
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()
            return int(row["cnt"]) if row else 0

    def list_usernames(self) -> list[str]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT username FROM users ORDER BY last_login_at DESC, id ASC"
            ).fetchall()
            return [str(r["username"]) for r in rows]

    def create_user(
        self,
        full_name: str,
        username: str,
        password_hash: str,
        role: str,
        encryption_salt: bytes,
        wrapped_vault_key: str,
        settings: dict[str, Any] | None = None,
    ) -> User:
        now = utc_now()
        merged_settings = {**DEFAULT_SETTINGS, **(settings or {})}
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO users (
                    full_name, username, password_hash, role,
                    created_at, last_login_at, encryption_salt, wrapped_vault_key, settings_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    full_name.strip(),
                    username.strip(),
                    password_hash,
                    role.strip() or "Member",
                    _dt_to_iso(now),
                    _dt_to_iso(now),
                    encryption_salt,
                    wrapped_vault_key,
                    json.dumps(merged_settings),
                ),
            )
            user_id = int(cur.lastrowid)
        user = self.get_user_by_id(user_id)
        assert user is not None
        return user

    def get_user_auth_row(self, identifier: str) -> sqlite3.Row | None:
        """Fetch raw auth row matching username (case-insensitive) or exact full_name."""
        ident = identifier.strip()
        with self._lock:
            row = self._conn.execute(
                """
                SELECT * FROM users
                WHERE username = ? COLLATE NOCASE
                   OR full_name = ? COLLATE NOCASE
                ORDER BY CASE WHEN username = ? COLLATE NOCASE THEN 0 ELSE 1 END
                LIMIT 1
                """,
                (ident, ident, ident),
            ).fetchone()
            return row

    def get_user_by_id(self, user_id: int) -> User | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            return self._row_to_user(row) if row else None

    def update_last_login(self, user_id: int) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE users SET last_login_at = ? WHERE id = ?",
                (_dt_to_iso(utc_now()), user_id),
            )

    def update_user_settings(self, user_id: int, settings: dict[str, Any]) -> User:
        merged = {**DEFAULT_SETTINGS, **settings}
        with self._lock:
            self._conn.execute(
                "UPDATE users SET settings_json = ? WHERE id = ?",
                (json.dumps(merged), user_id),
            )
        user = self.get_user_by_id(user_id)
        assert user is not None
        return user

    def update_user_profile(self, user_id: int, full_name: str, role: str) -> User:
        with self._lock:
            self._conn.execute(
                "UPDATE users SET full_name = ?, role = ? WHERE id = ?",
                (full_name.strip(), role.strip() or "Member", user_id),
            )
        user = self.get_user_by_id(user_id)
        assert user is not None
        return user

    def update_user_credentials(
        self,
        user_id: int,
        new_password_hash: str,
        new_salt: bytes,
        new_wrapped_vault_key: str,
    ) -> None:
        with self._lock:
            self._conn.execute(
                """
                UPDATE users
                SET password_hash = ?, encryption_salt = ?, wrapped_vault_key = ?
                WHERE id = ?
                """,
                (new_password_hash, new_salt, new_wrapped_vault_key, user_id),
            )

    def upsert_remote_user(
        self,
        remote_id: int,
        full_name: str,
        username: str,
        role: str,
        password_hash: str,
        encryption_salt: bytes,
        wrapped_vault_key: str,
        api_token: str,
        api_base_url: str,
        settings: dict[str, Any] | None = None,
    ) -> tuple[User, bytes | None]:
        """Insert or update a remote Admin-managed user in local SQLite cache."""
        now = utc_now()
        merged_settings = {**DEFAULT_SETTINGS, **(settings or {})}
        with self._lock:
            existing = self.get_user_auth_row(username)
            if existing is not None:
                uid = int(existing["id"])
                prev_settings = json.loads(existing["settings_json"] or "{}")
                combined_settings = {**prev_settings, **merged_settings}
                self._conn.execute(
                    """
                    UPDATE users
                    SET full_name = ?, role = ?, password_hash = ?,
                        last_login_at = ?, remote_id = ?, api_token = ?, api_base_url = ?,
                        settings_json = ?
                    WHERE id = ?
                    """,
                    (
                        full_name.strip(),
                        role.strip() or "Member",
                        password_hash,
                        _dt_to_iso(now),
                        remote_id,
                        api_token,
                        api_base_url,
                        json.dumps(combined_settings),
                        uid,
                    ),
                )
            else:
                cur = self._conn.execute(
                    """
                    INSERT INTO users (
                        full_name, username, password_hash, role,
                        created_at, last_login_at, encryption_salt, wrapped_vault_key,
                        settings_json, remote_id, api_token, api_base_url
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        full_name.strip(),
                        username.strip(),
                        password_hash,
                        role.strip() or "Member",
                        _dt_to_iso(now),
                        _dt_to_iso(now),
                        encryption_salt,
                        wrapped_vault_key,
                        json.dumps(merged_settings),
                        remote_id,
                        api_token,
                        api_base_url,
                    ),
                )
                uid = int(cur.lastrowid)
        user = self.get_user_by_id(uid)
        assert user is not None
        return user, None

    def save_persistent_session(
        self,
        user_id: int,
        api_token: str,
        api_base_url: str,
        wrapped_vault_local: str,
    ) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO persistent_session (id, user_id, api_token, api_base_url, wrapped_vault_local, saved_at)
                VALUES (1, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    user_id = excluded.user_id,
                    api_token = excluded.api_token,
                    api_base_url = excluded.api_base_url,
                    wrapped_vault_local = excluded.wrapped_vault_local,
                    saved_at = excluded.saved_at
                """,
                (user_id, api_token, api_base_url, wrapped_vault_local, _dt_to_iso(utc_now())),
            )

    def get_persistent_session(self) -> sqlite3.Row | None:
        with self._lock:
            return self._conn.execute("SELECT * FROM persistent_session WHERE id = 1").fetchone()

    def clear_persistent_session(self) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM persistent_session")

    def enqueue_sync_item(self, user_id: int, kind: str, payload: dict[str, Any]) -> int:
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO sync_queue (user_id, kind, payload_json, status, attempts, created_at)
                VALUES (?, ?, ?, 'pending', 0, ?)
                """,
                (user_id, kind, json.dumps(payload), _dt_to_iso(utc_now())),
            )
            return int(cur.lastrowid)

    def list_pending_sync_items(self, user_id: int, limit: int = 50) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(
                """
                SELECT * FROM sync_queue
                WHERE user_id = ? AND status = 'pending'
                ORDER BY id ASC
                LIMIT ?
                """,
                (user_id, limit),
            ).fetchall()

    def mark_sync_item_sent(self, item_id: int) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE sync_queue SET status = 'sent', sent_at = ? WHERE id = ?",
                (_dt_to_iso(utc_now()), item_id),
            )

    def increment_sync_attempt(self, item_id: int) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE sync_queue SET attempts = attempts + 1 WHERE id = ?",
                (item_id,),
            )

    def count_pending_sync_items(self, user_id: int) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) AS cnt FROM sync_queue WHERE user_id = ? AND status = 'pending'",
                (user_id,),
            ).fetchone()
            return int(row["cnt"]) if row else 0

    @staticmethod
    def _row_to_user(row: sqlite3.Row) -> User:
        raw_settings = json.loads(row["settings_json"] or "{}")
        settings = {**DEFAULT_SETTINGS, **raw_settings}
        keys = set(row.keys())
        return User(
            id=int(row["id"]),
            full_name=str(row["full_name"]),
            username=str(row["username"]),
            role=str(row["role"]),
            created_at=_iso_to_dt(row["created_at"]) or utc_now(),
            last_login_at=_iso_to_dt(row["last_login_at"]),
            encryption_salt=bytes(row["encryption_salt"]),
            settings=settings,
            remote_id=int(row["remote_id"]) if "remote_id" in keys and row["remote_id"] is not None else None,
            api_token=str(row["api_token"]) if "api_token" in keys else "",
            api_base_url=str(row["api_base_url"]) if "api_base_url" in keys else "",
        )

    # ------------------------------------------------------------------
    # Work Sessions (Check In / Break / Check Out)
    # ------------------------------------------------------------------
    def get_active_session(self, user_id: int) -> WorkSession | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT * FROM work_sessions
                WHERE user_id = ? AND status IN ('checked_in', 'on_break')
                ORDER BY id DESC LIMIT 1
                """,
                (user_id,),
            ).fetchone()
            return self._row_to_session(row) if row else None

    def create_work_session(self, user_id: int, checkin_at: datetime | None = None) -> WorkSession:
        ts = checkin_at or utc_now()
        with self._lock:
            self.close_orphan_sessions(user_id)
            cur = self._conn.execute(
                """
                INSERT INTO work_sessions (user_id, status, checkin_at)
                VALUES (?, ?, ?)
                """,
                (user_id, SessionStatus.CHECKED_IN.value, _dt_to_iso(ts)),
            )
            sid = int(cur.lastrowid)
        session = self.get_session_by_id(sid)
        assert session is not None
        return session

    def get_session_by_id(self, session_id: int) -> WorkSession | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM work_sessions WHERE id = ?", (session_id,)
            ).fetchone()
            return self._row_to_session(row) if row else None

    def start_break(self, user_id: int, session_id: int, reason: str = "Break") -> WorkSession:
        now = utc_now()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO break_intervals (session_id, user_id, started_at, reason)
                VALUES (?, ?, ?, ?)
                """,
                (session_id, user_id, _dt_to_iso(now), reason),
            )
            self._conn.execute(
                "UPDATE work_sessions SET status = ? WHERE id = ? AND user_id = ?",
                (SessionStatus.ON_BREAK.value, session_id, user_id),
            )
        session = self.get_session_by_id(session_id)
        assert session is not None
        return session

    def resume_from_break(self, user_id: int, session_id: int) -> WorkSession:
        now = utc_now()
        with self._lock:
            open_break = self._conn.execute(
                """
                SELECT * FROM break_intervals
                WHERE session_id = ? AND user_id = ? AND ended_at IS NULL
                ORDER BY id DESC LIMIT 1
                """,
                (session_id, user_id),
            ).fetchone()
            if open_break:
                started = _iso_to_dt(open_break["started_at"]) or now
                dur = max(0.0, (now - started).total_seconds())
                self._conn.execute(
                    """
                    UPDATE break_intervals
                    SET ended_at = ?, duration_seconds = ?
                    WHERE id = ?
                    """,
                    (_dt_to_iso(now), dur, open_break["id"]),
                )
                self._conn.execute(
                    """
                    UPDATE work_sessions
                    SET break_seconds = break_seconds + ?, status = ?
                    WHERE id = ?
                    """,
                    (dur, SessionStatus.CHECKED_IN.value, session_id),
                )
            else:
                self._conn.execute(
                    "UPDATE work_sessions SET status = ? WHERE id = ? AND user_id = ?",
                    (SessionStatus.CHECKED_IN.value, session_id, user_id),
                )
        session = self.get_session_by_id(session_id)
        assert session is not None
        return session

    def checkout_session(
        self, user_id: int, session_id: int, notes: str = "", checkout_at: datetime | None = None
    ) -> WorkSession:
        now = checkout_at or utc_now()
        with self._lock:
            session = self.get_session_by_id(session_id)
            if session and session.status == SessionStatus.ON_BREAK:
                self.resume_from_break(user_id, session_id)
            self._conn.execute(
                """
                UPDATE work_sessions
                SET status = ?, checkout_at = ?, notes = ?
                WHERE id = ? AND user_id = ?
                """,
                (SessionStatus.CHECKED_OUT.value, _dt_to_iso(now), notes, session_id, user_id),
            )
        updated = self.get_session_by_id(session_id)
        assert updated is not None
        return updated

    def close_orphan_sessions(self, user_id: int) -> None:
        """Close any lingering open sessions (e.g. after unexpected shutdown)."""
        now = utc_now()
        with self._lock:
            rows = self._conn.execute(
                "SELECT id FROM work_sessions WHERE user_id = ? AND status IN ('checked_in', 'on_break')",
                (user_id,),
            ).fetchall()
            for r in rows:
                self.checkout_session(user_id, int(r["id"]), notes="Auto-closed", checkout_at=now)

    def get_open_break_start(self, session_id: int) -> datetime | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT started_at FROM break_intervals
                WHERE session_id = ? AND ended_at IS NULL
                ORDER BY id DESC LIMIT 1
                """,
                (session_id,),
            ).fetchone()
            return _iso_to_dt(row["started_at"]) if row else None

    def list_sessions_in_range(
        self, user_id: int, start: datetime, end: datetime
    ) -> list[WorkSession]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM work_sessions
                WHERE user_id = ? AND checkin_at >= ? AND checkin_at < ?
                ORDER BY checkin_at DESC
                """,
                (user_id, _dt_to_iso(start), _dt_to_iso(end)),
            ).fetchall()
            return [self._row_to_session(r) for r in rows]

    def list_break_intervals_in_range(
        self, user_id: int, start: datetime, end: datetime
    ) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM break_intervals
                WHERE user_id = ? AND started_at >= ? AND started_at < ?
                ORDER BY started_at DESC
                """,
                (user_id, _dt_to_iso(start), _dt_to_iso(end)),
            ).fetchall()
            return [
                {
                    "id": int(r["id"]),
                    "session_id": int(r["session_id"]),
                    "started_at": _iso_to_dt(r["started_at"]),
                    "ended_at": _iso_to_dt(r["ended_at"]),
                    "duration_seconds": float(r["duration_seconds"]),
                    "reason": str(r["reason"]),
                }
                for r in rows
            ]

    def get_first_checkin_today(
        self, user_id: int, ref_dt: datetime | None = None
    ) -> datetime | None:
        """Return the earliest check-in timestamp for the user on the reference calendar day."""
        now = ref_dt or utc_now()
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        from datetime import timedelta

        day_end = day_start + timedelta(days=1)
        with self._lock:
            row = self._conn.execute(
                """
                SELECT MIN(checkin_at) AS first_in FROM work_sessions
                WHERE user_id = ? AND checkin_at >= ? AND checkin_at < ?
                """,
                (user_id, _dt_to_iso(day_start), _dt_to_iso(day_end)),
            ).fetchone()
            return _iso_to_dt(row["first_in"]) if row and row["first_in"] else None

    @staticmethod
    def _row_to_session(row: sqlite3.Row) -> WorkSession:
        return WorkSession(
            id=int(row["id"]),
            user_id=int(row["user_id"]),
            status=SessionStatus(str(row["status"])),
            checkin_at=_iso_to_dt(row["checkin_at"]) or utc_now(),
            checkout_at=_iso_to_dt(row["checkout_at"]),
            active_seconds=float(row["active_seconds"]),
            idle_seconds=float(row["idle_seconds"]),
            break_seconds=float(row["break_seconds"]),
            notes=str(row["notes"] or ""),
        )

    # ------------------------------------------------------------------
    # Activity Events (Heartbeat Merging)
    # ------------------------------------------------------------------
    def record_activity_heartbeat(
        self,
        user_id: int,
        session_id: int,
        timestamp: datetime,
        duration_seconds: float,
        app_name: str,
        window_title: str,
        category: str,
        is_browser: bool,
        browser_name: str,
        page_title: str,
        is_idle: bool,
        status: str = "active",
        web_app: str = "",
    ) -> int:
        """Record or merge a consecutive activity heartbeat for the active session."""
        if duration_seconds <= 0:
            return 0
        end_ts = timestamp.timestamp() + duration_seconds
        end_dt = datetime.fromtimestamp(end_ts, tz=timestamp.tzinfo or timezone.utc)
        merge_gap = max(12.0, duration_seconds * 3.0)

        with self._lock:
            last = self._conn.execute(
                """
                SELECT * FROM activity_events
                WHERE session_id = ? AND user_id = ?
                ORDER BY id DESC LIMIT 1
                """,
                (session_id, user_id),
            ).fetchone()

            merged_id = 0
            if last is not None:
                last_end = _iso_to_dt(last["end_timestamp"])
                same_context = (
                    last["app_name"] == app_name
                    and last["window_title"] == window_title
                    and (last["web_app"] or "") == web_app
                    and bool(last["is_idle"]) == is_idle
                    and last["status"] == status
                )
                if (
                    same_context
                    and last_end is not None
                    and abs((timestamp - last_end).total_seconds()) <= merge_gap
                ):
                    new_dur = float(last["duration_seconds"]) + duration_seconds
                    self._conn.execute(
                        """
                        UPDATE activity_events
                        SET end_timestamp = ?, duration_seconds = ?
                        WHERE id = ?
                        """,
                        (_dt_to_iso(end_dt), new_dur, last["id"]),
                    )
                    merged_id = int(last["id"])

            if merged_id == 0:
                cur = self._conn.execute(
                    """
                    INSERT INTO activity_events (
                        user_id, session_id, timestamp, end_timestamp, duration_seconds,
                        app_name, window_title, category, is_browser, browser_name,
                        page_title, web_app, is_idle, status
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        user_id,
                        session_id,
                        _dt_to_iso(timestamp),
                        _dt_to_iso(end_dt),
                        duration_seconds,
                        app_name,
                        window_title,
                        category,
                        1 if is_browser else 0,
                        browser_name,
                        page_title,
                        web_app,
                        1 if is_idle else 0,
                        status,
                    ),
                )
                merged_id = int(cur.lastrowid)

            if is_idle:
                self._conn.execute(
                    "UPDATE work_sessions SET idle_seconds = idle_seconds + ? WHERE id = ?",
                    (duration_seconds, session_id),
                )
            else:
                self._conn.execute(
                    "UPDATE work_sessions SET active_seconds = active_seconds + ? WHERE id = ?",
                    (duration_seconds, session_id),
                )
            return merged_id

    def reclassify_recent_active_to_idle(
        self,
        user_id: int,
        session_id: int,
        seconds_to_reclassify: float,
    ) -> float:
        """Convert the trailing active seconds of a session into idle time upon crossing AFK threshold."""
        if seconds_to_reclassify <= 0.5:
            return 0.0

        remaining = float(seconds_to_reclassify)
        reclassified = 0.0
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM activity_events
                WHERE session_id = ? AND user_id = ? AND is_idle = 0
                ORDER BY id DESC
                LIMIT 50
                """,
                (session_id, user_id),
            ).fetchall()

            for row in rows:
                if remaining <= 0.05:
                    break
                ev_id = int(row["id"])
                dur = float(row["duration_seconds"])
                ev_start = _iso_to_dt(row["timestamp"]) or utc_now()
                ev_end = _iso_to_dt(row["end_timestamp"]) or ev_start

                if dur <= remaining + 0.05:
                    self._conn.execute(
                        "UPDATE activity_events SET is_idle = 1, status = 'idle' WHERE id = ?",
                        (ev_id,),
                    )
                    reclassified += dur
                    remaining -= dur
                else:
                    # Split trailing `remaining` seconds into a new idle event
                    keep_active = dur - remaining
                    split_ts = datetime.fromtimestamp(
                        ev_end.timestamp() - remaining, tz=ev_end.tzinfo or timezone.utc
                    )
                    self._conn.execute(
                        """
                        UPDATE activity_events
                        SET end_timestamp = ?, duration_seconds = ?
                        WHERE id = ?
                        """,
                        (_dt_to_iso(split_ts), keep_active, ev_id),
                    )
                    self._conn.execute(
                        """
                        INSERT INTO activity_events (
                            user_id, session_id, timestamp, end_timestamp, duration_seconds,
                            app_name, window_title, category, is_browser, browser_name,
                            page_title, web_app, is_idle, status
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 'idle')
                        """,
                        (
                            user_id,
                            session_id,
                            _dt_to_iso(split_ts),
                            _dt_to_iso(ev_end),
                            remaining,
                            row["app_name"],
                            row["window_title"],
                            row["category"],
                            int(row["is_browser"]),
                            row["browser_name"],
                            row["page_title"],
                            row["web_app"] if "web_app" in row.keys() else "",
                        ),
                    )
                    reclassified += remaining
                    remaining = 0.0

            if reclassified > 0:
                self._conn.execute(
                    """
                    UPDATE work_sessions
                    SET active_seconds = MAX(0.0, active_seconds - ?),
                        idle_seconds = idle_seconds + ?
                    WHERE id = ? AND user_id = ?
                    """,
                    (reclassified, reclassified, session_id, user_id),
                )
        return reclassified

    def insert_seeded_session_and_events(
        self,
        user_id: int,
        session: WorkSession,
        events: list[dict[str, Any]],
    ) -> int:
        """Bulk insert a complete session and its activity events (used in tests/historical imports)."""
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO work_sessions (
                    user_id, status, checkin_at, checkout_at,
                    active_seconds, idle_seconds, break_seconds, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    session.status.value,
                    _dt_to_iso(session.checkin_at),
                    _dt_to_iso(session.checkout_at),
                    session.active_seconds,
                    session.idle_seconds,
                    session.break_seconds,
                    session.notes,
                ),
            )
            sid = int(cur.lastrowid)
            for ev in events:
                self._conn.execute(
                    """
                    INSERT INTO activity_events (
                        user_id, session_id, timestamp, end_timestamp, duration_seconds,
                        app_name, window_title, category, is_browser, browser_name,
                        page_title, web_app, is_idle, status
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        user_id,
                        sid,
                        _dt_to_iso(ev["timestamp"]),
                        _dt_to_iso(ev["end_timestamp"]),
                        ev["duration_seconds"],
                        ev["app_name"],
                        ev["window_title"],
                        ev["category"],
                        1 if ev.get("is_browser") else 0,
                        ev.get("browser_name", ""),
                        ev.get("page_title", ""),
                        ev.get("web_app", ""),
                        1 if ev.get("is_idle") else 0,
                        ev.get("status", "idle" if ev.get("is_idle") else "active"),
                    ),
                )
            return sid

    def list_events_in_range(
        self, user_id: int, start: datetime, end: datetime
    ) -> list[ActivityEvent]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM activity_events
                WHERE user_id = ? AND timestamp >= ? AND timestamp < ?
                ORDER BY timestamp ASC
                """,
                (user_id, _dt_to_iso(start), _dt_to_iso(end)),
            ).fetchall()
            return [self._row_to_event(r) for r in rows]

    @staticmethod
    def _row_to_event(row: sqlite3.Row) -> ActivityEvent:
        return ActivityEvent(
            id=int(row["id"]),
            user_id=int(row["user_id"]),
            session_id=int(row["session_id"]),
            timestamp=_iso_to_dt(row["timestamp"]) or utc_now(),
            end_timestamp=_iso_to_dt(row["end_timestamp"]) or utc_now(),
            duration_seconds=float(row["duration_seconds"]),
            app_name=str(row["app_name"]),
            window_title=str(row["window_title"]),
            category=str(row["category"]),
            is_browser=bool(row["is_browser"]),
            browser_name=str(row["browser_name"]),
            page_title=str(row["page_title"]),
            web_app=str(row["web_app"]) if "web_app" in row.keys() else "",
            is_idle=bool(row["is_idle"]),
            status=str(row["status"]),
        )

    # ------------------------------------------------------------------
    # Screenshots
    # ------------------------------------------------------------------
    def insert_screenshot(
        self,
        user_id: int,
        session_id: int | None,
        captured_at: datetime,
        file_path: str,
        is_encrypted: bool,
        app_name: str,
        window_title: str,
        is_idle: bool,
        width: int,
        height: int,
        file_size_bytes: int,
    ) -> ScreenshotRecord:
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO screenshots (
                    user_id, session_id, captured_at, file_path, is_encrypted,
                    app_name, window_title, is_idle, width, height, file_size_bytes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    session_id,
                    _dt_to_iso(captured_at),
                    file_path,
                    1 if is_encrypted else 0,
                    app_name,
                    window_title,
                    1 if is_idle else 0,
                    width,
                    height,
                    file_size_bytes,
                ),
            )
            shot_id = int(cur.lastrowid)
            row = self._conn.execute(
                "SELECT * FROM screenshots WHERE id = ?", (shot_id,)
            ).fetchone()
            assert row is not None
            return self._row_to_screenshot(row)

    def list_screenshots(
        self,
        user_id: int,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 200,
    ) -> list[ScreenshotRecord]:
        with self._lock:
            if start is not None and end is not None:
                rows = self._conn.execute(
                    """
                    SELECT * FROM screenshots
                    WHERE user_id = ? AND captured_at >= ? AND captured_at < ?
                    ORDER BY captured_at DESC
                    LIMIT ?
                    """,
                    (user_id, _dt_to_iso(start), _dt_to_iso(end), limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    """
                    SELECT * FROM screenshots
                    WHERE user_id = ?
                    ORDER BY captured_at DESC
                    LIMIT ?
                    """,
                    (user_id, limit),
                ).fetchall()
            return [self._row_to_screenshot(r) for r in rows]

    def delete_screenshot(self, user_id: int, screenshot_id: int) -> str | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT file_path FROM screenshots WHERE id = ? AND user_id = ?",
                (screenshot_id, user_id),
            ).fetchone()
            if not row:
                return None
            file_path = str(row["file_path"])
            self._conn.execute(
                "DELETE FROM screenshots WHERE id = ? AND user_id = ?",
                (screenshot_id, user_id),
            )
            return file_path

    @staticmethod
    def _row_to_screenshot(row: sqlite3.Row) -> ScreenshotRecord:
        return ScreenshotRecord(
            id=int(row["id"]),
            user_id=int(row["user_id"]),
            session_id=int(row["session_id"]) if row["session_id"] is not None else None,
            captured_at=_iso_to_dt(row["captured_at"]) or utc_now(),
            file_path=str(row["file_path"]),
            is_encrypted=bool(row["is_encrypted"]),
            app_name=str(row["app_name"]),
            window_title=str(row["window_title"]),
            is_idle=bool(row["is_idle"]),
            width=int(row["width"]),
            height=int(row["height"]),
            file_size_bytes=int(row["file_size_bytes"]),
        )
