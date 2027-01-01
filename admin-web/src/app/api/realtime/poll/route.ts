import { NextRequest, NextResponse } from "next/server";
import { getAdminFromRequest } from "@/lib/auth-guard";
import { ensureSchema, sql } from "@/lib/db";

export const dynamic = "force-dynamic";

export async function GET(req: NextRequest) {
  try {
    const admin = await getAdminFromRequest(req);
    if (!admin) {
      return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
    }
    await ensureSchema();

    const sinceParam = Number(req.nextUrl.searchParams.get("sinceId") ?? "0");
    if (!Number.isFinite(sinceParam) || sinceParam <= 0) {
      const latest = await sql`SELECT COALESCE(MAX(id), 0) AS max_id FROM realtime_events`;
      const maxId = Number(latest[0]?.max_id ?? 0);
      return NextResponse.json(
        { events: [], lastId: maxId, serverTime: new Date().toISOString() },
        { headers: { "Cache-Control": "no-store" } }
      );
    }

    const rows = await sql`
      SELECT id, event_type, user_id, payload_json, created_at
      FROM realtime_events
      WHERE id > ${sinceParam}
      ORDER BY id ASC
      LIMIT 50
    `;

    let lastId = sinceParam;
    const events = rows.map((r) => {
      const id = Number(r.id);
      if (id > lastId) lastId = id;
      return {
        id,
        event_type: String(r.event_type),
        user_id: r.user_id !== null ? Number(r.user_id) : null,
        payload: JSON.parse(String(r.payload_json || "{}")),
        created_at: r.created_at,
      };
    });

    return NextResponse.json(
      { events, lastId, serverTime: new Date().toISOString() },
      { headers: { "Cache-Control": "no-store" } }
    );
  } catch (err) {
    return NextResponse.json(
      { error: err instanceof Error ? err.message : "Realtime poll failed." },
      { status: 500 }
    );
  }
}
