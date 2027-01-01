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

export async function GET(req: NextRequest) {
  try {
    const admin = await getAdminFromRequest(req);
    if (!admin) {
      return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
    }
    await ensureSchema();

    const userParam = req.nextUrl.searchParams.get("userId") ?? "all";
    const timeframe = req.nextUrl.searchParams.get("timeframe") ?? "daily";
    const defaults = computeDefaultBounds(timeframe);
    const startAt = parseIsoParam(req.nextUrl.searchParams.get("startAt"), defaults.startAt);
    const endAt = parseIsoParam(req.nextUrl.searchParams.get("endAt"), defaults.endAt);
    const startDate = parseDateParam(req.nextUrl.searchParams.get("startDate"), defaults.startDate);
    const endDate = parseDateParam(req.nextUrl.searchParams.get("endDate"), defaults.endDate);
    const filterUserId =
      userParam !== "all" && Number.isFinite(Number(userParam)) ? Number(userParam) : null;

    const sessions = filterUserId
      ? await sql`
          SELECT ws.*, u.full_name, u.username, u.role
          FROM work_sessions ws
          JOIN users u ON u.id = ws.user_id
          WHERE ws.user_id = ${filterUserId}
            AND ws.checkin_at >= ${startAt}::timestamptz
            AND ws.checkin_at < ${endAt}::timestamptz
          ORDER BY ws.checkin_at DESC
          LIMIT 500
        `
      : await sql`
          SELECT ws.*, u.full_name, u.username, u.role
          FROM work_sessions ws
          JOIN users u ON u.id = ws.user_id
          WHERE ws.checkin_at >= ${startAt}::timestamptz
            AND ws.checkin_at < ${endAt}::timestamptz
          ORDER BY ws.checkin_at DESC
          LIMIT 500
        `;

    const employeeAttendanceRows = filterUserId
      ? await sql`
          SELECT
            u.id AS user_id,
            u.full_name,
            u.username,
            u.role,
            COUNT(ws.id)::int AS sessions_count,
            MIN(ws.checkin_at) AS first_checkin_at,
            MAX(ws.checkout_at) AS last_checkout_at,
            BOOL_OR(ws.status <> 'checked_out') AS has_active_shift,
            COALESCE(SUM(ws.active_seconds), 0) AS active_seconds,
            COALESCE(SUM(ws.idle_seconds), 0) AS idle_seconds,
            COALESCE(SUM(ws.break_seconds), 0) AS break_seconds,
            COALESCE(SUM(EXTRACT(EPOCH FROM (COALESCE(ws.checkout_at, NOW()) - ws.checkin_at))), 0) AS total_shift_seconds
          FROM work_sessions ws
          JOIN users u ON u.id = ws.user_id
          WHERE ws.user_id = ${filterUserId}
            AND ws.checkin_at >= ${startAt}::timestamptz
            AND ws.checkin_at < ${endAt}::timestamptz
          GROUP BY u.id, u.full_name, u.username, u.role
          ORDER BY MIN(ws.checkin_at) DESC
        `
      : await sql`
          SELECT
            u.id AS user_id,
            u.full_name,
            u.username,
            u.role,
            COUNT(ws.id)::int AS sessions_count,
            MIN(ws.checkin_at) AS first_checkin_at,
            MAX(ws.checkout_at) AS last_checkout_at,
            BOOL_OR(ws.status <> 'checked_out') AS has_active_shift,
            COALESCE(SUM(ws.active_seconds), 0) AS active_seconds,
            COALESCE(SUM(ws.idle_seconds), 0) AS idle_seconds,
            COALESCE(SUM(ws.break_seconds), 0) AS break_seconds,
            COALESCE(SUM(EXTRACT(EPOCH FROM (COALESCE(ws.checkout_at, NOW()) - ws.checkin_at))), 0) AS total_shift_seconds
          FROM work_sessions ws
          JOIN users u ON u.id = ws.user_id
          WHERE ws.checkin_at >= ${startAt}::timestamptz
            AND ws.checkin_at < ${endAt}::timestamptz
          GROUP BY u.id, u.full_name, u.username, u.role
          ORDER BY MIN(ws.checkin_at) DESC
        `;

    const apps = filterUserId
      ? await sql`
          SELECT
            app_name,
            MAX(category) AS category,
            BOOL_OR(is_browser) AS is_browser,
            SUM(active_seconds) AS active_seconds,
            SUM(idle_seconds) AS idle_seconds,
            SUM(total_seconds) AS total_seconds
          FROM app_usage_daily
          WHERE user_id = ${filterUserId}
            AND work_date >= ${startDate}::date
            AND work_date <= ${endDate}::date
          GROUP BY app_name
          ORDER BY SUM(total_seconds) DESC
          LIMIT 25
        `
      : await sql`
          SELECT
            app_name,
            MAX(category) AS category,
            BOOL_OR(is_browser) AS is_browser,
            SUM(active_seconds) AS active_seconds,
            SUM(idle_seconds) AS idle_seconds,
            SUM(total_seconds) AS total_seconds
          FROM app_usage_daily
          WHERE work_date >= ${startDate}::date
            AND work_date <= ${endDate}::date
          GROUP BY app_name
          ORDER BY SUM(total_seconds) DESC
          LIMIT 25
        `;

    const webApps = filterUserId
      ? await sql`
          SELECT
            web_app,
            MAX(browser_name) AS browser_name,
            MAX(category) AS category,
            SUM(active_seconds) AS active_seconds,
            SUM(idle_seconds) AS idle_seconds,
            SUM(total_seconds) AS total_seconds
          FROM app_usage_daily
          WHERE user_id = ${filterUserId}
            AND is_browser = TRUE
            AND web_app <> ''
            AND work_date >= ${startDate}::date
            AND work_date <= ${endDate}::date
          GROUP BY web_app
          ORDER BY SUM(total_seconds) DESC
          LIMIT 25
        `
      : await sql`
          SELECT
            web_app,
            MAX(browser_name) AS browser_name,
            MAX(category) AS category,
            SUM(active_seconds) AS active_seconds,
            SUM(idle_seconds) AS idle_seconds,
            SUM(total_seconds) AS total_seconds
          FROM app_usage_daily
          WHERE is_browser = TRUE
            AND web_app <> ''
            AND work_date >= ${startDate}::date
            AND work_date <= ${endDate}::date
          GROUP BY web_app
          ORDER BY SUM(total_seconds) DESC
          LIMIT 25
        `;

    const screenshots = filterUserId
      ? await sql`
          SELECT s.*, u.full_name, u.username
          FROM screenshots s
          JOIN users u ON u.id = s.user_id
          WHERE s.user_id = ${filterUserId}
            AND s.captured_at >= ${startAt}::timestamptz
            AND s.captured_at < ${endAt}::timestamptz
          ORDER BY s.captured_at DESC
          LIMIT 80
        `
      : await sql`
          SELECT s.*, u.full_name, u.username
          FROM screenshots s
          JOIN users u ON u.id = s.user_id
          WHERE s.captured_at >= ${startAt}::timestamptz
            AND s.captured_at < ${endAt}::timestamptz
          ORDER BY s.captured_at DESC
          LIMIT 80
        `;

    const screenshotCountRows = filterUserId
      ? await sql`
          SELECT COUNT(*)::int AS cnt
          FROM screenshots
          WHERE user_id = ${filterUserId}
            AND captured_at >= ${startAt}::timestamptz
            AND captured_at < ${endAt}::timestamptz
        `
      : await sql`
          SELECT COUNT(*)::int AS cnt
          FROM screenshots
          WHERE captured_at >= ${startAt}::timestamptz
            AND captured_at < ${endAt}::timestamptz
        `;

    const totalActive = sessions.reduce((acc, s) => acc + Number(s.active_seconds || 0), 0);
    const totalIdle = sessions.reduce((acc, s) => acc + Number(s.idle_seconds || 0), 0);
    const totalBreak = sessions.reduce((acc, s) => acc + Number(s.break_seconds || 0), 0);
    const grand = totalActive + totalIdle;
    const focusScore = grand > 0 ? (totalActive / grand) * 100 : 0;

    return NextResponse.json({
      timeframe,
      range: { start_at: startAt, end_at: endAt },
      totals: {
        active_seconds: totalActive,
        idle_seconds: totalIdle,
        break_seconds: totalBreak,
        focus_score: focusScore,
        sessions_count: sessions.length,
        screenshots_count: Number(screenshotCountRows[0]?.cnt ?? screenshots.length),
      },
      employee_attendance: employeeAttendanceRows.map((row) => {
        const active = Number(row.active_seconds || 0);
        const idle = Number(row.idle_seconds || 0);
        const total = active + idle;
        return {
          user_id: Number(row.user_id),
          full_name: String(row.full_name),
          username: String(row.username),
          role: String(row.role),
          sessions_count: Number(row.sessions_count || 0),
          first_checkin_at: row.first_checkin_at ? String(row.first_checkin_at) : null,
          last_checkout_at: row.last_checkout_at ? String(row.last_checkout_at) : null,
          has_active_shift: Boolean(row.has_active_shift),
          active_seconds: active,
          idle_seconds: idle,
          break_seconds: Number(row.break_seconds || 0),
          total_shift_seconds: Math.max(0, Number(row.total_shift_seconds || 0)),
          focus_score: total > 0 ? (active / total) * 100 : 0,
        };
      }),
      sessions,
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
      { error: err instanceof Error ? err.message : "Failed to load dashboard." },
      { status: 500 }
    );
  }
}
