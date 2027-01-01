"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  Activity,
  Calendar,
  Camera,
  Check,
  Clock,
  Copy,
  Download,
  Eye,
  EyeOff,
  Globe,
  KeyRound,
  LayoutDashboard,
  LogOut,
  Menu,
  Plus,
  RefreshCw,
  Search,
  Settings,
  Shield,
  Trash2,
  UserPlus,
  Users,
  Wifi,
  X,
} from "lucide-react";

type Timeframe = "daily" | "weekly" | "monthly" | "yearly";
type NavTab = "overview" | "users" | "screenshots" | "policy";

interface AdminUserRow {
  id: number;
  full_name: string;
  username: string;
  role: string;
  password: string;
  is_active: boolean;
  is_online: boolean;
  live_status: string;
  current_app: string;
  current_web_app: string;
  today_active_seconds: number;
  today_idle_seconds: number;
  today_break_seconds: number;
  last_login_at: string | null;
  last_seen_at: string | null;
}

interface DashboardData {
  timeframe: Timeframe;
  range?: {
    start_at: string;
    end_at: string;
  };
  totals: {
    active_seconds: number;
    idle_seconds: number;
    break_seconds: number;
    focus_score: number;
    sessions_count: number;
    screenshots_count: number;
  };
  employee_attendance: Array<{
    user_id: number;
    full_name: string;
    username: string;
    role: string;
    sessions_count: number;
    first_checkin_at: string | null;
    last_checkout_at: string | null;
    has_active_shift: boolean;
    active_seconds: number;
    idle_seconds: number;
    break_seconds: number;
    total_shift_seconds: number;
    focus_score: number;
  }>;
  sessions: Array<{
    id: number;
    user_id: number;
    full_name: string;
    username: string;
    role?: string;
    status: string;
    checkin_at: string;
    checkout_at: string | null;
    active_seconds: number;
    idle_seconds: number;
    break_seconds: number;
    current_app: string;
    current_web_app: string;
    is_idle: boolean;
  }>;
  top_apps: Array<{
    rank: number;
    app_name: string;
    category: string;
    is_browser: boolean;
    active_seconds: number;
    idle_seconds: number;
    total_seconds: number;
  }>;
  web_apps: Array<{
    rank: number;
    web_app: string;
    browser_name: string;
    category: string;
    active_seconds: number;
    idle_seconds: number;
    total_seconds: number;
  }>;
  screenshots: Array<{
    id: number;
    user_id: number;
    full_name: string;
    username: string;
    captured_at: string;
    app_name: string;
    window_title: string;
    width: number;
    height: number;
    image_base64: string;
  }>;
}

interface PolicyData {
  poll_interval_seconds: number;
  idle_threshold_seconds: number;
  screenshots_enabled: boolean;
  screenshot_min_minutes: number;
  screenshot_max_minutes: number;
  auto_lock_minutes: number;
  excluded_apps: string[];
  desktop_download_url: string;
}

function fmtDuration(sec: number): string {
  const s = Math.max(0, Math.round(sec));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const rem = s % 60;
  if (h > 0) return `${h}h ${String(m).padStart(2, "0")}m`;
  if (m > 0) return `${m}m ${String(rem).padStart(2, "0")}s`;
  return `${rem}s`;
}

function toLocalDateStr(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function getLocalTimeframeBounds(timeframe: Timeframe): {
  startAt: string;
  endAt: string;
  startDate: string;
  endDate: string;
  label: string;
} {
  const now = new Date();
  const dayStart = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 0, 0, 0, 0);
  const dayEnd = new Date(dayStart.getTime() + 86_400_000);

  let start = dayStart;
  let end = dayEnd;
  let label = dayStart.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });

  if (timeframe === "weekly") {
    start = new Date(dayStart.getFullYear(), dayStart.getMonth(), dayStart.getDate() - 6, 0, 0, 0, 0);
    label = `${start.toLocaleDateString(undefined, { month: "short", day: "numeric" })} – ${dayStart.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" })}`;
  } else if (timeframe === "monthly") {
    start = new Date(dayStart.getFullYear(), dayStart.getMonth(), dayStart.getDate() - 29, 0, 0, 0, 0);
    label = `${start.toLocaleDateString(undefined, { month: "short", day: "numeric" })} – ${dayStart.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" })}`;
  } else if (timeframe === "yearly") {
    start = new Date(now.getFullYear(), 0, 1, 0, 0, 0, 0);
    end = new Date(now.getFullYear() + 1, 0, 1, 0, 0, 0, 0);
    label = `Year ${now.getFullYear()}`;
  }

  const inclusiveEndDay = new Date(end.getTime() - 86_400_000);
  return {
    startAt: start.toISOString(),
    endAt: end.toISOString(),
    startDate: toLocalDateStr(start),
    endDate: toLocalDateStr(inclusiveEndDay),
    label,
  };
}

function fmtDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

