import { NextRequest, NextResponse } from "next/server";
import { getAdminFromRequest } from "@/lib/auth-guard";
import { ensureSchema, sql } from "@/lib/db";

function computeDefaultBounds(timeframe: string): {
  startAt: string;
  endAt: string;
  startDate: string;
  endDate: string;
} {
  const now = new Date();
  const dayStart = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate()));
  const dayEnd = new Date(dayStart.getTime() + 86_400_000);

  let start = dayStart;
  let end = dayEnd;
  if (timeframe === "weekly") {
    start = new Date(dayStart.getTime() - 6 * 86_400_000);
  } else if (timeframe === "monthly") {
    start = new Date(dayStart.getTime() - 29 * 86_400_000);
  } else if (timeframe === "yearly") {
    start = new Date(Date.UTC(now.getUTCFullYear(), 0, 1));
    end = new Date(Date.UTC(now.getUTCFullYear() + 1, 0, 1));
  }

  return {
    startAt: start.toISOString(),
    endAt: end.toISOString(),
    startDate: start.toISOString().slice(0, 10),
    endDate: new Date(end.getTime() - 86_400_000).toISOString().slice(0, 10),
  };
}

function parseIsoParam(value: string | null, fallback: string): string {
  if (!value) return fallback;
  const ms = Date.parse(value);
  return Number.isFinite(ms) ? new Date(ms).toISOString() : fallback;
}

function parseDateParam(value: string | null, fallback: string): string {
  if (value && /^\d{4}-\d{2}-\d{2}$/.test(value)) {
    return value;
  }
  return fallback;
}

