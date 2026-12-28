import { NextRequest, NextResponse } from "next/server";
import { ADMIN_COOKIE_NAME, getAdminFromRequest } from "@/lib/auth-guard";
import { signAdminToken, verifyPassword } from "@/lib/crypto";
import { ensureSchema, sql } from "@/lib/db";

export async function GET(req: NextRequest) {
  const admin = await getAdminFromRequest(req);
  if (!admin) {
    return NextResponse.json({ authenticated: false }, { status: 401 });
  }
  return NextResponse.json({
    authenticated: true,
    admin: { username: admin.username, role: admin.role },
  });
}

export async function POST(req: NextRequest) {
  try {
    await ensureSchema();
    const body = await req.json();
    const username = String(body?.username ?? "").trim();
    const password = String(body?.password ?? "");

    const rows = await sql`
      SELECT id, username, full_name, password_hash
      FROM admins
      WHERE LOWER(username) = LOWER(${username})
      LIMIT 1
    `;
    const admin = rows[0];
    if (!admin || !(await verifyPassword(password, String(admin.password_hash)))) {
      return NextResponse.json(
        { error: "Invalid admin username or password." },
        { status: 401 }
      );
    }

    const token = await signAdminToken({
      sub: String(admin.id),
      username: String(admin.username),
      role: "Administrator",
      kind: "admin",
    });

    const res = NextResponse.json({
      authenticated: true,
      admin: {
        username: String(admin.username),
        full_name: String(admin.full_name),
      },
    });
    res.cookies.set(ADMIN_COOKIE_NAME, token, {
      httpOnly: true,
      sameSite: "lax",
      secure: process.env.NODE_ENV === "production",
      path: "/",
      maxAge: 60 * 60 * 24 * 7,
    });
    return res;
  } catch (err) {
    return NextResponse.json(
      { error: err instanceof Error ? err.message : "Admin login failed." },
      { status: 500 }
    );
  }
}

export async function DELETE() {
  const res = NextResponse.json({ ok: true });
  res.cookies.delete(ADMIN_COOKIE_NAME);
  return res;
}