function fmtTimeOnly(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleTimeString(undefined, {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

function fmtDateOnly(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleDateString(undefined, {
    weekday: "short",
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

function computeSessionSpanSeconds(checkinAt: string, checkoutAt: string | null): number {
  const start = new Date(checkinAt).getTime();
  const end = checkoutAt ? new Date(checkoutAt).getTime() : Date.now();
  if (!Number.isFinite(start) || !Number.isFinite(end)) return 0;
  return Math.max(0, (end - start) / 1000);
}

function PulseLogo({ size = 40 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 128 128" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <linearGradient id="ptAdminGrad" x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stopColor="#008069" />
          <stop offset="55%" stopColor="#00A884" />
          <stop offset="100%" stopColor="#25D366" />
        </linearGradient>
      </defs>
      <rect x="6" y="6" width="116" height="116" rx="30" fill="url(#ptAdminGrad)" />
      <circle cx="64" cy="64" r="37" fill="none" stroke="#FFFFFF" strokeOpacity="0.22" strokeWidth="3" />
      <path
        d="M22 66 H40 L49 41 L61 88 L73 34 L84 74 L91 62 H106"
        fill="none"
        stroke="#FFFFFF"
        strokeWidth="7.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle cx="96" cy="33" r="8" fill="#D9FDD3" />
      <circle cx="96" cy="33" r="4.5" fill="#25D366" />
    </svg>
  );
}

export default function AdminPortalPage() {
  const [authChecked, setAuthChecked] = useState(false);
  const [isAdmin, setIsAdmin] = useState(false);
  const [loginUser, setLoginUser] = useState("admin");
  const [loginPass, setLoginPass] = useState("");
  const [loginErr, setLoginErr] = useState("");
  const [loginBusy, setLoginBusy] = useState(false);

  const [tab, setTab] = useState<NavTab>("overview");
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [timeframe, setTimeframe] = useState<Timeframe>("daily");
  const [selectedUserId, setSelectedUserId] = useState<string>("all");
  const [streamOnline, setStreamOnline] = useState(false);
  const [lastPulseLabel, setLastPulseLabel] = useState("Connecting...");

  const [users, setUsers] = useState<AdminUserRow[]>([]);
  const [downloadUrl, setDownloadUrl] = useState("");
  const [dashboard, setDashboard] = useState<DashboardData | null>(null);
  const [policy, setPolicy] = useState<PolicyData>({
    poll_interval_seconds: 2,
    idle_threshold_seconds: 120,
    screenshots_enabled: true,
    screenshot_min_minutes: 1,
    screenshot_max_minutes: 10,
    auto_lock_minutes: 15,
    excluded_apps: [],
    desktop_download_url: "",
  });
  const [excludedText, setExcludedText] = useState("");
  const [policyMsg, setPolicyMsg] = useState("");

  // Create user form state
  const [newFullName, setNewFullName] = useState("");
  const [newUsername, setNewUsername] = useState("");
  const [newRole, setNewRole] = useState("Member");
  const [newPassword, setNewPassword] = useState("");
  const [createErr, setCreateErr] = useState("");
  const [createdCreds, setCreatedCreds] = useState<AdminUserRow | null>(null);

  // Password visibility & copy feedback
  const [revealedIds, setRevealedIds] = useState<Record<number, boolean>>({});
  const [copiedId, setCopiedId] = useState<number | string | null>(null);
  const [previewShot, setPreviewShot] = useState<DashboardData["screenshots"][0] | null>(null);
  const [sessionSearch, setSessionSearch] = useState("");
  const [sessionStatusFilter, setSessionStatusFilter] = useState<string>("all");

  const loadAll = useCallback(async () => {
    const bounds = getLocalTimeframeBounds(timeframe);
    const dashQuery = new URLSearchParams({
      userId: selectedUserId,
      timeframe,
      startAt: bounds.startAt,
      endAt: bounds.endAt,
      startDate: bounds.startDate,
      endDate: bounds.endDate,
    });
    const [uRes, dRes, pRes] = await Promise.all([
      fetch("/api/admin/users"),
      fetch(`/api/admin/dashboard?${dashQuery.toString()}`),
      fetch("/api/admin/settings"),
    ]);
    if (uRes.status === 401) {
      setIsAdmin(false);
      return;
    }
    if (uRes.ok) {
      const uJson = await uRes.json();
      setUsers(uJson.users ?? []);
      setDownloadUrl(uJson.desktop_download_url ?? "");
    }
    if (dRes.ok) {
      const dJson = await dRes.json();
      setDashboard(dJson);
    }
    if (pRes.ok) {
      const pJson = await pRes.json();
      setPolicy(pJson);
      setExcludedText((pJson.excluded_apps ?? []).join(", "));
    }
  }, [selectedUserId, timeframe]);

  useEffect(() => {
    fetch("/api/admin/auth")
      .then((r) => {
        setIsAdmin(r.ok);
        setAuthChecked(true);
      })
      .catch(() => setAuthChecked(true));
  }, []);

  useEffect(() => {
    if (!isAdmin) return;
    loadAll();
  }, [isAdmin, loadAll]);

  // Real-time SSE stream for instant updates
  useEffect(() => {
    if (!isAdmin) return;
    const es = new EventSource("/api/realtime/stream");
    es.addEventListener("connected", () => {
      setStreamOnline(true);
      setLastPulseLabel("Live Stream Connected");
    });
    es.addEventListener("pulse", (ev) => {
      try {
        const parsed = JSON.parse((ev as MessageEvent).data);
        setLastPulseLabel(`Live event: ${parsed.event_type}`);
      } catch {
        setLastPulseLabel("Live update received");
      }
      loadAll();
    });
    es.onerror = () => {
      setStreamOnline(false);
      setLastPulseLabel("Reconnecting stream...");
    };
    return () => {
      es.close();
    };
  }, [isAdmin, loadAll]);

  const handleAdminLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoginErr("");
    setLoginBusy(true);
    try {
      const res = await fetch("/api/admin/auth", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: loginUser, password: loginPass }),
      });
      const json = await res.json();
      if (!res.ok) {
        setLoginErr(json.error || "Sign in failed.");
      } else {
        setIsAdmin(true);
        setLoginPass("");
      }
    } catch {
      setLoginErr("Network error reaching backend.");
    } finally {
      setLoginBusy(false);
    }
  };

  const handleAdminLogout = async () => {
    await fetch("/api/admin/auth", { method: "DELETE" });
    setIsAdmin(false);
  };

  const generatePassword = () => {
    const chars = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789!@#$";
    let pw = "";
    for (let i = 0; i < 12; i++) {
      pw += chars[Math.floor(Math.random() * chars.length)];
    }
    setNewPassword(pw);
  };

  const handleCreateUser = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreateErr("");
    setCreatedCreds(null);
    const res = await fetch("/api/admin/users", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        full_name: newFullName,
        username: newUsername,
        role: newRole,
        password: newPassword,
      }),
    });
    const json = await res.json();
    if (!res.ok) {
      setCreateErr(json.error || "Unable to create user.");
      return;
    }
    setCreatedCreds(json.user);
    setNewFullName("");
    setNewUsername("");
    setNewRole("Member");
    setNewPassword("");
    loadAll();
  };

  const copyCredentials = async (u: AdminUserRow | { id: number | string; full_name: string; username: string; role: string; password: string }) => {
    const text = [
      `Pulse Tracker — Account Credentials`,
      `Name: ${u.full_name}`,
      `Username: ${u.username}`,
      `Password: ${u.password}`,
      `Role: ${u.role}`,
      downloadUrl ? `Download Desktop App (.exe): ${downloadUrl}` : "",
    ]
      .filter(Boolean)
      .join("\n");
    await navigator.clipboard.writeText(text);
    setCopiedId(u.id);
    setTimeout(() => setCopiedId(null), 2000);
  };

  const copyDownloadLink = async () => {
    if (!downloadUrl) return;
    await navigator.clipboard.writeText(downloadUrl);
    setCopiedId("download-link");
    setTimeout(() => setCopiedId(null), 2000);
  };

  const handleToggleActive = async (u: AdminUserRow) => {
    await fetch(`/api/admin/users/${u.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ is_active: !u.is_active }),
    });
    loadAll();
  };

  const handleResetUserPassword = async (u: AdminUserRow) => {
    const nextPw = window.prompt(`Enter new password for ${u.full_name} (@${u.username}):`);
    if (!nextPw || nextPw.length < 6) return;
    await fetch(`/api/admin/users/${u.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ password: nextPw }),
    });
    loadAll();
  };

  const handleDeleteUser = async (u: AdminUserRow) => {
    if (!window.confirm(`Delete user ${u.full_name} (@${u.username}) and their synced logs?`)) {
      return;
    }
    await fetch(`/api/admin/users/${u.id}`, { method: "DELETE" });
    loadAll();
  };

  const handleSavePolicy = async (e: React.FormEvent) => {
    e.preventDefault();
    setPolicyMsg("");
    const excluded = excludedText
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    const res = await fetch("/api/admin/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...policy, excluded_apps: excluded }),
    });
    if (res.ok) {
      setPolicyMsg("Global tracking & screenshot policy saved to NeonDB!");
      loadAll();
    } else {
      setPolicyMsg("Failed to save settings.");
    }
  };

  if (!authChecked) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[#F0F2F5] text-[#54656F] font-semibold">
        Connecting to Pulse Tracker Admin...
      </div>
    );
  }

  if (!isAdmin) {
    return (
      <div className="min-h-screen flex items-center justify-center p-6 bg-[#F0F2F5]">
        <div className="w-full max-w-4xl bg-white border border-[#E2E8EE] rounded-2xl shadow-sm overflow-hidden grid md:grid-cols-5">
          <div className="md:col-span-2 p-8 text-white flex flex-col justify-between bg-gradient-to-br from-[#008069] via-[#00A884] to-[#25D366]">
            <div>
              <PulseLogo size={64} />
              <h1 className="mt-4 text-2xl font-extrabold">Pulse Tracker</h1>
              <p className="mt-2 text-sm text-[#E7F8F2]">
                Central Admin Control Panel powered by Next.js, Vercel &amp; NeonDB PostgreSQL.
              </p>
              <ul className="mt-6 space-y-2.5 text-xs font-semibold text-white/95">
                <li className="flex items-center gap-2"><Shield size={15} /> Create &amp; Manage Team Users</li>
                <li className="flex items-center gap-2"><KeyRound size={15} /> Recover &amp; Share Passwords</li>
                <li className="flex items-center gap-2"><Wifi size={15} /> Real-Time Check-In &amp; Activity Stream</li>
                <li className="flex items-center gap-2"><Camera size={15} /> Central Random Screenshot Policy</li>
                <li className="flex items-center gap-2"><Download size={15} /> Distribute Desktop App (.exe)</li>
              </ul>
            </div>
            <p className="text-[11px] text-[#D9FDD3] font-semibold mt-8">
              Default Admin: admin / Admin@1234
            </p>
          </div>

          <form onSubmit={handleAdminLogin} className="md:col-span-3 p-8 md:p-10 flex flex-col justify-center">
            <h2 className="text-2xl font-bold text-[#111B21]">Admin Sign In</h2>
            <p className="text-sm text-[#54656F] mt-1">
              Sign in to manage users, live activity, and desktop tracking rules.
            </p>

            {loginErr && (
              <div className="mt-4 p-3 rounded-lg bg-red-50 border border-red-200 text-red-700 text-sm font-semibold">
                {loginErr}
              </div>
            )}

            <div className="mt-5 space-y-4">
              <div>
                <label className="block text-xs font-bold text-[#111B21] mb-1.5">
                  Admin Username
                </label>
                <input
                  value={loginUser}
                  onChange={(e) => setLoginUser(e.target.value)}
                  className="w-full px-3.5 py-2.5 rounded-lg border border-[#CBD5E1] focus:outline-none focus:border-[#00A884]"
                  required
                />
              </div>
              <div>
                <label className="block text-xs font-bold text-[#111B21] mb-1.5">
                  Password
                </label>
                <input
                  type="password"
                  value={loginPass}
                  onChange={(e) => setLoginPass(e.target.value)}
                  placeholder="Enter admin password"
                  className="w-full px-3.5 py-2.5 rounded-lg border border-[#CBD5E1] focus:outline-none focus:border-[#00A884]"
                  required
                />
              </div>
              <button
                type="submit"
                disabled={loginBusy}
                className="w-full py-3 rounded-lg bg-[#00A884] hover:bg-[#008F72] text-white font-bold transition cursor-pointer disabled:opacity-60"
              >
                {loginBusy ? "Signing In..." : "Sign In to Admin Panel"}
              </button>
            </div>
          </form>
        </div>
      </div>
    );
  }

  const navItems = [
    { id: "overview" as const, label: "Live Overview", icon: LayoutDashboard },
    { id: "users" as const, label: "Users & Passwords", icon: Users },
    { id: "screenshots" as const, label: "Screenshots Vault", icon: Camera },
    { id: "policy" as const, label: "Tracking & Policy", icon: Settings },
  ];

  const renderSidebarContent = (onNavigate?: () => void) => (
    <>
      <div className="flex items-center justify-between px-2 py-2">
        <div className="flex items-center gap-3">
          <PulseLogo size={38} />
          <div>
            <div className="font-extrabold text-[15px] text-[#008069] leading-tight">
              Pulse Tracker
            </div>
            <div className="text-[11px] font-semibold text-[#667781]">Admin Panel • NeonDB</div>
          </div>
        </div>
        {onNavigate && (
          <button
            onClick={onNavigate}
            className="lg:hidden p-1.5 rounded-lg text-[#54656F] hover:bg-[#F7F8FA] cursor-pointer"
            aria-label="Close navigation"
          >
            <X size={20} />
          </button>
        )}
      </div>

      <nav className="mt-6 space-y-1 flex-1">
        {navItems.map((item) => {
          const Icon = item.icon;
          const active = tab === item.id;
          return (
            <button
              key={item.id}
              onClick={() => {
                setTab(item.id);
                onNavigate?.();
              }}
              className={`w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-sm font-semibold transition cursor-pointer ${
                active
                  ? "bg-[#E7F8F2] text-[#008069] font-bold"
                  : "text-[#54656F] hover:bg-[#F7F8FA] hover:text-[#111B21]"
              }`}
            >
              <Icon size={18} />
              {item.label}
            </button>
          );
        })}
      </nav>

      {/* Shareable Desktop .exe Download Card */}
      <div className="p-3.5 rounded-xl bg-[#E7F8F2] border border-[#BCEAD5] mb-3">
        <div className="text-xs font-bold text-[#008069] flex items-center gap-1.5">
          <Download size={14} /> Desktop App (.exe)
        </div>
        <p className="text-[11px] text-[#54656F] mt-1">
          Send the Windows installer to team members.
        </p>
        <div className="mt-2.5 flex gap-1.5">
          <a
            href={downloadUrl || "#"}
            target="_blank"
            rel="noreferrer"
            className="flex-1 text-center py-1.5 px-2 rounded-lg bg-[#00A884] hover:bg-[#008F72] text-white text-xs font-bold"
          >
            Download .exe
          </a>
          <button
            onClick={copyDownloadLink}
            className="px-2.5 py-1.5 rounded-lg bg-white border border-[#CBD5E1] text-xs font-semibold hover:border-[#00A884] cursor-pointer"
            title="Copy installer link"
          >
            {copiedId === "download-link" ? <Check size={14} className="text-[#008069]" /> : <Copy size={14} />}
          </button>
        </div>
      </div>

      <button
        onClick={handleAdminLogout}
        className="w-full flex items-center justify-center gap-2 py-2 rounded-lg border border-[#CBD5E1] bg-white hover:bg-red-50 hover:text-red-600 text-xs font-bold cursor-pointer"
      >
        <LogOut size={14} /> Sign Out Admin
      </button>
    </>
  );

  const timeframeLabel = getLocalTimeframeBounds(timeframe).label;

  const filteredSessions = (dashboard?.sessions ?? []).filter((s) => {
    if (sessionStatusFilter !== "all" && s.status !== sessionStatusFilter) {
      return false;
    }
    const q = sessionSearch.trim().toLowerCase();
    if (!q) return true;
    return (
      s.full_name.toLowerCase().includes(q) ||
      s.username.toLowerCase().includes(q) ||
      (s.current_app || "").toLowerCase().includes(q) ||
      (s.current_web_app || "").toLowerCase().includes(q)
    );
  });

  const exportAttendanceCsv = () => {
    const rows = filteredSessions.map((s) => {
      const span = computeSessionSpanSeconds(s.checkin_at, s.checkout_at);
      const total = s.active_seconds + s.idle_seconds;
      const focus = total > 0 ? ((s.active_seconds / total) * 100).toFixed(1) : "0.0";
      return [
        s.full_name,
        `@${s.username}`,
        s.role ?? "Member",
        fmtDateOnly(s.checkin_at),
        fmtDateTime(s.checkin_at),
        s.checkout_at ? fmtDateTime(s.checkout_at) : "Active / Checked In",
        fmtDuration(span),
        fmtDuration(s.active_seconds),
        fmtDuration(s.idle_seconds),
        fmtDuration(s.break_seconds),
        `${focus}%`,
        s.status,
      ];
    });
    const header = [
      "Employee",
      "Username",
      "Role",
      "Date",
      "Check-In Time",
      "Check-Out Time",
      "Shift Duration",
      "Active Time",
      "Idle Time",
      "Break Time",
      "Focus %",
      "Status",
    ];
    const escapeCell = (v: string) => `"${String(v).replaceAll('"', '""')}"`;
    const csv = [header, ...rows].map((r) => r.map(escapeCell).join(",")).join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `pulse-attendance-${timeframe}-${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="min-h-screen flex flex-col lg:flex-row bg-[#F0F2F5] text-[#111B21]">
      {/* Mobile & Tablet Top Navbar */}
      <div className="lg:hidden sticky top-0 z-30 bg-white border-b border-[#E2E8EE] px-4 py-3 flex items-center justify-between gap-3">
        <div className="flex items-center gap-2.5 min-w-0">
          <PulseLogo size={32} />
          <div className="min-w-0">
            <div className="font-extrabold text-sm text-[#008069] truncate">Pulse Tracker</div>
            <div className="text-[11px] font-semibold text-[#667781] truncate">Admin Panel</div>
          </div>
        </div>
        <button
          onClick={() => setMobileMenuOpen(true)}
          className="p-2 rounded-lg border border-[#E2E8EE] bg-[#F7F8FA] text-[#111B21] cursor-pointer"
          aria-label="Open navigation"
        >
          <Menu size={20} />
        </button>
      </div>

      {/* Mobile & Tablet Slide-Over Drawer */}
      {mobileMenuOpen && (
        <div
          onClick={() => setMobileMenuOpen(false)}
          className="lg:hidden fixed inset-0 z-40 bg-black/40 flex"
        >
          <aside
            onClick={(e) => e.stopPropagation()}
            className="w-72 max-w-[85vw] h-full bg-white border-r border-[#E2E8EE] flex flex-col p-4 overflow-y-auto"
          >
            {renderSidebarContent(() => setMobileMenuOpen(false))}
          </aside>
        </div>
      )}

      {/* Desktop Sidebar */}
      <aside className="hidden lg:flex w-64 bg-white border-r border-[#E2E8EE] flex-col p-4 shrink-0 sticky top-0 h-screen overflow-y-auto">
        {renderSidebarContent()}
      </aside>

      {/* Main Content */}
      <main className="flex-1 min-w-0 p-4 sm:p-6 overflow-y-auto">
        {/* Top Realtime Bar */}
        <header className="flex flex-col md:flex-row md:items-center justify-between gap-4 mb-6">
          <div className="min-w-0">
            <h1 className="text-lg sm:text-xl font-extrabold text-[#111B21] truncate">
              {tab === "overview" && "Real-Time Team Activity Dashboard"}
              {tab === "users" && "User Directory & Password Vault"}
              {tab === "screenshots" && "Synced Screenshots Audit Vault"}
              {tab === "policy" && "Global Tracking & Screenshot Control"}
            </h1>
            <div className="flex flex-wrap items-center gap-2 mt-1 text-xs font-semibold text-[#54656F]">
              <span
                className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full ${
                  streamOnline ? "bg-[#D9FDD3] text-[#008069]" : "bg-amber-100 text-amber-700"
                }`}
              >
                <span className={`w-2 h-2 rounded-full ${streamOnline ? "bg-[#25D366]" : "bg-amber-500"}`} />
                {lastPulseLabel}
              </span>
              <span>•</span>
              <span>{users.filter((u) => u.is_online).length} Online Now</span>
              <span>•</span>
              <span className="inline-flex items-center gap-1 text-[#008069]">
                <Calendar size={13} />
                <span className="capitalize">{timeframe}</span>: {timeframeLabel}
              </span>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 w-full md:w-auto">
            <select
              value={selectedUserId}
              onChange={(e) => setSelectedUserId(e.target.value)}
              className="flex-1 sm:flex-none min-w-[160px] h-9 px-3 rounded-lg bg-white border border-[#CBD5E1] text-xs font-semibold"
            >
              <option value="all">All Team Members</option>
              {users.map((u) => (
                <option key={u.id} value={String(u.id)}>
                  {u.full_name} (@{u.username})
                </option>
              ))}
            </select>

            <div className="flex bg-white border border-[#E2E8EE] rounded-lg p-0.5 overflow-x-auto">
              {(["daily", "weekly", "monthly", "yearly"] as const).map((tf) => (
                <button
                  key={tf}
                  onClick={() => setTimeframe(tf)}
                  className={`px-2.5 sm:px-3 py-1.5 rounded-md text-xs font-bold capitalize cursor-pointer whitespace-nowrap ${
                    timeframe === tf
                      ? "bg-[#008069] text-white"
                      : "text-[#54656F] hover:text-[#008069]"
                  }`}
                >
                  {tf}
                </button>
              ))}
            </div>

            <button
              onClick={loadAll}
              className="h-9 w-9 flex items-center justify-center rounded-lg bg-white border border-[#CBD5E1] hover:border-[#00A884] cursor-pointer shrink-0"
              title="Refresh now"
            >
              <RefreshCw size={16} className="text-[#008069]" />
            </button>
          </div>
        </header>

        {/* TAB 1: LIVE OVERVIEW */}
        {tab === "overview" && (
          <div className="space-y-5">
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              {[
                { label: "Total Active Time", val: fmtDuration(dashboard?.totals.active_seconds ?? 0), sub: `${dashboard?.totals.sessions_count ?? 0} shift(s)` },
                { label: "Total Idle Time", val: fmtDuration(dashboard?.totals.idle_seconds ?? 0), sub: "Inactivity across shifts" },
                { label: "Total Break Time", val: fmtDuration(dashboard?.totals.break_seconds ?? 0), sub: "Logged breaks" },
                { label: "Focus & Screenshots", val: `${(dashboard?.totals.focus_score ?? 0).toFixed(1)}%`, sub: `${dashboard?.totals.screenshots_count ?? 0} synced shots` },
              ].map((k) => (
                <div key={k.label} className="bg-white border border-[#E2E8EE] rounded-2xl p-4">
                  <div className="text-xs font-semibold text-[#54656F]">{k.label}</div>
                  <div className="font-mono-tabular text-2xl font-bold text-[#111B21] mt-1">{k.val}</div>
                  <div className="text-[11px] text-[#667781] mt-1">{k.sub}</div>
                </div>
              ))}
            </div>

            {/* Live Team Status Table */}
            <div className="bg-white border border-[#E2E8EE] rounded-2xl p-5">
              <h2 className="text-sm font-bold text-[#111B21] mb-3 flex items-center gap-2">
                <Activity size={16} className="text-[#00A884]" /> Live Employee Status
              </h2>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="bg-[#008069] text-white">
                      <th className="p-2.5 rounded-tl-lg">Employee</th>
                      <th className="p-2.5">Connection</th>
                      <th className="p-2.5">Shift Status</th>
                      <th className="p-2.5">Current App / Web App</th>
                      <th className="p-2.5">Active Today</th>
                      <th className="p-2.5">Idle Today</th>
                      <th className="p-2.5 rounded-tr-lg">Break Today</th>
                    </tr>
                  </thead>
                  <tbody>
                    {users.map((u) => (
                      <tr key={u.id} className="border-b border-[#EDF1F5] hover:bg-[#F7F8FA]">
                        <td className="p-2.5 font-bold">
                          {u.full_name} <span className="text-[#667781] font-normal">@{u.username}</span>
                        </td>
                        <td className="p-2.5">
                          <span
                            className={`px-2 py-0.5 rounded-full font-bold ${
                              u.is_online ? "bg-[#D9FDD3] text-[#008069]" : "bg-slate-100 text-slate-600"
                            }`}
                          >
                            {u.is_online ? "Online" : "Offline"}
                          </span>
                        </td>
                        <td className="p-2.5 capitalize font-semibold">
                          {u.live_status.replace("_", " ")}
                        </td>
                        <td className="p-2.5 text-[#008069] font-semibold">
                          {u.current_web_app
                            ? `${u.current_web_app} (${u.current_app})`
                            : u.current_app || "—"}
                        </td>
                        <td className="p-2.5 font-mono-tabular font-semibold">{fmtDuration(u.today_active_seconds)}</td>
                        <td className="p-2.5 font-mono-tabular">{fmtDuration(u.today_idle_seconds)}</td>
                        <td className="p-2.5 font-mono-tabular">{fmtDuration(u.today_break_seconds)}</td>
                      </tr>
                    ))}
                    {users.length === 0 && (
                      <tr>
                        <td colSpan={7} className="p-6 text-center text-[#667781]">
                          No users created yet. Open &ldquo;Users &amp; Passwords&rdquo; to create your first user.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Period Attendance Summary (Daily / Weekly / Monthly / Yearly) */}
            <div className="bg-white border border-[#E2E8EE] rounded-2xl p-5">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 mb-3">
                <div>
                  <h2 className="text-sm font-bold text-[#111B21] flex items-center gap-2">
                    <Calendar size={16} className="text-[#00A884]" />
                    <span className="capitalize">{timeframe}</span> Attendance &amp; Time Summary
                  </h2>
                  <p className="text-[11px] text-[#667781] mt-0.5">
                    Per-employee check-in/check-out rollup and time breakdown for {timeframeLabel}. Click a row to filter.
                  </p>
                </div>
                {selectedUserId !== "all" && (
                  <button
                    onClick={() => setSelectedUserId("all")}
                    className="self-start sm:self-auto px-3 py-1 rounded-lg bg-[#E7F8F2] text-[#008069] text-xs font-bold cursor-pointer hover:bg-[#D9FDD3]"
                  >
                    Show All Employees
                  </button>
                )}
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="bg-[#008069] text-white">
                      <th className="p-2.5 rounded-tl-lg">Employee</th>
                      <th className="p-2.5">Shifts</th>
                      <th className="p-2.5">First Check-In</th>
                      <th className="p-2.5">Last Check-Out</th>
                      <th className="p-2.5">Shift Span</th>
                      <th className="p-2.5">Active Time</th>
                      <th className="p-2.5">Idle Time</th>
                      <th className="p-2.5">Break Time</th>
                      <th className="p-2.5 rounded-tr-lg">Focus</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(dashboard?.employee_attendance ?? []).map((emp) => (
                      <tr
                        key={emp.user_id}
                        onClick={() =>
                          setSelectedUserId(
                            selectedUserId === String(emp.user_id) ? "all" : String(emp.user_id)
                          )
                        }
                        className="border-b border-[#EDF1F5] hover:bg-[#F7F8FA] cursor-pointer"
                        title="Click to filter by this employee"
                      >
                        <td className="p-2.5">
                          <div className="font-bold text-[#111B21]">
                            {emp.full_name}{" "}
                            <span className="text-[#667781] font-normal">@{emp.username}</span>
                          </div>
                          <div className="text-[11px] text-[#667781]">{emp.role}</div>
                        </td>
                        <td className="p-2.5 font-mono-tabular font-bold">{emp.sessions_count}</td>
                        <td className="p-2.5 font-mono-tabular whitespace-nowrap">
                          {timeframe === "daily"
                            ? fmtTimeOnly(emp.first_checkin_at)
                            : fmtDateTime(emp.first_checkin_at)}
                        </td>
                        <td className="p-2.5 font-mono-tabular whitespace-nowrap">
                          {emp.has_active_shift ? (
                            <span className="px-2 py-0.5 rounded-full bg-[#D9FDD3] text-[#008069] font-bold">
                              Active Now
                            </span>
                          ) : timeframe === "daily" ? (
                            fmtTimeOnly(emp.last_checkout_at)
                          ) : (
                            fmtDateTime(emp.last_checkout_at)
                          )}
                        </td>
                        <td className="p-2.5 font-mono-tabular">{fmtDuration(emp.total_shift_seconds)}</td>
                        <td className="p-2.5 font-mono-tabular font-bold text-[#008069]">
                          {fmtDuration(emp.active_seconds)}
                        </td>
                        <td className="p-2.5 font-mono-tabular">{fmtDuration(emp.idle_seconds)}</td>
                        <td className="p-2.5 font-mono-tabular">{fmtDuration(emp.break_seconds)}</td>
                        <td className="p-2.5 font-mono-tabular font-bold">
                          {emp.focus_score.toFixed(1)}%
                        </td>
                      </tr>
                    ))}
                    {(dashboard?.employee_attendance ?? []).length === 0 && (
                      <tr>
                        <td colSpan={9} className="p-6 text-center text-[#667781]">
                          No attendance records for this timeframe yet.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Detailed Check-In & Check-Out Shift Logs */}
            <div className="bg-white border border-[#E2E8EE] rounded-2xl p-5">
              <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3 mb-4">
                <div>
                  <h2 className="text-sm font-bold text-[#111B21] flex items-center gap-2">
                    <Clock size={16} className="text-[#00A884]" />
                    Detailed Check-In &amp; Check-Out Logs ({filteredSessions.length})
                  </h2>
                  <p className="text-[11px] text-[#667781] mt-0.5">
                    Every shift recorded during {timeframeLabel} with exact check-in, check-out, active, idle, and break durations.
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <div className="relative flex-1 sm:flex-none min-w-[180px]">
                    <Search
                      size={14}
                      className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[#667781]"
                    />
                    <input
                      value={sessionSearch}
                      onChange={(e) => setSessionSearch(e.target.value)}
                      placeholder="Filter employee or app..."
                      className="w-full h-8 pl-8 pr-3 rounded-lg border border-[#CBD5E1] text-xs focus:outline-none focus:border-[#00A884]"
                    />
                  </div>
                  <select
                    value={sessionStatusFilter}
                    onChange={(e) => setSessionStatusFilter(e.target.value)}
                    className="h-8 px-2.5 rounded-lg border border-[#CBD5E1] bg-white text-xs font-semibold"
                  >
                    <option value="all">All Statuses</option>
                    <option value="checked_in">Checked In</option>
                    <option value="on_break">On Break</option>
                    <option value="checked_out">Checked Out</option>
                  </select>
                  <button
                    type="button"
                    onClick={exportAttendanceCsv}
                    disabled={filteredSessions.length === 0}
                    className="inline-flex items-center gap-1.5 h-8 px-3 rounded-lg bg-[#E7F8F2] text-[#008069] border border-[#BCEAD5] text-xs font-bold cursor-pointer hover:bg-[#D9FDD3] disabled:opacity-50"
                  >
                    <Download size={13} /> Export CSV
                  </button>
                </div>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="bg-[#008069] text-white">
                      <th className="p-2.5 rounded-tl-lg">Employee</th>
                      <th className="p-2.5">Date</th>
                      <th className="p-2.5">Check-In Time</th>
                      <th className="p-2.5">Check-Out Time</th>
                      <th className="p-2.5">Shift Duration</th>
                      <th className="p-2.5">Active Time</th>
                      <th className="p-2.5">Idle Time</th>
                      <th className="p-2.5">Break Time</th>
                      <th className="p-2.5">Focus</th>
                      <th className="p-2.5 rounded-tr-lg">Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredSessions.map((s) => {
                      const spanSec = computeSessionSpanSeconds(s.checkin_at, s.checkout_at);
                      const grand = s.active_seconds + s.idle_seconds;
                      const focus = grand > 0 ? (s.active_seconds / grand) * 100 : 0;
                      const statusCls =
                        s.status === "checked_in"
                          ? "bg-[#D9FDD3] text-[#008069]"
                          : s.status === "on_break"
                          ? "bg-amber-100 text-amber-800"
                          : "bg-slate-100 text-slate-700";
                      return (
                        <tr key={s.id} className="border-b border-[#EDF1F5] hover:bg-[#F7F8FA]">
                          <td className="p-2.5">
                            <div className="font-bold text-[#111B21]">
                              {s.full_name}{" "}
                              <span className="text-[#667781] font-normal">@{s.username}</span>
                            </div>
                            {s.current_app && s.status !== "checked_out" && (
                              <div className="text-[11px] text-[#008069] truncate max-w-[180px]">
                                {s.current_web_app
                                  ? `${s.current_web_app} (${s.current_app})`
                                  : s.current_app}
                              </div>
                            )}
                          </td>
                          <td className="p-2.5 whitespace-nowrap text-[#54656F]">
                            {fmtDateOnly(s.checkin_at)}
                          </td>
                          <td className="p-2.5 font-mono-tabular font-semibold whitespace-nowrap">
                            {fmtTimeOnly(s.checkin_at)}
                          </td>
                          <td className="p-2.5 font-mono-tabular whitespace-nowrap">
                            {s.checkout_at ? (
                              fmtTimeOnly(s.checkout_at)
                            ) : (
                              <span className="text-[#008069] font-bold">In Progress</span>
                            )}
                          </td>
                          <td className="p-2.5 font-mono-tabular">{fmtDuration(spanSec)}</td>
                          <td className="p-2.5 font-mono-tabular font-bold text-[#008069]">
                            {fmtDuration(s.active_seconds)}
                          </td>
                          <td className="p-2.5 font-mono-tabular">{fmtDuration(s.idle_seconds)}</td>
                          <td className="p-2.5 font-mono-tabular">{fmtDuration(s.break_seconds)}</td>
                          <td className="p-2.5 font-mono-tabular font-semibold">
                            {focus.toFixed(1)}%
                          </td>
                          <td className="p-2.5 whitespace-nowrap">
                            <span className={`px-2 py-0.5 rounded-full font-bold capitalize ${statusCls}`}>
                              {s.status.replace("_", " ")}
                            </span>
                          </td>
                        </tr>
                      );
                    })}
                    {filteredSessions.length === 0 && (
                      <tr>
                        <td colSpan={10} className="p-6 text-center text-[#667781]">
                          No check-in/check-out sessions found for this timeframe and filter.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Most Used Apps + Web Apps */}
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              <div className="bg-white border border-[#E2E8EE] rounded-2xl p-5">
                <h2 className="text-sm font-bold mb-3">Most Used Apps (Ranked)</h2>
                <div className="space-y-2.5">
                  {(dashboard?.top_apps ?? []).slice(0, 8).map((a) => (
                    <div key={a.app_name} className="flex items-center justify-between text-xs border-b border-[#F0F2F5] pb-2">
                      <div>
                        <span className="inline-block px-2 py-0.5 rounded bg-[#E7F8F2] text-[#008069] font-bold mr-2">
                          #{a.rank}
                        </span>
                        <span className="font-bold">{a.app_name}</span>
                        <span className="text-[#667781] ml-1.5">({a.category})</span>
                      </div>
                      <div className="font-mono-tabular font-bold text-[#008069]">
                        {fmtDuration(a.total_seconds)}
                      </div>
                    </div>
                  ))}
                  {(dashboard?.top_apps ?? []).length === 0 && (
                    <p className="text-xs text-[#667781]">No app usage synced for this timeframe yet.</p>
                  )}
                </div>
              </div>

              <div className="bg-white border border-[#E2E8EE] rounded-2xl p-5">
                <h2 className="text-sm font-bold mb-3 flex items-center gap-2">
                  <Globe size={16} className="text-[#00A884]" /> Browser Web Apps (LinkedIn, GitHub, etc.)
                </h2>
                <div className="space-y-2.5">
                  {(dashboard?.web_apps ?? []).slice(0, 8).map((w) => (
                    <div key={w.web_app} className="flex items-center justify-between text-xs border-b border-[#F0F2F5] pb-2">
                      <div>
                        <span className="inline-block px-2 py-0.5 rounded bg-[#E7F8F2] text-[#008069] font-bold mr-2">
                          #{w.rank}
                        </span>
                        <span className="font-bold">{w.web_app}</span>
                        <span className="text-[#667781] ml-1.5">in {w.browser_name}</span>
                      </div>
                      <div className="font-mono-tabular font-bold text-[#008069]">
                        {fmtDuration(w.active_seconds)} active / {fmtDuration(w.idle_seconds)} idle
                      </div>
                    </div>
                  ))}
                  {(dashboard?.web_apps ?? []).length === 0 && (
                    <p className="text-xs text-[#667781]">No browser web app usage synced for this timeframe yet.</p>
                  )}
                </div>
              </div>
            </div>
          </div>
        )}

        {/* TAB 2: USERS & PASSWORDS */}
        {tab === "users" && (
          <div className="space-y-5">
            <form onSubmit={handleCreateUser} className="bg-white border border-[#E2E8EE] rounded-2xl p-5">
              <h2 className="text-sm font-bold flex items-center gap-2 mb-3">
                <UserPlus size={17} className="text-[#00A884]" /> Create User Account &amp; Share Credentials
              </h2>
              {createErr && (
                <div className="mb-3 p-2.5 rounded-lg bg-red-50 border border-red-200 text-red-700 text-xs font-semibold">
                  {createErr}
                </div>
              )}
              <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3.5">
                <div className="min-w-0">
                  <label className="block text-[11px] font-bold text-[#54656F] mb-1">Full Name</label>
                  <input
                    value={newFullName}
                    onChange={(e) => setNewFullName(e.target.value)}
                    placeholder="e.g. Sara Khan"
                    className="w-full h-10 px-3 rounded-lg border border-[#CBD5E1] text-sm focus:outline-none focus:border-[#00A884]"
                    required
                  />
                </div>
                <div className="min-w-0">
                  <label className="block text-[11px] font-bold text-[#54656F] mb-1">Username</label>
                  <input
                    value={newUsername}
                    onChange={(e) => setNewUsername(e.target.value)}
                    placeholder="e.g. sara_k"
                    className="w-full h-10 px-3 rounded-lg border border-[#CBD5E1] text-sm focus:outline-none focus:border-[#00A884]"
                    required
                  />
                </div>
                <div className="min-w-0">
                  <label className="block text-[11px] font-bold text-[#54656F] mb-1">Role / Team</label>
                  <input
                    value={newRole}
                    onChange={(e) => setNewRole(e.target.value)}
                    placeholder="e.g. Member"
                    className="w-full h-10 px-3 rounded-lg border border-[#CBD5E1] text-sm focus:outline-none focus:border-[#00A884]"
                  />
                </div>
                <div className="min-w-0">
                  <label className="block text-[11px] font-bold text-[#54656F] mb-1">Password</label>
                  <div className="flex items-stretch gap-2 min-w-0">
                    <input
                      value={newPassword}
                      onChange={(e) => setNewPassword(e.target.value)}
                      placeholder="Min 6 chars"
                      className="flex-1 min-w-0 h-10 px-3 rounded-lg border border-[#CBD5E1] text-sm focus:outline-none focus:border-[#00A884]"
                      required
                    />
                    <button
                      type="button"
                      onClick={generatePassword}
                      className="h-10 px-3.5 rounded-lg bg-[#F7F8FA] border border-[#CBD5E1] text-xs font-bold text-[#008069] hover:border-[#00A884] hover:bg-[#E7F8F2] cursor-pointer shrink-0 transition"
                    >
                      Gen
                    </button>
                  </div>
                </div>
              </div>
              <div className="mt-4 flex flex-wrap items-center gap-3">
                <button
                  type="submit"
                  className="inline-flex items-center gap-1.5 h-10 px-4 rounded-lg bg-[#00A884] hover:bg-[#008F72] text-white text-xs font-bold cursor-pointer"
                >
                  <Plus size={15} /> Create User
                </button>
                {createdCreds && (
                  <button
                    type="button"
                    onClick={() => copyCredentials(createdCreds)}
                    className="inline-flex items-center gap-1.5 h-10 px-4 rounded-lg bg-[#E7F8F2] text-[#008069] border border-[#BCEAD5] text-xs font-bold cursor-pointer"
                  >
                    <Copy size={14} />
                    {copiedId === createdCreds.id ? "Copied Credentials!" : `Copy Credentials for @${createdCreds.username}`}
                  </button>
                )}
              </div>
            </form>

            <div className="bg-white border border-[#E2E8EE] rounded-2xl p-5">
              <h2 className="text-sm font-bold mb-3">Registered Users &amp; Recoverable Passwords</h2>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="bg-[#008069] text-white">
                      <th className="p-2.5 rounded-tl-lg">Full Name</th>
                      <th className="p-2.5">Username</th>
                      <th className="p-2.5">Role</th>
                      <th className="p-2.5">Password (Admin View)</th>
                      <th className="p-2.5">Status</th>
                      <th className="p-2.5 rounded-tr-lg">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {users.map((u) => {
                      const shown = Boolean(revealedIds[u.id]);
                      return (
                        <tr key={u.id} className="border-b border-[#EDF1F5] hover:bg-[#F7F8FA]">
                          <td className="p-2.5 font-bold">{u.full_name}</td>
                          <td className="p-2.5 font-mono-tabular">@{u.username}</td>
                          <td className="p-2.5">{u.role}</td>
                          <td className="p-2.5">
                            <div className="flex items-center gap-2">
                              <span className="font-mono-tabular bg-[#F0F2F5] px-2 py-0.5 rounded">
                                {shown ? u.password || "(unavailable)" : "••••••••"}
                              </span>
                              <button
                                onClick={() =>
                                  setRevealedIds((prev) => ({ ...prev, [u.id]: !prev[u.id] }))
                                }
                                className="text-[#008069] cursor-pointer"
                                title={shown ? "Hide password" : "Show password"}
                              >
                                {shown ? <EyeOff size={15} /> : <Eye size={15} />}
                              </button>
                            </div>
                          </td>
                          <td className="p-2.5">
                            <button
                              onClick={() => handleToggleActive(u)}
                              className={`px-2 py-0.5 rounded-full font-bold cursor-pointer ${
                                u.is_active ? "bg-[#D9FDD3] text-[#008069]" : "bg-red-100 text-red-700"
                              }`}
                            >
                              {u.is_active ? "Active" : "Disabled"}
                            </button>
                          </td>
                          <td className="p-2.5 flex items-center gap-2">
                            <button
                              onClick={() => copyCredentials(u)}
                              className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-[#E7F8F2] text-[#008069] font-bold cursor-pointer"
                            >
                              {copiedId === u.id ? <Check size={13} /> : <Copy size={13} />}
                              {copiedId === u.id ? "Copied" : "Copy"}
                            </button>
                            <button
                              onClick={() => handleResetUserPassword(u)}
                              className="px-2.5 py-1 rounded border border-[#CBD5E1] font-semibold cursor-pointer"
                            >
                              Reset PW
                            </button>
                            <button
                              onClick={() => handleDeleteUser(u)}
                              className="p-1 text-red-600 hover:bg-red-50 rounded cursor-pointer"
                              title="Delete user"
                            >
                              <Trash2 size={14} />
                            </button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )}

        {/* TAB 3: SCREENSHOTS VAULT */}
        {tab === "screenshots" && (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {(dashboard?.screenshots ?? []).map((s) => (
              <div key={s.id} className="bg-white border border-[#E2E8EE] rounded-2xl p-3.5 space-y-2">
                <img
                  src={`data:image/jpeg;base64,${s.image_base64}`}
                  alt={s.app_name}
                  onClick={() => setPreviewShot(s)}
                  className="w-full h-44 object-cover rounded-xl bg-slate-100 cursor-pointer"
                />
                <div className="flex items-center justify-between text-xs">
                  <span className="font-bold">{s.full_name} (@{s.username})</span>
                  <span className="px-2 py-0.5 rounded bg-[#E7F8F2] text-[#008069] font-bold">
                    {s.app_name}
                  </span>
                </div>
                <div className="text-[11px] text-[#667781] truncate">
                  {new Date(s.captured_at).toLocaleString()} • {s.window_title}
                </div>
              </div>
            ))}
            {(dashboard?.screenshots ?? []).length === 0 && (
              <div className="col-span-full bg-white border border-[#E2E8EE] rounded-2xl p-10 text-center text-sm text-[#667781]">
                No screenshots synced for this selection yet.
              </div>
            )}
          </div>
        )}

        {/* TAB 4: GLOBAL TRACKING & SCREENSHOT POLICY */}
        {tab === "policy" && (
          <form onSubmit={handleSavePolicy} className="bg-white border border-[#E2E8EE] rounded-2xl p-6 max-w-3xl space-y-4">
            <h2 className="text-base font-bold">Desktop Tracking &amp; Random Screenshot Policy</h2>
            <p className="text-xs text-[#54656F]">
              These rules are synced automatically to every desktop app. Users cannot modify these settings locally.
            </p>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
              <div>
                <label className="block font-bold mb-1">Poll Interval (seconds)</label>
                <input
                  type="number"
                  min={1}
                  max={30}
                  value={policy.poll_interval_seconds}
                  onChange={(e) => setPolicy({ ...policy, poll_interval_seconds: Number(e.target.value) })}
                  className="w-full px-3 py-2 rounded-lg border border-[#CBD5E1]"
                />
              </div>
              <div>
                <label className="block font-bold mb-1">Idle Threshold (seconds)</label>
                <input
                  type="number"
                  min={15}
                  max={3600}
                  value={policy.idle_threshold_seconds}
                  onChange={(e) => setPolicy({ ...policy, idle_threshold_seconds: Number(e.target.value) })}
                  className="w-full px-3 py-2 rounded-lg border border-[#CBD5E1]"
                />
              </div>
              <div>
                <label className="block font-bold mb-1">Auto-Lock Timeout (min, 0=off)</label>
                <input
                  type="number"
                  min={0}
                  max={120}
                  value={policy.auto_lock_minutes}
                  onChange={(e) => setPolicy({ ...policy, auto_lock_minutes: Number(e.target.value) })}
                  className="w-full px-3 py-2 rounded-lg border border-[#CBD5E1]"
                />
              </div>
            </div>

            <div className="pt-2 border-t border-[#EDF1F5] space-y-3">
              <label className="flex items-center gap-2 text-sm font-bold cursor-pointer">
                <input
                  type="checkbox"
                  checked={policy.screenshots_enabled}
                  onChange={(e) => setPolicy({ ...policy, screenshots_enabled: e.target.checked })}
                />
                Enable Random Complete-Screen Screenshots (while Checked In &amp; Active)
              </label>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
                <div>
                  <label className="block font-bold mb-1">Random Min Interval (minutes)</label>
                  <input
                    type="number"
                    min={1}
                    max={60}
                    value={policy.screenshot_min_minutes}
                    onChange={(e) => setPolicy({ ...policy, screenshot_min_minutes: Number(e.target.value) })}
                    className="w-full px-3 py-2 rounded-lg border border-[#CBD5E1]"
                  />
                </div>
                <div>
                  <label className="block font-bold mb-1">Random Max Interval (minutes)</label>
                  <input
                    type="number"
                    min={1}
                    max={120}
                    value={policy.screenshot_max_minutes}
                    onChange={(e) => setPolicy({ ...policy, screenshot_max_minutes: Number(e.target.value) })}
                    className="w-full px-3 py-2 rounded-lg border border-[#CBD5E1]"
                  />
                </div>
              </div>
            </div>

            <div className="text-xs">
              <label className="block font-bold mb-1">Excluded Apps (comma-separated)</label>
              <input
                value={excludedText}
                onChange={(e) => setExcludedText(e.target.value)}
                placeholder="e.g. KeePassXC, 1Password"
                className="w-full px-3 py-2 rounded-lg border border-[#CBD5E1]"
              />
            </div>

            <div className="text-xs">
              <label className="block font-bold mb-1">Desktop App (.exe) Download Link</label>
              <input
                value={policy.desktop_download_url}
                onChange={(e) => setPolicy({ ...policy, desktop_download_url: e.target.value })}
                placeholder="https://github.com/.../PulseTracker-Setup-1.0.0.exe"
                className="w-full px-3 py-2 rounded-lg border border-[#CBD5E1]"
              />
            </div>

            <div className="flex items-center gap-3 pt-2">
              <button
                type="submit"
                className="px-5 py-2.5 rounded-lg bg-[#00A884] hover:bg-[#008F72] text-white text-xs font-bold cursor-pointer"
              >
                Save &amp; Broadcast Policy
              </button>
              {policyMsg && <span className="text-xs font-bold text-[#008069]">{policyMsg}</span>}
            </div>
          </form>
        )}

        {/* Screenshot Lightbox */}
        {previewShot && (
          <div
            onClick={() => setPreviewShot(null)}
            className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-6"
          >
            <div
              onClick={(e) => e.stopPropagation()}
              className="bg-white rounded-2xl max-w-4xl w-full p-4 space-y-3"
            >
              <div className="flex items-center justify-between text-xs font-bold">
                <span>
                  {previewShot.full_name} (@{previewShot.username}) • {previewShot.app_name} •{" "}
                  {new Date(previewShot.captured_at).toLocaleString()}
                </span>
                <button
                  onClick={() => setPreviewShot(null)}
                  className="px-3 py-1 rounded bg-[#E7F8F2] text-[#008069] cursor-pointer"
                >
                  Close
                </button>
              </div>
              <img
                src={`data:image/jpeg;base64,${previewShot.image_base64}`}
                alt={previewShot.app_name}
                className="w-full max-h-[75vh] object-contain rounded-xl bg-[#111B21]"
              />
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
