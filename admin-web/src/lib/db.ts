import { neon, type NeonQueryFunction } from "@neondatabase/serverless";
import { hashPassword } from "./crypto";

export const DATABASE_URL =
  process.env.DATABASE_URL ?? process.env.POSTGRES_URL ?? "";

function getSqlClient(): NeonQueryFunction<false, false> {
  if (!DATABASE_URL) {
    throw new Error(
      "DATABASE_URL environment variable is not configured. Set DATABASE_URL in Vercel."
    );
  }
  return neon(DATABASE_URL);
}

export const sql: NeonQueryFunction<false, false> = ((
  ...args: Parameters<NeonQueryFunction<false, false>>
) => getSqlClient()(...args)) as NeonQueryFunction<false, false>;

export const DEFAULT_DESKTOP_DOWNLOAD_URL =
  process.env.NEXT_PUBLIC_DESKTOP_DOWNLOAD_URL ?? "";

let schemaPromise: Promise<void> | null = null;

export async function ensureSchema(): Promise<void> {
  if (!schemaPromise) {
    schemaPromise = runMigrations().catch((err) => {
      schemaPromise = null;
      throw err;
    });
  }
  return schemaPromise;
}

async function runMigrations(): Promise<void> {
  await sql`
    CREATE TABLE IF NOT EXISTS admins (
      id SERIAL PRIMARY KEY,
      username TEXT UNIQUE NOT NULL,
      full_name TEXT NOT NULL DEFAULT 'System Admin',
      password_hash TEXT NOT NULL,
      created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
  `;

  await sql`
    CREATE TABLE IF NOT EXISTS users (
      id SERIAL PRIMARY KEY,
      full_name TEXT NOT NULL,
      username TEXT UNIQUE NOT NULL,
      role TEXT NOT NULL DEFAULT 'Member',
      password_hash TEXT NOT NULL,
      encrypted_password TEXT NOT NULL,
      is_active BOOLEAN NOT NULL DEFAULT TRUE,
      created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
      updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
      last_login_at TIMESTAMPTZ,
      last_seen_at TIMESTAMPTZ
    )
  `;

  await sql`
    CREATE TABLE IF NOT EXISTS tracking_policies (
      id INTEGER PRIMARY KEY,
      poll_interval_seconds INTEGER NOT NULL DEFAULT 2,
      idle_threshold_seconds INTEGER NOT NULL DEFAULT 120,
      screenshots_enabled BOOLEAN NOT NULL DEFAULT TRUE,
      screenshot_min_minutes INTEGER NOT NULL DEFAULT 1,
      screenshot_max_minutes INTEGER NOT NULL DEFAULT 10,
      auto_lock_minutes INTEGER NOT NULL DEFAULT 15,
      excluded_apps_json TEXT NOT NULL DEFAULT '[]',
      desktop_download_url TEXT NOT NULL DEFAULT '',
      updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
  `;

  await sql`
    CREATE TABLE IF NOT EXISTS work_sessions (
      id SERIAL PRIMARY KEY,
      user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      client_session_id INTEGER NOT NULL,
      status TEXT NOT NULL DEFAULT 'checked_in',
      checkin_at TIMESTAMPTZ NOT NULL,
      checkout_at TIMESTAMPTZ,
      active_seconds DOUBLE PRECISION NOT NULL DEFAULT 0,
      idle_seconds DOUBLE PRECISION NOT NULL DEFAULT 0,
      break_seconds DOUBLE PRECISION NOT NULL DEFAULT 0,
      current_app TEXT NOT NULL DEFAULT '',
      current_window TEXT NOT NULL DEFAULT '',
      current_web_app TEXT NOT NULL DEFAULT '',
      is_idle BOOLEAN NOT NULL DEFAULT FALSE,
      updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
      UNIQUE (user_id, client_session_id)
    )
  `;

  await sql`
    CREATE TABLE IF NOT EXISTS break_intervals (
      id SERIAL PRIMARY KEY,
      user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      client_break_id INTEGER NOT NULL,
      client_session_id INTEGER NOT NULL,
      started_at TIMESTAMPTZ NOT NULL,
      ended_at TIMESTAMPTZ,
      duration_seconds DOUBLE PRECISION NOT NULL DEFAULT 0,
      reason TEXT NOT NULL DEFAULT 'Break',
      updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
      UNIQUE (user_id, client_break_id)
    )
  `;

  await sql`
    CREATE TABLE IF NOT EXISTS activity_hourly (
      id SERIAL PRIMARY KEY,
      user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      hour_start TIMESTAMPTZ NOT NULL,
      active_seconds DOUBLE PRECISION NOT NULL DEFAULT 0,
      idle_seconds DOUBLE PRECISION NOT NULL DEFAULT 0,
      break_seconds DOUBLE PRECISION NOT NULL DEFAULT 0,
      updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
      UNIQUE (user_id, hour_start)
    )
  `;

  await sql`
    CREATE TABLE IF NOT EXISTS app_usage_daily (
      id SERIAL PRIMARY KEY,
      user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      work_date DATE NOT NULL,
      app_name TEXT NOT NULL,
      category TEXT NOT NULL DEFAULT 'Other',
      is_browser BOOLEAN NOT NULL DEFAULT FALSE,
      browser_name TEXT NOT NULL DEFAULT '',
      web_app TEXT NOT NULL DEFAULT '',
      active_seconds DOUBLE PRECISION NOT NULL DEFAULT 0,
      idle_seconds DOUBLE PRECISION NOT NULL DEFAULT 0,
      total_seconds DOUBLE PRECISION NOT NULL DEFAULT 0,
      updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
      UNIQUE (user_id, work_date, app_name, web_app)
    )
  `;

  await sql`
    CREATE TABLE IF NOT EXISTS screenshots (
      id SERIAL PRIMARY KEY,
      user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      client_shot_id TEXT NOT NULL,
      captured_at TIMESTAMPTZ NOT NULL,
      app_name TEXT NOT NULL DEFAULT '',
      window_title TEXT NOT NULL DEFAULT '',
      is_idle BOOLEAN NOT NULL DEFAULT FALSE,
      width INTEGER NOT NULL DEFAULT 0,
      height INTEGER NOT NULL DEFAULT 0,
      image_base64 TEXT NOT NULL,
      created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
      UNIQUE (user_id, client_shot_id)
    )
  `;

  await sql`
    CREATE TABLE IF NOT EXISTS realtime_events (
      id BIGSERIAL PRIMARY KEY,
      event_type TEXT NOT NULL,
      user_id INTEGER,
      payload_json TEXT NOT NULL DEFAULT '{}',
      created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
  `;

  // Seed default policy row
  await sql`
    INSERT INTO tracking_policies (
      id, poll_interval_seconds, idle_threshold_seconds, screenshots_enabled,
      screenshot_min_minutes, screenshot_max_minutes, auto_lock_minutes,
      excluded_apps_json, desktop_download_url
    ) VALUES (
      1, 2, 120, TRUE, 1, 10, 15, '[]', ${DEFAULT_DESKTOP_DOWNLOAD_URL}
    )
    ON CONFLICT (id) DO NOTHING
  `;

  // Seed default admin account if none exists
  const existingAdmins = await sql`SELECT COUNT(*)::int AS cnt FROM admins`;
  if ((existingAdmins[0]?.cnt ?? 0) === 0) {
    const defaultPw = process.env.ADMIN_DEFAULT_PASSWORD ?? "Admin@1234";
    const hash = await hashPassword(defaultPw);
    await sql`
      INSERT INTO admins (username, full_name, password_hash)
      VALUES ('admin', 'Pulse Admin', ${hash})
      ON CONFLICT (username) DO NOTHING
    `;
  }
}

export async function emitRealtimeEvent(
  eventType: string,
  userId: number | null,
  payload: Record<string, unknown>
): Promise<void> {
  await sql`
    INSERT INTO realtime_events (event_type, user_id, payload_json)
    VALUES (${eventType}, ${userId}, ${JSON.stringify(payload)})
  `;
}
