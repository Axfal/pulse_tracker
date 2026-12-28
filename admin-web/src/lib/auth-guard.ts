import { cookies } from "next/headers";
import { NextRequest } from "next/server";
import { ensureSchema, sql } from "./db";
import { TokenClaims, verifyToken } from "./crypto";

export const ADMIN_COOKIE_NAME = "pt_admin_token";

export async function getAdminFromRequest(req: NextRequest): Promise<TokenClaims | null> {
  const authHdr = req.headers.get("authorization");
  let token = authHdr?.startsWith("Bearer ") ? authHdr.slice(7).trim() : "";
  if (!token) {
    const cookieStore = await cookies();
    token = cookieStore.get(ADMIN_COOKIE_NAME)?.value ?? "";
  }
  if (!token) return null;
  const claims = await verifyToken(token);
  if (!claims || claims.kind !== "admin") return null;
  return claims;
}

export async function getDesktopUserFromRequest(req: NextRequest): Promise<{
  id: number;
  username: string;
  full_name: string;
  role: string;
} | null> {
  const authHdr = req.headers.get("authorization");
  const token = authHdr?.startsWith("Bearer ") ? authHdr.slice(7).trim() : "";
  if (!token) return null;
  const claims = await verifyToken(token);
  if (!claims || claims.kind !== "desktop") return null;

  await ensureSchema();
  const rows = await sql`
    SELECT id, username, full_name, role, is_active
    FROM users
    WHERE id = ${Number(claims.sub)}
    LIMIT 1
  `;
  const user = rows[0];
  if (!user || !user.is_active) return null;
  return {
    id: Number(user.id),
    username: String(user.username),
    full_name: String(user.full_name),
    role: String(user.role),
  };
}
