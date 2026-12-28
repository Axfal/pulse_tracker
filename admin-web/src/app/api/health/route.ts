import { NextResponse } from "next/server";
import { ensureSchema, sql } from "@/lib/db";

export async function GET() {
  try {
    await ensureSchema();
    const res = await sql`SELECT NOW() AS server_time`;
    return NextResponse.json({
      ok: true,
      database: "neondb",
      server_time: res[0]?.server_time,
    });
  } catch (err) {
    return NextResponse.json(
      { ok: false, error: err instanceof Error ? err.message : "Database error" },
      { status: 500 }
    );
  }
}
