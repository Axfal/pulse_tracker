import crypto from "crypto";
import bcrypt from "bcryptjs";
import { SignJWT, jwtVerify } from "jose";

function deriveKeyMaterial(purpose: string): Buffer {
  const explicit =
    purpose === "vault" ? process.env.PASSWORD_VAULT_SECRET : process.env.JWT_SECRET;
  const seed =
    explicit ??
    `${purpose}:${process.env.DATABASE_URL ?? process.env.POSTGRES_URL ?? ""}:${process.env.ADMIN_DEFAULT_PASSWORD ?? ""}`;
  return crypto.createHash("sha256").update(seed).digest();
}

function getJwtSecretKey(): Uint8Array {
  return new Uint8Array(deriveKeyMaterial("jwt"));
}

function getAesKey(): Buffer {
  return deriveKeyMaterial("vault");
}

export function encryptUserPassword(plain: string): string {
  const iv = crypto.randomBytes(12);
  const cipher = crypto.createCipheriv("aes-256-gcm", getAesKey(), iv);
  const encrypted = Buffer.concat([cipher.update(plain, "utf8"), cipher.final()]);
  const tag = cipher.getAuthTag();
  return `${iv.toString("base64")}:${tag.toString("base64")}:${encrypted.toString("base64")}`;
}

export function decryptUserPassword(payload: string): string {
  if (!payload || !payload.includes(":")) return "";
  try {
    const [ivB64, tagB64, dataB64] = payload.split(":");
    const iv = Buffer.from(ivB64, "base64");
    const tag = Buffer.from(tagB64, "base64");
    const encrypted = Buffer.from(dataB64, "base64");
    const decipher = crypto.createDecipheriv("aes-256-gcm", getAesKey(), iv);
    decipher.setAuthTag(tag);
    const decrypted = Buffer.concat([decipher.update(encrypted), decipher.final()]);
    return decrypted.toString("utf8");
  } catch {
    return "";
  }
}

export async function hashPassword(plain: string): Promise<string> {
  return bcrypt.hash(plain, 10);
}

export async function verifyPassword(plain: string, hash: string): Promise<boolean> {
  return bcrypt.compare(plain, hash);
}

export interface TokenClaims {
  sub: string;
  username: string;
  role: string;
  kind: "admin" | "desktop";
}

export async function signDesktopToken(claims: TokenClaims): Promise<string> {
  // Desktop tokens remain valid until explicit user logout (10-year non-expiring session)
  return new SignJWT({
    username: claims.username,
    role: claims.role,
    kind: claims.kind,
  })
    .setProtectedHeader({ alg: "HS256" })
    .setSubject(claims.sub)
    .setIssuedAt()
    .setExpirationTime("3650d")
    .sign(getJwtSecretKey());
}

export async function signAdminToken(claims: TokenClaims): Promise<string> {
  return new SignJWT({
    username: claims.username,
    role: claims.role,
    kind: claims.kind,
  })
    .setProtectedHeader({ alg: "HS256" })
    .setSubject(claims.sub)
    .setIssuedAt()
    .setExpirationTime("7d")
    .sign(getJwtSecretKey());
}

export async function verifyToken(token: string): Promise<TokenClaims | null> {
  try {
    const { payload } = await jwtVerify(token, getJwtSecretKey());
    return {
      sub: String(payload.sub ?? ""),
      username: String(payload.username ?? ""),
      role: String(payload.role ?? ""),
      kind: (payload.kind === "admin" ? "admin" : "desktop") as "admin" | "desktop",
    };
  } catch {
    return null;
  }
}
