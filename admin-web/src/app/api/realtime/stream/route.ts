import { NextRequest } from "next/server";
import { getAdminFromRequest } from "@/lib/auth-guard";
import { ensureSchema, sql } from "@/lib/db";

export const dynamic = "force-dynamic";
export const maxDuration = 55;

export async function GET(req: NextRequest) {
  const admin = await getAdminFromRequest(req);
  if (!admin) {
    return new Response("Unauthorized", { status: 401 });
  }
  await ensureSchema();

  const sinceParam = Number(req.nextUrl.searchParams.get("sinceId") ?? "0");
  const encoder = new TextEncoder();
  let closed = false;

  const stream = new ReadableStream({
    async start(controller) {
      let lastId = Number.isFinite(sinceParam) && sinceParam > 0 ? sinceParam : 0;
      if (lastId === 0) {
        try {
          const latest = await sql`SELECT COALESCE(MAX(id), 0) AS max_id FROM realtime_events`;
          lastId = Number(latest[0]?.max_id ?? 0);
        } catch {
          lastId = 0;
        }
      }

      const send = (event: string, data: unknown) => {
        if (closed) return;
        controller.enqueue(
          encoder.encode(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`)
        );
      };

      const startedAt = Date.now();
      send("connected", { ok: true, cursor: lastId });

      const flushNewEvents = async () => {
        const rows = await sql`
          SELECT id, event_type, user_id, payload_json, created_at
          FROM realtime_events
          WHERE id > ${lastId}
          ORDER BY id ASC
          LIMIT 50
        `;
        for (const r of rows) {
          lastId = Number(r.id);
          send("pulse", {
            id: lastId,
            event_type: r.event_type,
            user_id: r.user_id,
            payload: JSON.parse(String(r.payload_json || "{}")),
            created_at: r.created_at,
          });
        }
      };

      try {
        if (sinceParam > 0) {
          await flushNewEvents();
        }
      } catch {
        // Ignore initial flush hiccup
      }

      const interval = setInterval(async () => {
        if (closed) {
          clearInterval(interval);
          return;
        }
        // Gracefully recycle SSE stream before Vercel serverless timeout
        if (Date.now() - startedAt > 45_000) {
          closed = true;
          clearInterval(interval);
          try {
            controller.close();
          } catch {
            // ignore
          }
          return;
        }
        try {
          await flushNewEvents();
          send("heartbeat", { ts: Date.now(), cursor: lastId });
        } catch {
          // Keep stream alive across transient Neon pool hiccups
        }
      }, 1500);

      req.signal.addEventListener("abort", () => {
        closed = true;
        clearInterval(interval);
        try {
          controller.close();
        } catch {
          // ignore already closed
        }
      });
    },
  });

  return new Response(stream, {
    headers: {
      "Content-Type": "text/event-stream",
      "Cache-Control": "no-cache, no-store, no-transform",
      Connection: "keep-alive",
      "X-Accel-Buffering": "no",
    },
  });
}
