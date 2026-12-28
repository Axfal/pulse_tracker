import { NextRequest, NextResponse } from "next/server";
import { ensureSchema, emitRealtimeEvent, sql } from "@/lib/db";
import { signDesktopToken, verifyPassword } from "@/lib/crypto";

export async function POST(req: NextRequest) {
  try {
    await ensureSchema();
    const body = await req.json();
    const identifier = String(body?.identifier ?? "").trim();
    const password = String(body?.password ?? "");

    if (!identifier || !password) {
      return NextResponse.json(
        { error: "Username/name and password are required." },
        { status: 400 }
      );
    }

    const rows = await sql`
      SELECT id, full_name, username, role, password_hash, is_active
      FROM users
      WHERE LOWER(username) = LOWER(${identifier})
         OR LOWER(full_name) = LOWER(${identifier})
      ORDER BY CASE WHEN LOWER(username) = LOWER(${identifier}) THEN 0 ELSE 1 END
      LIMIT 1
    `;
    const user = rows[0];
    if (!user || !user.is_active) {
      return NextResponse.json(
        { error: "Invalid credentials or account disabled by Admin." },
        { status: 401 }
      );
    }

    const valid = await verifyPassword(password, String(user.password_hash));
    if (!valid) {
      return NextResponse.json(
        { error: "Invalid username or password." },
        { status: 401 }
      );
    }

    await sql`
      UPDATE users
      SET last_login_at = NOW(), last_seen_at = NOW()
      WHERE id = ${user.id}
    `;

    const policyRows = await sql`SELECT * FROM tracking_policies WHERE id = 1 LIMIT 1`;
    const policyRow = policyRows[0];

    const token = await signDesktopToken({
      sub: String(user.id),
      username: String(user.username),
      role: String(user.role),
      kind: "desktop",
    });

    await emitRealtimeEvent("user_login", Number(user.id), {
      username: user.username,
      full_name: user.full_name,
    });

    return NextResponse.json({
      token,
      user: {
        id: Number(user.id),
        full_name: String(user.full_name),
        username: String(user.username),
        role: String(user.role),
      },
      policy: policyRow
        ? {
            poll_interval_seconds: Number(policyRow.poll_interval_seconds),
            idle_threshold_seconds: Number(policyRow.idle_threshold_seconds),
            screenshots_enabled: Boolean(policyRow.screenshots_enabled),
            screenshot_min_minutes: Number(policyRow.screenshot_min_minutes),
            screenshot_max_minutes: Number(policyRow.screenshot_max_minutes),
            auto_lock_minutes: Number(policyRow.auto_lock_minutes),
            excluded_apps: JSON.parse(String(policyRow.excluded_apps_json || "[]")),
            desktop_download_url: String(policyRow.desktop_download_url || ""),
          }
        : null,
    });
  } catch (err) {
    return NextResponse.json(
      { error: err instanceof Error ? err.message : "Authentication failed." },
      { status: 500 }
    );
  }
}
