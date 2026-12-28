import { NextRequest, NextResponse } from "next/server";
import { getAdminFromRequest } from "@/lib/auth-guard";
import { ensureSchema, sql } from "@/lib/db";

function getRangeDays(timeframe: string): number {
  if (timeframe === "weekly") return 7;
  if (timeframe === "monthly") return 30;
  if (timeframe === "yearly") return 365;
  return 1;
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
    const days = getRangeDays(timeframe);
    const filterUserId = userParam !== "all" && Number.isFinite(Number(userParam)) ? Number(userParam) : null;

    const sessions = filterUserId
      ? await sql`
          SELECT ws.*, u.full_name, u.username, u.role
          FROM work_sessions ws
          JOIN users u ON u.id = ws.user_id
          WHERE ws.user_id = ${filterUserId}
            AND ws.checkin_at >= NOW() - (${days}::int * INTERVAL '1 day')
          ORDER BY ws.checkin_at DESC
          LIMIT 200
        `
      : await sql`
          SELECT ws.*, u.full_name, u.username, u.role
          FROM work_sessions ws
          JOIN users u ON u.id = ws.user_id
          WHERE ws.checkin_at >= NOW() - (${days}::int * INTERVAL '1 day')
          ORDER BY ws.checkin_at DESC
          LIMIT 200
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
            AND work_date >= CURRENT_DATE - (${days - 1}::int)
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
          WHERE work_date >= CURRENT_DATE - (${days - 1}::int)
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
            AND work_date >= CURRENT_DATE - (${days - 1}::int)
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
            AND work_date >= CURRENT_DATE - (${days - 1}::int)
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
            AND s.captured_at >= NOW() - (${days}::int * INTERVAL '1 day')
          ORDER BY s.captured_at DESC
          LIMIT 40
        `
      : await sql`
          SELECT s.*, u.full_name, u.username
          FROM screenshots s
          JOIN users u ON u.id = s.user_id
          WHERE s.captured_at >= NOW() - (${days}::int * INTERVAL '1 day')
          ORDER BY s.captured_at DESC
          LIMIT 40
        `;

    const totalActive = sessions.reduce((acc, s) => acc + Number(s.active_seconds || 0), 0);
    const totalIdle = sessions.reduce((acc, s) => acc + Number(s.idle_seconds || 0), 0);
    const totalBreak = sessions.reduce((acc, s) => acc + Number(s.break_seconds || 0), 0);
    const grand = totalActive + totalIdle;
    const focusScore = grand > 0 ? (totalActive / grand) * 100 : 0;

    return NextResponse.json({
      timeframe,
      totals: {
        active_seconds: totalActive,
        idle_seconds: totalIdle,
        break_seconds: totalBreak,
        focus_score: focusScore,
        sessions_count: sessions.length,
        screenshots_count: screenshots.length,
      },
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
