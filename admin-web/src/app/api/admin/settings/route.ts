import { NextRequest, NextResponse } from "next/server";
import { getAdminFromRequest } from "@/lib/auth-guard";
import { emitRealtimeEvent, ensureSchema, sql } from "@/lib/db";

export async function GET(req: NextRequest) {
  try {
    const admin = await getAdminFromRequest(req);
    if (!admin) {
      return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
    }
    await ensureSchema();
    const rows = await sql`SELECT * FROM tracking_policies WHERE id = 1 LIMIT 1`;
    const p = rows[0];
    return NextResponse.json({
      poll_interval_seconds: Number(p?.poll_interval_seconds ?? 2),
      idle_threshold_seconds: Number(p?.idle_threshold_seconds ?? 120),
      screenshots_enabled: Boolean(p?.screenshots_enabled ?? true),
      screenshot_min_minutes: Number(p?.screenshot_min_minutes ?? 1),
      screenshot_max_minutes: Number(p?.screenshot_max_minutes ?? 10),
      auto_lock_minutes: Number(p?.auto_lock_minutes ?? 15),
      excluded_apps: JSON.parse(String(p?.excluded_apps_json ?? "[]")),
      desktop_download_url: String(p?.desktop_download_url ?? ""),
      updated_at: p?.updated_at,
    });
  } catch (err) {
    return NextResponse.json(
      { error: err instanceof Error ? err.message : "Failed to load settings." },
      { status: 500 }
    );
  }
}

export async function PUT(req: NextRequest) {
  try {
    const admin = await getAdminFromRequest(req);
    if (!admin) {
      return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
    }
    await ensureSchema();
    const body = await req.json();

    const pollInterval = Math.max(1, Math.min(30, Number(body?.poll_interval_seconds ?? 2)));
    const idleThreshold = Math.max(15, Math.min(3600, Number(body?.idle_threshold_seconds ?? 120)));
    const screenshotsEnabled = Boolean(body?.screenshots_enabled ?? true);
    const minMinutes = Math.max(1, Math.min(60, Number(body?.screenshot_min_minutes ?? 1)));
    const maxMinutes = Math.max(minMinutes, Math.min(120, Number(body?.screenshot_max_minutes ?? 10)));
    const autoLock = Math.max(0, Math.min(120, Number(body?.auto_lock_minutes ?? 15)));
    const excludedApps = Array.isArray(body?.excluded_apps) ? body.excluded_apps : [];
    const downloadUrl = String(body?.desktop_download_url ?? "").trim();

    await sql`
      UPDATE tracking_policies
      SET poll_interval_seconds = ${pollInterval},
          idle_threshold_seconds = ${idleThreshold},
          screenshots_enabled = ${screenshotsEnabled},
          screenshot_min_minutes = ${minMinutes},
          screenshot_max_minutes = ${maxMinutes},
          auto_lock_minutes = ${autoLock},
          excluded_apps_json = ${JSON.stringify(excludedApps)},
          desktop_download_url = ${downloadUrl},
          updated_at = NOW()
      WHERE id = 1
    `;

    await emitRealtimeEvent("policy_updated", null, {
      screenshots_enabled: screenshotsEnabled,
      screenshot_min_minutes: minMinutes,
      screenshot_max_minutes: maxMinutes,
      idle_threshold_seconds: idleThreshold,
    });

    return NextResponse.json({ ok: true });
  } catch (err) {
    return NextResponse.json(
      { error: err instanceof Error ? err.message : "Failed to save settings." },
      { status: 500 }
    );
  }
}
