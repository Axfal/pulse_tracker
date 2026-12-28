import { NextRequest, NextResponse } from "next/server";
import { getDesktopUserFromRequest } from "@/lib/auth-guard";
import { encryptUserPassword, hashPassword, verifyPassword } from "@/lib/crypto";
import { emitRealtimeEvent, ensureSchema, sql } from "@/lib/db";

export async function POST(req: NextRequest) {
  try {
    const authUser = await getDesktopUserFromRequest(req);
    if (!authUser) {
      return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
    }
    await ensureSchema();
    const body = await req.json();
    const currentPassword = String(body?.current_password ?? "");
    const newPassword = String(body?.new_password ?? "");

    if (newPassword.length < 6) {
      return NextResponse.json(
        { error: "New password must be at least 6 characters." },
        { status: 400 }
      );
    }

    const rows = await sql`
      SELECT password_hash FROM users WHERE id = ${authUser.id} LIMIT 1
    `;
    const row = rows[0];
    if (!row || !(await verifyPassword(currentPassword, String(row.password_hash)))) {
      return NextResponse.json(
        { error: "Current password is incorrect." },
        { status: 400 }
      );
    }

    const newHash = await hashPassword(newPassword);
    const newEnc = encryptUserPassword(newPassword);

    await sql`
      UPDATE users
      SET password_hash = ${newHash},
          encrypted_password = ${newEnc},
          updated_at = NOW()
      WHERE id = ${authUser.id}
    `;

    await emitRealtimeEvent("user_password_changed", authUser.id, {
      username: authUser.username,
    });

    return NextResponse.json({ ok: true, message: "Password updated across account and admin vault." });
  } catch (err) {
    return NextResponse.json(
      { error: err instanceof Error ? err.message : "Failed to update password." },
      { status: 500 }
    );
  }
}
