import { NextRequest, NextResponse } from "next/server";
import { getAdminFromRequest } from "@/lib/auth-guard";
import { decryptUserPassword, encryptUserPassword, hashPassword } from "@/lib/crypto";
import { emitRealtimeEvent, ensureSchema, sql } from "@/lib/db";

export async function GET(req: NextRequest) {
  try {
    const admin = await getAdminFromRequest(req);
    if (!admin) {
      return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
    }
    await ensureSchema();

    const rows = await sql`
      SELECT
        u.id, u.full_name, u.username, u.role, u.encrypted_password,
        u.is_active, u.created_at, u.updated_at, u.last_login_at, u.last_seen_at,
        COALESCE((
          SELECT ws.status FROM work_sessions ws
          WHERE ws.user_id = u.id
          ORDER BY ws.updated_at DESC LIMIT 1
        ), 'checked_out') AS live_status,
        COALESCE((
          SELECT ws.current_app FROM work_sessions ws
          WHERE ws.user_id = u.id
          ORDER BY ws.updated_at DESC LIMIT 1
        ), '') AS current_app,
        COALESCE((
          SELECT ws.current_web_app FROM work_sessions ws
          WHERE ws.user_id = u.id
          ORDER BY ws.updated_at DESC LIMIT 1
        ), '') AS current_web_app,
        COALESCE((
          SELECT SUM(ws.active_seconds) FROM work_sessions ws
          WHERE ws.user_id = u.id AND ws.checkin_at >= CURRENT_DATE
        ), 0) AS today_active_seconds,
        COALESCE((
          SELECT SUM(ws.idle_seconds) FROM work_sessions ws
          WHERE ws.user_id = u.id AND ws.checkin_at >= CURRENT_DATE
        ), 0) AS today_idle_seconds,
        COALESCE((
          SELECT SUM(ws.break_seconds) FROM work_sessions ws
          WHERE ws.user_id = u.id AND ws.checkin_at >= CURRENT_DATE
        ), 0) AS today_break_seconds
      FROM users u
      ORDER BY u.id DESC
    `;

    const policyRows = await sql`
      SELECT desktop_download_url FROM tracking_policies WHERE id = 1 LIMIT 1
    `;
    const downloadUrl = String(policyRows[0]?.desktop_download_url ?? "");

    const users = rows.map((r) => {
      const lastSeen = r.last_seen_at ? new Date(String(r.last_seen_at)).getTime() : 0;
      const isOnline = lastSeen > 0 && Date.now() - lastSeen < 90_000;
      return {
        id: Number(r.id),
        full_name: String(r.full_name),
        username: String(r.username),
        role: String(r.role),
        password: decryptUserPassword(String(r.encrypted_password)),
        is_active: Boolean(r.is_active),
        is_online: isOnline,
        live_status: String(r.live_status),
        current_app: String(r.current_app),
        current_web_app: String(r.current_web_app),
        today_active_seconds: Number(r.today_active_seconds),
        today_idle_seconds: Number(r.today_idle_seconds),
        today_break_seconds: Number(r.today_break_seconds),
        created_at: r.created_at,
        last_login_at: r.last_login_at,
        last_seen_at: r.last_seen_at,
      };
    });

    return NextResponse.json({ users, desktop_download_url: downloadUrl });
  } catch (err) {
    return NextResponse.json(
      { error: err instanceof Error ? err.message : "Failed to load users." },
      { status: 500 }
    );
  }
}

export async function POST(req: NextRequest) {
  try {
    const admin = await getAdminFromRequest(req);
    if (!admin) {
      return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
    }
    await ensureSchema();
    const body = await req.json();

    const fullName = String(body?.full_name ?? "").trim();
    const username = String(body?.username ?? "").trim();
    const role = String(body?.role ?? "Member").trim() || "Member";
    const password = String(body?.password ?? "");

    if (fullName.length < 2) {
      return NextResponse.json({ error: "Full name must be at least 2 characters." }, { status: 400 });
    }
    if (!/^[A-Za-z0-9_.-]{3,32}$/.test(username)) {
      return NextResponse.json(
        { error: "Username must be 3–32 characters (letters, numbers, ., _, -)." },
        { status: 400 }
      );
    }
    if (password.length < 6) {
      return NextResponse.json(
        { error: "Password must be at least 6 characters." },
        { status: 400 }
      );
    }

    const exists = await sql`
      SELECT id FROM users WHERE LOWER(username) = LOWER(${username}) LIMIT 1
    `;
    if (exists.length > 0) {
      return NextResponse.json(
        { error: `Username '${username}' already exists.` },
        { status: 409 }
      );
    }

    const pwHash = await hashPassword(password);
    const pwEnc = encryptUserPassword(password);

    const inserted = await sql`
      INSERT INTO users (full_name, username, role, password_hash, encrypted_password)
      VALUES (${fullName}, ${username}, ${role}, ${pwHash}, ${pwEnc})
      RETURNING id, full_name, username, role, is_active, created_at
    `;
    const u = inserted[0];

    await emitRealtimeEvent("user_created", Number(u.id), {
      username: u.username,
      full_name: u.full_name,
    });

    return NextResponse.json(
      {
        user: {
          id: Number(u.id),
          full_name: String(u.full_name),
          username: String(u.username),
          role: String(u.role),
          password,
          is_active: Boolean(u.is_active),
          created_at: u.created_at,
        },
      },
      { status: 201 }
    );
  } catch (err) {
    return NextResponse.json(
      { error: err instanceof Error ? err.message : "Failed to create user." },
      { status: 500 }
    );
  }
}
