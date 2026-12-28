import { NextRequest, NextResponse } from "next/server";
import { getDesktopUserFromRequest } from "@/lib/auth-guard";
import { emitRealtimeEvent, ensureSchema, sql } from "@/lib/db";

interface SessionPayload {
  client_session_id: number;
  status: string;
  checkin_at: string;
  checkout_at?: string | null;
  active_seconds: number;
  idle_seconds: number;
  break_seconds: number;
  current_app?: string;
  current_window?: string;
  current_web_app?: string;
  is_idle?: boolean;
}

interface AppUsagePayload {
  work_date: string;
  app_name: string;
  category: string;
  is_browser: boolean;
  browser_name: string;
  web_app: string;
  active_seconds: number;
  idle_seconds: number;
  total_seconds: number;
}

export async function POST(req: NextRequest) {
  try {
    const authUser = await getDesktopUserFromRequest(req);
    if (!authUser) {
      return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
    }
    await ensureSchema();
    const body = await req.json();

    const sessions: SessionPayload[] = Array.isArray(body?.sessions)
      ? body.sessions
      : body?.session
      ? [body.session]
      : [];

    const appUsages: AppUsagePayload[] = Array.isArray(body?.app_usages)
      ? body.app_usages
      : [];

    for (const s of sessions) {
      await sql`
        INSERT INTO work_sessions (
          user_id, client_session_id, status, checkin_at, checkout_at,
          active_seconds, idle_seconds, break_seconds,
          current_app, current_window, current_web_app, is_idle, updated_at
        ) VALUES (
          ${authUser.id},
          ${Number(s.client_session_id)},
          ${String(s.status || "checked_in")},
          ${s.checkin_at},
          ${s.checkout_at ?? null},
          ${Number(s.active_seconds || 0)},
          ${Number(s.idle_seconds || 0)},
          ${Number(s.break_seconds || 0)},
          ${String(s.current_app || "")},
          ${String(s.current_window || "")},
          ${String(s.current_web_app || "")},
          ${Boolean(s.is_idle)},
          NOW()
        )
        ON CONFLICT (user_id, client_session_id)
        DO UPDATE SET
          status = EXCLUDED.status,
          checkout_at = COALESCE(EXCLUDED.checkout_at, work_sessions.checkout_at),
          active_seconds = GREATEST(work_sessions.active_seconds, EXCLUDED.active_seconds),
          idle_seconds = GREATEST(work_sessions.idle_seconds, EXCLUDED.idle_seconds),
          break_seconds = GREATEST(work_sessions.break_seconds, EXCLUDED.break_seconds),
          current_app = EXCLUDED.current_app,
          current_window = EXCLUDED.current_window,
          current_web_app = EXCLUDED.current_web_app,
          is_idle = EXCLUDED.is_idle,
          updated_at = NOW()
      `;
    }

    for (const a of appUsages) {
      await sql`
        INSERT INTO app_usage_daily (
          user_id, work_date, app_name, category, is_browser,
          browser_name, web_app, active_seconds, idle_seconds, total_seconds, updated_at
        ) VALUES (
          ${authUser.id},
          ${String(a.work_date)},
          ${String(a.app_name)},
          ${String(a.category || "Other")},
          ${Boolean(a.is_browser)},
          ${String(a.browser_name || "")},
          ${String(a.web_app || "")},
          ${Number(a.active_seconds || 0)},
          ${Number(a.idle_seconds || 0)},
          ${Number(a.total_seconds || 0)},
          NOW()
        )
        ON CONFLICT (user_id, work_date, app_name, web_app)
        DO UPDATE SET
          category = EXCLUDED.category,
          is_browser = EXCLUDED.is_browser,
          browser_name = EXCLUDED.browser_name,
          active_seconds = GREATEST(app_usage_daily.active_seconds, EXCLUDED.active_seconds),
          idle_seconds = GREATEST(app_usage_daily.idle_seconds, EXCLUDED.idle_seconds),
          total_seconds = GREATEST(app_usage_daily.total_seconds, EXCLUDED.total_seconds),
          updated_at = NOW()
      `;
    }

    await sql`UPDATE users SET last_seen_at = NOW() WHERE id = ${authUser.id}`;

    await emitRealtimeEvent("telemetry_sync", authUser.id, {
      username: authUser.username,
      sessions_count: sessions.length,
      apps_count: appUsages.length,
    });

    return NextResponse.json({
      ok: true,
      synced_sessions: sessions.length,
      synced_apps: appUsages.length,
    });
  } catch (err) {
    return NextResponse.json(
      { error: err instanceof Error ? err.message : "Telemetry sync failed." },
      { status: 500 }
    );
  }
}
