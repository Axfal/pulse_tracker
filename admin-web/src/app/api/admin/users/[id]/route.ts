import { NextRequest, NextResponse } from "next/server";
import { getAdminFromRequest } from "@/lib/auth-guard";
import { encryptUserPassword, hashPassword } from "@/lib/crypto";
import { emitRealtimeEvent, ensureSchema, sql } from "@/lib/db";

export async function PATCH(
  req: NextRequest,
  context: { params: Promise<{ id: string }> }
) {
  try {
    const admin = await getAdminFromRequest(req);
    if (!admin) {
      return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
    }
    await ensureSchema();
    const { id } = await context.params;
    const userId = Number(id);
    if (!Number.isFinite(userId)) {
      return NextResponse.json({ error: "Invalid user ID" }, { status: 400 });
    }

    const body = await req.json();

    if (typeof body?.password === "string" && body.password.length >= 6) {
      const pwHash = await hashPassword(body.password);
      const pwEnc = encryptUserPassword(body.password);
      await sql`
        UPDATE users
        SET password_hash = ${pwHash}, encrypted_password = ${pwEnc}, updated_at = NOW()
        WHERE id = ${userId}
      `;
    }

    if (typeof body?.is_active === "boolean") {
      await sql`
        UPDATE users SET is_active = ${body.is_active}, updated_at = NOW() WHERE id = ${userId}
      `;
    }

    if (typeof body?.full_name === "string" && body.full_name.trim().length >= 2) {
      await sql`
        UPDATE users SET full_name = ${body.full_name.trim()}, updated_at = NOW() WHERE id = ${userId}
      `;
    }

    if (typeof body?.role === "string" && body.role.trim().length >= 1) {
      await sql`
        UPDATE users SET role = ${body.role.trim()}, updated_at = NOW() WHERE id = ${userId}
      `;
    }

    await emitRealtimeEvent("user_updated", userId, { user_id: userId });
    return NextResponse.json({ ok: true });
  } catch (err) {
    return NextResponse.json(
      { error: err instanceof Error ? err.message : "Failed to update user." },
      { status: 500 }
    );
  }
}

export async function DELETE(
  req: NextRequest,
  context: { params: Promise<{ id: string }> }
) {
  try {
    const admin = await getAdminFromRequest(req);
    if (!admin) {
      return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
    }
    await ensureSchema();
    const { id } = await context.params;
    const userId = Number(id);
    await sql`DELETE FROM users WHERE id = ${userId}`;
    await emitRealtimeEvent("user_deleted", userId, { user_id: userId });
    return NextResponse.json({ ok: true });
  } catch (err) {
    return NextResponse.json(
      { error: err instanceof Error ? err.message : "Failed to delete user." },
      { status: 500 }
    );
  }
}