export async function GET(
  req: NextRequest,
  context: { params: Promise<{ id: string }> }
) {
  try {
    const admin = await getAdminFromRequest(req);
    if (!admin) {
      return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
    }
    await ensureSchema();

    const { id } = await context.params;
    const userId = Number(id);
    if (!Number.isFinite(userId)) {
      return NextResponse.json({ error: "Invalid user ID" }, { status: 400 });
    }

    const userRows = await sql`
      SELECT
        u.id, u.full_name, u.username, u.role, u.is_active,
        u.created_at, u.last_login_at, u.last_seen_at,
        COALESCE((
          SELECT ws.status FROM work_sessions ws
          WHERE ws.user_id = u.id
          ORDER BY ws.updated_at DESC LIMIT 1
        ), 'checked_out') AS live_status,
        COALESCE((
          SELECT ws.current_app FROM work_sessions ws
          WHERE ws.user_id = u.id
          ORDER BY ws.updated_at DESC LIMIT 1
        ), '') AS current_app,
        COALESCE((
          SELECT ws.current_window FROM work_sessions ws
          WHERE ws.user_id = u.id
          ORDER BY ws.updated_at DESC LIMIT 1
        ), '') AS current_window,
        COALESCE((
          SELECT ws.current_web_app FROM work_sessions ws
          WHERE ws.user_id = u.id
          ORDER BY ws.updated_at DESC LIMIT 1
        ), '') AS current_web_app
      FROM users u
      WHERE u.id = ${userId}
      LIMIT 1
    `;

    const uRow = userRows[0];
    if (!uRow) {
      return NextResponse.json({ error: "User not found" }, { status: 404 });
    }

    const timeframe = req.nextUrl.searchParams.get("timeframe") ?? "daily";
    const defaults = computeDefaultBounds(timeframe);
    const startAt = parseIsoParam(req.nextUrl.searchParams.get("startAt"), defaults.startAt);
    const endAt = parseIsoParam(req.nextUrl.searchParams.get("endAt"), defaults.endAt);
    const startDate = parseDateParam(req.nextUrl.searchParams.get("startDate"), defaults.startDate);
    const endDate = parseDateParam(req.nextUrl.searchParams.get("endDate"), defaults.endDate);

    const [sessions, breaks, hourlyActivity, apps, webApps, screenshots, shotCountRows] =
      await Promise.all([
        sql`
          SELECT *
          FROM work_sessions
          WHERE user_id = ${userId}
            AND checkin_at >= ${startAt}::timestamptz
            AND checkin_at < ${endAt}::timestamptz
          ORDER BY checkin_at DESC
          LIMIT 500
        `,
        sql`
          SELECT *
          FROM break_intervals
          WHERE user_id = ${userId}
            AND started_at >= ${startAt}::timestamptz
            AND started_at < ${endAt}::timestamptz
          ORDER BY started_at DESC
          LIMIT 500
        `,
        sql`
          SELECT hour_start, active_seconds, idle_seconds, break_seconds
          FROM activity_hourly
          WHERE user_id = ${userId}
            AND hour_start >= ${startAt}::timestamptz
            AND hour_start < ${endAt}::timestamptz
          ORDER BY hour_start ASC
        `,
        sql`
          SELECT
            app_name,
            MAX(category) AS category,
            BOOL_OR(is_browser) AS is_browser,
            SUM(active_seconds) AS active_seconds,
            SUM(idle_seconds) AS idle_seconds,
            SUM(total_seconds) AS total_seconds
          FROM app_usage_daily
          WHERE user_id = ${userId}
            AND work_date >= ${startDate}::date
            AND work_date <= ${endDate}::date
          GROUP BY app_name
          ORDER BY SUM(total_seconds) DESC
          LIMIT 30
        `,
        sql`
          SELECT
            web_app,
            MAX(browser_name) AS browser_name,
            MAX(category) AS category,
            SUM(active_seconds) AS active_seconds,
            SUM(idle_seconds) AS idle_seconds,
            SUM(total_seconds) AS total_seconds
          FROM app_usage_daily
          WHERE user_id = ${userId}
            AND is_browser = TRUE
            AND web_app <> ''
            AND work_date >= ${startDate}::date
            AND work_date <= ${endDate}::date
          GROUP BY web_app
          ORDER BY SUM(total_seconds) DESC
          LIMIT 30
        `,
        sql`
          SELECT id, user_id, client_shot_id, captured_at, app_name, window_title, is_idle, width, height, image_base64
          FROM screenshots
          WHERE user_id = ${userId}
            AND captured_at >= ${startAt}::timestamptz
            AND captured_at < ${endAt}::timestamptz
          ORDER BY captured_at DESC
          LIMIT 120
        `,
        sql`
          SELECT COUNT(*)::int AS cnt
          FROM screenshots
          WHERE user_id = ${userId}
            AND captured_at >= ${startAt}::timestamptz
            AND captured_at < ${endAt}::timestamptz
        `,
      ]);

    const totalActive = sessions.reduce((acc, s) => acc + Number(s.active_seconds || 0), 0);
    const totalIdle = sessions.reduce((acc, s) => acc + Number(s.idle_seconds || 0), 0);
    const totalBreak = sessions.reduce((acc, s) => acc + Number(s.break_seconds || 0), 0);
    const totalShiftSeconds = sessions.reduce((acc, s) => {
      const start = new Date(String(s.checkin_at)).getTime();
      const end = s.checkout_at ? new Date(String(s.checkout_at)).getTime() : Date.now();
      return acc + (Number.isFinite(start) && Number.isFinite(end) ? Math.max(0, (end - start) / 1000) : 0);
    }, 0);
    const grand = totalActive + totalIdle;
    const focusScore = grand > 0 ? (totalActive / grand) * 100 : 0;

    const firstCheckinAt =
      sessions.length > 0 ? String(sessions[sessions.length - 1].checkin_at) : null;
    const latestCheckoutSession = sessions.find((s) => Boolean(s.checkout_at));
    const hasActiveShift = sessions.some((s) => String(s.status) !== "checked_out");

    const lastSeenMs = uRow.last_seen_at ? new Date(String(uRow.last_seen_at)).getTime() : 0;
    const isOnline = lastSeenMs > 0 && Date.now() - lastSeenMs < 90_000;

    return NextResponse.json({
      timeframe,
      range: { start_at: startAt, end_at: endAt },
      user: {
        id: Number(uRow.id),
        full_name: String(uRow.full_name),
        username: String(uRow.username),
        role: String(uRow.role),
        is_active: Boolean(uRow.is_active),
        is_online: isOnline,
        live_status: String(uRow.live_status),
        current_app: String(uRow.current_app),
        current_window: String(uRow.current_window),
        current_web_app: String(uRow.current_web_app),
        last_login_at: uRow.last_login_at,
        last_seen_at: uRow.last_seen_at,
      },
      totals: {
        active_seconds: totalActive,
        idle_seconds: totalIdle,
        break_seconds: totalBreak,
        total_shift_seconds: totalShiftSeconds,
        focus_score: focusScore,
        sessions_count: sessions.length,
        breaks_count: breaks.length,
        screenshots_count: Number(shotCountRows[0]?.cnt ?? screenshots.length),
        first_checkin_at: firstCheckinAt,
        last_checkout_at: latestCheckoutSession ? String(latestCheckoutSession.checkout_at) : null,
        has_active_shift: hasActiveShift,
      },
      sessions,
      breaks,
      hourly_activity: hourlyActivity.map((h) => ({
        hour_start: String(h.hour_start),
        active_seconds: Number(h.active_seconds || 0),
        idle_seconds: Number(h.idle_seconds || 0),
        break_seconds: Number(h.break_seconds || 0),
      })),
      top_apps: apps.map((a, idx) => ({
        rank: idx + 1,
        app_name: String(a.app_name),
        category: String(a.category),
        is_browser: Boolean(a.is_browser),
        active_seconds: Number(a.active_seconds),
        idle_seconds: Number(a.idle_seconds),
        total_seconds: Number(a.total_seconds),
      })),
      web_apps: webApps.map((w, idx) => ({
        rank: idx + 1,
        web_app: String(w.web_app),
        browser_name: String(w.browser_name),
        category: String(w.category),
        active_seconds: Number(w.active_seconds),
        idle_seconds: Number(w.idle_seconds),
        total_seconds: Number(w.total_seconds),
      })),
      screenshots,
    });
  } catch (err) {
    return NextResponse.json(
      { error: err instanceof Error ? err.message : "Failed to load user details." },
      { status: 500 }
    );
  }
}
