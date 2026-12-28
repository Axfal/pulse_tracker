import { NextRequest, NextResponse } from "next/server";
import { getDesktopUserFromRequest } from "@/lib/auth-guard";
import { ensureSchema, sql } from "@/lib/db";

export async function GET(req: NextRequest) {
  try {
    const authUser = await getDesktopUserFromRequest(req);
    if (!authUser) {
      return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
    }
    await ensureSchema();
    await sql`UPDATE users SET last_seen_at = NOW() WHERE id = ${authUser.id}`;
    const rows = await sql`SELECT * FROM tracking_policies WHERE id = 1 LIMIT 1`;
    const p = rows[0];
    if (!p) {
      return NextResponse.json({ error: "Policy not found" }, { status: 404 });
    }
    return NextResponse.json({
      poll_interval_seconds: Number(p.poll_interval_seconds),
      idle_threshold_seconds: Number(p.idle_threshold_seconds),
      screenshots_enabled: Boolean(p.screenshots_enabled),
      screenshot_min_minutes: Number(p.screenshot_min_minutes),
      screenshot_max_minutes: Number(p.screenshot_max_minutes),
      auto_lock_minutes: Number(p.auto_lock_minutes),
      excluded_apps: JSON.parse(String(p.excluded_apps_json || "[]")),
      desktop_download_url: String(p.desktop_download_url || ""),
    });
  } catch (err) {
    return NextResponse.json(
      { error: err instanceof Error ? err.message : "Failed to fetch policy." },
      { status: 500 }
    );
  }
}
