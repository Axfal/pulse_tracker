import { NextRequest, NextResponse } from "next/server";
import { getDesktopUserFromRequest } from "@/lib/auth-guard";
import { emitRealtimeEvent, ensureSchema, sql } from "@/lib/db";

export async function POST(req: NextRequest) {
  try {
    const authUser = await getDesktopUserFromRequest(req);
    if (!authUser) {
      return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
    }
    await ensureSchema();
    const body = await req.json();

    const shots = Array.isArray(body?.screenshots) ? body.screenshots : [body];
    let savedCount = 0;

    for (const s of shots) {
      if (!s?.client_shot_id || !s?.image_base64) continue;
      await sql`
        INSERT INTO screenshots (
          user_id, client_shot_id, captured_at, app_name,
          window_title, is_idle, width, height, image_base64
        ) VALUES (
          ${authUser.id},
          ${String(s.client_shot_id)},
          ${String(s.captured_at)},
          ${String(s.app_name || "")},
          ${String(s.window_title || "")},
          ${Boolean(s.is_idle)},
          ${Number(s.width || 0)},
          ${Number(s.height || 0)},
          ${String(s.image_base64)}
        )
        ON CONFLICT (user_id, client_shot_id) DO NOTHING
      `;
      savedCount += 1;
    }

    await sql`UPDATE users SET last_seen_at = NOW() WHERE id = ${authUser.id}`;

    if (savedCount > 0) {
      await emitRealtimeEvent("screenshot_uploaded", authUser.id, {
        username: authUser.username,
        count: savedCount,
      });
    }

    return NextResponse.json({ ok: true, saved: savedCount });
  } catch (err) {
    return NextResponse.json(
      { error: err instanceof Error ? err.message : "Screenshot upload failed." },
      { status: 500 }
    );
  }
}
