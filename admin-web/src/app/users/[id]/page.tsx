"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import {
  Activity,
  ArrowLeft,
  Calendar,
  Camera,
  Clock,
  Coffee,
  Download,
  Globe,
  Monitor,
  PauseCircle,
  RefreshCw,
  ShieldCheck,
  X,
} from "lucide-react";
import {
  buildTimelineBuckets,
  computeSessionSpanSeconds,
  fmtDateOnly,
  fmtDateTime,
  fmtDuration,
  fmtTimeOnly,
  getLocalTimeframeBounds,
  type HourlyRow,
  type Timeframe,
} from "@/lib/timeframes";

interface UserDetailsResponse {
  timeframe: Timeframe;
  user: {
    id: number;
    full_name: string;
    username: string;
    role: string;
    is_active: boolean;
    is_online: boolean;
    live_status: string;
    current_app: string;
    current_window: string;
    current_web_app: string;
    last_login_at: string | null;
    last_seen_at: string | null;
  };
  totals: {
    active_seconds: number;
    idle_seconds: number;
    break_seconds: number;
    total_shift_seconds: number;
    focus_score: number;
    sessions_count: number;
    breaks_count: number;
    screenshots_count: number;
    first_checkin_at: string | null;
    last_checkout_at: string | null;
    has_active_shift: boolean;
  };
  sessions: Array<{
    id: number;
    client_session_id: number;
    status: string;
    checkin_at: string;
    checkout_at: string | null;
    active_seconds: number;
    idle_seconds: number;
    break_seconds: number;
    current_app: string;
    current_window: string;
    current_web_app: string;
    is_idle: boolean;
  }>;
  breaks: Array<{
    id: number;
    client_break_id: number;
    client_session_id: number;
    started_at: string;
    ended_at: string | null;
    duration_seconds: number;
    reason: string;
  }>;
  hourly_activity: HourlyRow[];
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
    captured_at: string;
    app_name: string;
    window_title: string;
    is_idle: boolean;
    width: number;
    height: number;
    image_base64: string;
  }>;
}

export default function UserDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const userId = params?.id ?? "";

  const [timeframe, setTimeframe] = useState<Timeframe>("daily");
  const [data, setData] = useState<UserDetailsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [previewShot, setPreviewShot] = useState<UserDetailsResponse["screenshots"][0] | null>(null);
  const [showEmptySlots, setShowEmptySlots] = useState(false);

  const bounds = useMemo(() => getLocalTimeframeBounds(timeframe), [timeframe]);

  const loadDetails = useCallback(async () => {
    if (!userId) return;
    setError("");
    try {
      const q = new URLSearchParams({
        timeframe,
        startAt: bounds.startAt,
        endAt: bounds.endAt,
        startDate: bounds.startDate,
        endDate: bounds.endDate,
      });
      const res = await fetch(`/api/admin/users/${userId}/details?${q.toString()}`);
      if (res.status === 401) {
        router.push("/");
        return;
      }
      const json = await res.json();
      if (!res.ok) {
        setError(json.error || "Unable to load employee details.");
      } else {
        setData(json);
      }
    } catch {
      setError("Network error loading employee details.");
    } finally {
      setLoading(false);
    }
  }, [userId, timeframe, bounds, router]);

  useEffect(() => {
    setLoading(true);
    loadDetails();
  }, [loadDetails]);

  useEffect(() => {
    const es = new EventSource("/api/realtime/stream");
    es.addEventListener("pulse", (ev) => {
      try {
        const parsed = JSON.parse((ev as MessageEvent).data);
        if (!parsed?.user_id || String(parsed.user_id) === String(userId)) {
          loadDetails();
        }
      } catch {
        loadDetails();
      }
    });
    return () => es.close();
  }, [userId, loadDetails]);

  const timelineBuckets = useMemo(
    () => buildTimelineBuckets(timeframe, data?.hourly_activity ?? []),
    [timeframe, data?.hourly_activity]
  );

  const maxBucketSec = useMemo(() => {
    let m = 60;
    for (const b of timelineBuckets) {
      const total = b.active_seconds + b.idle_seconds + b.break_seconds;
      if (total > m) m = total;
    }
    return m;
  }, [timelineBuckets]);

  const visibleTimelineRows = useMemo(() => {
    if (showEmptySlots) return timelineBuckets;
    return timelineBuckets.filter(
      (b) => b.active_seconds > 0 || b.idle_seconds > 0 || b.break_seconds > 0
    );
  }, [timelineBuckets, showEmptySlots]);

  const totalAppTime = useMemo(
    () => (data?.top_apps ?? []).reduce((acc, a) => acc + a.total_seconds, 0),
    [data?.top_apps]
  );

  const exportUserCsv = () => {
    if (!data) return;
    const esc = (v: string) => `"${String(v).replaceAll('"', '""')}"`;
    const lines: string[] = [];
    lines.push(
      ["Section", "Date / Label", "Start / Check-In", "End / Check-Out", "Active", "Idle", "Break", "Details"]
        .map(esc)
        .join(",")
    );
    for (const s of data.sessions) {
      lines.push(
        [
          "Shift",
          fmtDateOnly(s.checkin_at),
          fmtDateTime(s.checkin_at),
          s.checkout_at ? fmtDateTime(s.checkout_at) : "In Progress",
          fmtDuration(s.active_seconds),
          fmtDuration(s.idle_seconds),
          fmtDuration(s.break_seconds),
          s.status,
        ]
          .map(esc)
          .join(",")
      );
    }
    for (const b of data.breaks) {
      lines.push(
        [
          "Break",
          fmtDateOnly(b.started_at),
          fmtDateTime(b.started_at),
          b.ended_at ? fmtDateTime(b.ended_at) : "Ongoing",
          "0s",
          "0s",
          fmtDuration(b.duration_seconds),
          b.reason || "Break",
        ]
          .map(esc)
          .join(",")
      );
    }
    for (const t of visibleTimelineRows) {
      lines.push(
        [
          "Time Slot",
          t.label,
          "",
          "",
          fmtDuration(t.active_seconds),
          fmtDuration(t.idle_seconds),
          fmtDuration(t.break_seconds),
          bounds.label,
        ]
          .map(esc)
          .join(",")
      );
    }
    const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${data.user.username}-${timeframe}-report.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  if (loading && !data) {
    return (
      <div className="min-h-screen bg-[#F0F2F5] flex items-center justify-center text-sm font-semibold text-[#54656F]">
        Loading employee activity profile...
      </div>
    );
  }

  if (error && !data) {
    return (
      <div className="min-h-screen bg-[#F0F2F5] flex flex-col items-center justify-center p-6 gap-4">
        <div className="bg-white border border-[#E2E8EE] rounded-2xl p-6 max-w-md w-full text-center space-y-3">
          <p className="text-sm font-bold text-red-600">{error}</p>
          <Link
            href="/"
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[#00A884] text-white text-xs font-bold"
          >
            <ArrowLeft size={14} /> Back to Admin Dashboard
          </Link>
        </div>
      </div>
    );
  }

  const u = data!.user;
  const totals = data!.totals;

  return (
    <div className="min-h-screen bg-[#F0F2F5] text-[#111B21]">
      {/* Sticky Top Header */}
      <header className="sticky top-0 z-30 bg-white border-b border-[#E2E8EE] px-4 sm:px-6 py-3.5">
        <div className="max-w-7xl mx-auto flex flex-col lg:flex-row lg:items-center justify-between gap-3">
          <div className="flex items-start sm:items-center gap-3 min-w-0">
            <Link
              href="/"
              className="h-9 px-3 rounded-lg border border-[#CBD5E1] bg-[#F7F8FA] hover:border-[#00A884] hover:bg-[#E7F8F2] text-xs font-bold text-[#111B21] inline-flex items-center gap-1.5 shrink-0"
            >
              <ArrowLeft size={15} /> Back
            </Link>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="text-base sm:text-lg font-extrabold text-[#111B21] truncate">
                  {u.full_name}
                </h1>
                <span className="text-xs font-mono-tabular text-[#667781]">@{u.username}</span>
                <span className="px-2 py-0.5 rounded-full bg-[#E7F8F2] text-[#008069] text-[11px] font-bold">
                  {u.role}
                </span>
                <span
                  className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-bold ${
                    u.is_online ? "bg-[#D9FDD3] text-[#008069]" : "bg-slate-100 text-slate-600"
                  }`}
                >
                  <span
                    className={`w-1.5 h-1.5 rounded-full ${
                      u.is_online ? "bg-[#25D366]" : "bg-slate-400"
                    }`}
                  />
                  {u.is_online ? "Online" : "Offline"}
                </span>
                <span className="px-2 py-0.5 rounded-full bg-[#F7F8FA] border border-[#E2E8EE] text-[11px] font-bold capitalize">
                  {u.live_status.replace("_", " ")}
                </span>
              </div>
              <div className="flex flex-wrap items-center gap-2 mt-1 text-[11px] text-[#54656F] font-medium">
                <span className="inline-flex items-center gap-1 text-[#008069] font-semibold">
                  <Calendar size={12} /> <span className="capitalize">{timeframe}</span>: {bounds.label}
                </span>
                {u.current_app && (
                  <>
                    <span>•</span>
                    <span className="truncate max-w-md">
                      Current:{" "}
                      <strong className="text-[#111B21]">
                        {u.current_web_app
                          ? `${u.current_web_app} (${u.current_app})`
                          : u.current_app}
                      </strong>
                      {u.current_window ? ` — ${u.current_window}` : ""}
                    </span>
                  </>
                )}
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="flex bg-[#F7F8FA] border border-[#E2E8EE] rounded-lg p-0.5">
              {(["daily", "weekly", "monthly", "yearly"] as const).map((tf) => (
                <button
                  key={tf}
                  onClick={() => setTimeframe(tf)}
                  className={`px-3 py-1.5 rounded-md text-xs font-bold capitalize cursor-pointer ${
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
              onClick={exportUserCsv}
              className="h-9 px-3 rounded-lg bg-[#E7F8F2] border border-[#BCEAD5] text-[#008069] text-xs font-bold inline-flex items-center gap-1.5 cursor-pointer hover:bg-[#D9FDD3]"
            >
              <Download size={14} /> Export CSV
            </button>
            <button
              onClick={loadDetails}
              className="h-9 w-9 flex items-center justify-center rounded-lg bg-white border border-[#CBD5E1] hover:border-[#00A884] cursor-pointer"
              title="Refresh details"
            >
              <RefreshCw size={15} className="text-[#008069]" />
            </button>
          </div>
        </div>
      </header>

      <main className="max-w-7xl mx-auto p-4 sm:p-6 space-y-5">
        {/* KPI Row */}
        <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
          <div className="bg-white border border-[#E2E8EE] rounded-2xl p-4">
            <div className="text-xs font-semibold text-[#54656F] flex items-center gap-1.5">
              <Activity size={14} className="text-[#00A884]" /> Active Time
            </div>
            <div className="font-mono-tabular text-2xl font-bold text-[#008069] mt-1">
              {fmtDuration(totals.active_seconds)}
            </div>
            <div className="text-[11px] text-[#667781] mt-1">
              Across {totals.sessions_count} shift(s)
            </div>
          </div>

          <div className="bg-white border border-[#E2E8EE] rounded-2xl p-4">
            <div className="text-xs font-semibold text-[#54656F] flex items-center gap-1.5">
              <PauseCircle size={14} className="text-slate-500" /> Idle Time
            </div>
            <div className="font-mono-tabular text-2xl font-bold text-[#111B21] mt-1">
              {fmtDuration(totals.idle_seconds)}
            </div>
            <div className="text-[11px] text-[#667781] mt-1">Away / inactive duration</div>
          </div>

          <div className="bg-white border border-[#E2E8EE] rounded-2xl p-4">
            <div className="text-xs font-semibold text-[#54656F] flex items-center gap-1.5">
              <Coffee size={14} className="text-amber-600" /> Break Time
            </div>
            <div className="font-mono-tabular text-2xl font-bold text-amber-700 mt-1">
              {fmtDuration(totals.break_seconds)}
            </div>
            <div className="text-[11px] text-[#667781] mt-1">
              {totals.breaks_count} logged break(s)
            </div>
          </div>

          <div className="bg-white border border-[#E2E8EE] rounded-2xl p-4">
            <div className="text-xs font-semibold text-[#54656F] flex items-center gap-1.5">
              <ShieldCheck size={14} className="text-[#008069]" /> Focus &amp; Shots
            </div>
            <div className="font-mono-tabular text-2xl font-bold text-[#111B21] mt-1">
              {totals.focus_score.toFixed(1)}%
            </div>
            <div className="text-[11px] text-[#667781] mt-1">
              {totals.screenshots_count} screenshot(s)
            </div>
          </div>

          <div className="bg-white border border-[#E2E8EE] rounded-2xl p-4">
            <div className="text-xs font-semibold text-[#54656F] flex items-center gap-1.5">
              <Clock size={14} className="text-[#00A884]" /> Check-In / Out Window
            </div>
            <div className="text-xs font-mono-tabular font-bold text-[#111B21] mt-1.5">
              In: {timeframe === "daily" ? fmtTimeOnly(totals.first_checkin_at) : fmtDateTime(totals.first_checkin_at)}
            </div>
            <div className="text-xs font-mono-tabular font-semibold text-[#54656F] mt-0.5">
              Out:{" "}
              {totals.has_active_shift ? (
                <span className="text-[#008069] font-bold">Active Now</span>
              ) : timeframe === "daily" ? (
                fmtTimeOnly(totals.last_checkout_at)
              ) : (
                fmtDateTime(totals.last_checkout_at)
              )}
            </div>
          </div>
        </section>

        {/* How Much Time On Which Time (Hourly / Daily / Monthly Timeline) */}
        <section className="bg-white border border-[#E2E8EE] rounded-2xl p-5 space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-bold text-[#111B21] flex items-center gap-2">
                <Clock size={16} className="text-[#00A884]" />
                Activity Time Distribution ({timeframe === "daily" ? "Hour by Hour" : timeframe === "yearly" ? "Month by Month" : "Day by Day"})
              </h2>
              <p className="text-[11px] text-[#667781] mt-0.5">
                Shows exactly how much Active, Idle, and Break time occurred during each time window.
              </p>
            </div>
            <div className="flex items-center gap-3 text-[11px] font-semibold">
              <span className="inline-flex items-center gap-1">
                <span className="w-2.5 h-2.5 rounded-sm bg-[#00A884]" /> Active
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="w-2.5 h-2.5 rounded-sm bg-slate-400" /> Idle
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="w-2.5 h-2.5 rounded-sm bg-amber-500" /> Break
              </span>
              <label className="inline-flex items-center gap-1.5 ml-2 cursor-pointer text-[#54656F]">
                <input
                  type="checkbox"
                  checked={showEmptySlots}
                  onChange={(e) => setShowEmptySlots(e.target.checked)}
                />
                Show empty slots
              </label>
            </div>
          </div>

          {/* Stacked Bar Chart */}
          <div className="overflow-x-auto pb-2">
            <div className="min-w-[560px] h-40 flex items-end gap-1.5 px-2 pt-4 border-b border-[#E2E8EE]">
              {timelineBuckets.map((b) => {
                const aH = Math.round((b.active_seconds / maxBucketSec) * 124);
                const iH = Math.round((b.idle_seconds / maxBucketSec) * 124);
                const brH = Math.round((b.break_seconds / maxBucketSec) * 124);
                const total = b.active_seconds + b.idle_seconds + b.break_seconds;
                return (
                  <div
                    key={b.key}
                    className="flex-1 min-w-[16px] flex flex-col items-center group relative"
                    title={`${b.label}: Active ${fmtDuration(b.active_seconds)}, Idle ${fmtDuration(b.idle_seconds)}, Break ${fmtDuration(b.break_seconds)}`}
                  >
                    <div className="w-full max-w-[26px] flex flex-col-reverse rounded-t overflow-hidden bg-[#F7F8FA]">
                      {aH > 0 && <div style={{ height: `${aH}px` }} className="bg-[#00A884] w-full" />}
                      {iH > 0 && <div style={{ height: `${iH}px` }} className="bg-slate-400 w-full" />}
                      {brH > 0 && <div style={{ height: `${brH}px` }} className="bg-amber-500 w-full" />}
                      {total === 0 && <div className="h-[2px] bg-[#E2E8EE] w-full" />}
                    </div>
                  </div>
                );
              })}
            </div>
            <div className="min-w-[560px] flex gap-1.5 px-2 pt-1.5">
              {timelineBuckets.map((b, idx) => {
                const showLabel =
                  timelineBuckets.length <= 12 ||
                  idx % (timelineBuckets.length > 24 ? 3 : 2) === 0;
                return (
                  <div
                    key={b.key}
                    className="flex-1 min-w-[16px] text-center text-[10px] font-mono-tabular text-[#667781] truncate"
                  >
                    {showLabel ? b.label : ""}
                  </div>
                );
              })}
            </div>
          </div>

          {/* Exact Slot Breakdown Table */}
          {visibleTimelineRows.length > 0 ? (
            <div className="overflow-x-auto max-h-64 overflow-y-auto border border-[#EDF1F5] rounded-xl">
              <table className="w-full text-left text-xs">
                <thead className="sticky top-0 bg-[#F7F8FA] text-[#54656F] border-b border-[#E2E8EE]">
                  <tr>
                    <th className="p-2.5">Time Window</th>
                    <th className="p-2.5">Active Time</th>
                    <th className="p-2.5">Idle Time</th>
                    <th className="p-2.5">Break Time</th>
                    <th className="p-2.5">Total Logged</th>
                  </tr>
                </thead>
                <tbody>
                  {visibleTimelineRows.map((b) => {
                    const tot = b.active_seconds + b.idle_seconds + b.break_seconds;
                    return (
                      <tr key={b.key} className="border-b border-[#F0F2F5] hover:bg-[#F7F8FA]">
                        <td className="p-2.5 font-mono-tabular font-bold">{b.label}</td>
                        <td className="p-2.5 font-mono-tabular font-semibold text-[#008069]">
                          {fmtDuration(b.active_seconds)}
                        </td>
                        <td className="p-2.5 font-mono-tabular">{fmtDuration(b.idle_seconds)}</td>
                        <td className="p-2.5 font-mono-tabular text-amber-700">
                          {fmtDuration(b.break_seconds)}
                        </td>
                        <td className="p-2.5 font-mono-tabular font-bold">{fmtDuration(tot)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="text-xs text-[#667781]">
              No hourly/period activity buckets synced yet for this timeframe.
            </p>
          )}
        </section>

        {/* Check-In / Check-Out Shifts & Break Intervals (From -> To) */}
        <section className="grid grid-cols-1 xl:grid-cols-2 gap-5">
          {/* Shifts */}
          <div className="bg-white border border-[#E2E8EE] rounded-2xl p-5">
            <h2 className="text-sm font-bold text-[#111B21] mb-3 flex items-center gap-2">
              <Clock size={16} className="text-[#00A884]" /> Check-In &amp; Check-Out History ({data!.sessions.length})
            </h2>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="bg-[#008069] text-white">
                    <th className="p-2.5 rounded-tl-lg">Date</th>
                    <th className="p-2.5">Check-In</th>
                    <th className="p-2.5">Check-Out</th>
                    <th className="p-2.5">Active</th>
                    <th className="p-2.5">Idle</th>
                    <th className="p-2.5">Break</th>
                    <th className="p-2.5 rounded-tr-lg">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {data!.sessions.map((s) => {
                    const span = computeSessionSpanSeconds(s.checkin_at, s.checkout_at);
                    const statusCls =
                      s.status === "checked_in"
                        ? "bg-[#D9FDD3] text-[#008069]"
                        : s.status === "on_break"
                        ? "bg-amber-100 text-amber-800"
                        : "bg-slate-100 text-slate-700";
                    return (
                      <tr key={s.id} className="border-b border-[#EDF1F5] hover:bg-[#F7F8FA]">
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
                            <span className="text-[#008069] font-bold">In Progress ({fmtDuration(span)})</span>
                          )}
                        </td>
                        <td className="p-2.5 font-mono-tabular font-bold text-[#008069]">
                          {fmtDuration(s.active_seconds)}
                        </td>
                        <td className="p-2.5 font-mono-tabular">{fmtDuration(s.idle_seconds)}</td>
                        <td className="p-2.5 font-mono-tabular text-amber-700">
                          {fmtDuration(s.break_seconds)}
                        </td>
                        <td className="p-2.5 whitespace-nowrap">
                          <span className={`px-2 py-0.5 rounded-full font-bold capitalize ${statusCls}`}>
                            {s.status.replace("_", " ")}
                          </span>
                        </td>
                      </tr>
                    );
                  })}
                  {data!.sessions.length === 0 && (
                    <tr>
                      <td colSpan={7} className="p-6 text-center text-[#667781]">
                        No check-in/check-out sessions recorded for this timeframe.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>

          {/* Breaks (From -> To) */}
          <div className="bg-white border border-[#E2E8EE] rounded-2xl p-5">
            <h2 className="text-sm font-bold text-[#111B21] mb-3 flex items-center gap-2">
              <Coffee size={16} className="text-amber-600" /> Break Intervals (From → To) ({data!.breaks.length})
            </h2>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="bg-[#008069] text-white">
                    <th className="p-2.5 rounded-tl-lg">Date</th>
                    <th className="p-2.5">From</th>
                    <th className="p-2.5">To</th>
                    <th className="p-2.5">Duration</th>
                    <th className="p-2.5 rounded-tr-lg">Reason</th>
                  </tr>
                </thead>
                <tbody>
                  {data!.breaks.map((b) => {
                    const dur = b.ended_at
                      ? b.duration_seconds
                      : computeSessionSpanSeconds(b.started_at, null);
                    return (
                      <tr key={b.id} className="border-b border-[#EDF1F5] hover:bg-[#F7F8FA]">
                        <td className="p-2.5 whitespace-nowrap text-[#54656F]">
                          {fmtDateOnly(b.started_at)}
                        </td>
                        <td className="p-2.5 font-mono-tabular font-semibold whitespace-nowrap">
                          {fmtTimeOnly(b.started_at)}
                        </td>
                        <td className="p-2.5 font-mono-tabular whitespace-nowrap">
                          {b.ended_at ? (
                            fmtTimeOnly(b.ended_at)
                          ) : (
                            <span className="px-2 py-0.5 rounded-full bg-amber-100 text-amber-800 font-bold">
                              On Break Now
                            </span>
                          )}
                        </td>
                        <td className="p-2.5 font-mono-tabular font-bold text-amber-700">
                          {fmtDuration(dur)}
                        </td>
                        <td className="p-2.5">{b.reason || "Break"}</td>
                      </tr>
                    );
                  })}
                  {data!.breaks.length === 0 && (
                    <tr>
                      <td colSpan={5} className="p-6 text-center text-[#667781]">
                        No break intervals recorded for this timeframe.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </section>

        {/* Most Used Apps & Browser Web Apps */}
        <section className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          <div className="bg-white border border-[#E2E8EE] rounded-2xl p-5">
            <h2 className="text-sm font-bold mb-3 flex items-center gap-2">
              <Monitor size={16} className="text-[#00A884]" /> Most Used Apps (Ranked)
            </h2>
            <div className="space-y-3">
              {data!.top_apps.map((a) => {
                const pct = totalAppTime > 0 ? Math.min(100, (a.total_seconds / totalAppTime) * 100) : 0;
                return (
                  <div key={a.app_name} className="space-y-1 border-b border-[#F0F2F5] pb-2.5">
                    <div className="flex items-center justify-between text-xs">
                      <div className="min-w-0 truncate">
                        <span className="inline-block px-2 py-0.5 rounded bg-[#E7F8F2] text-[#008069] font-bold mr-2">
                          #{a.rank}
                        </span>
                        <span className="font-bold">{a.app_name}</span>
                        <span className="text-[#667781] ml-1.5">({a.category})</span>
                      </div>
                      <div className="font-mono-tabular font-bold text-[#008069] shrink-0 ml-2">
                        {fmtDuration(a.total_seconds)}
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      <div className="flex-1 h-1.5 rounded-full bg-[#F0F2F5] overflow-hidden">
                        <div className="h-full bg-[#00A884] rounded-full" style={{ width: `${pct}%` }} />
                      </div>
                      <span className="text-[10px] font-mono-tabular text-[#667781]">
                        Active {fmtDuration(a.active_seconds)} • Idle {fmtDuration(a.idle_seconds)}
                      </span>
                    </div>
                  </div>
                );
              })}
              {data!.top_apps.length === 0 && (
                <p className="text-xs text-[#667781]">No app usage synced for this timeframe yet.</p>
              )}
            </div>
          </div>

          <div className="bg-white border border-[#E2E8EE] rounded-2xl p-5">
            <h2 className="text-sm font-bold mb-3 flex items-center gap-2">
              <Globe size={16} className="text-[#00A884]" /> Browser Web Apps
            </h2>
            <div className="space-y-2.5">
              {data!.web_apps.map((w) => (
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
              {data!.web_apps.length === 0 && (
                <p className="text-xs text-[#667781]">No browser web app usage synced for this timeframe yet.</p>
              )}
            </div>
          </div>
        </section>

        {/* Screenshots Vault */}
        <section className="bg-white border border-[#E2E8EE] rounded-2xl p-5">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-sm font-bold flex items-center gap-2">
              <Camera size={16} className="text-[#00A884]" /> Captured Screenshots ({totals.screenshots_count})
            </h2>
            <span className="text-[11px] text-[#667781]">
              Automatic random captures every 1–10 minutes while Checked In
            </span>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4">
            {data!.screenshots.map((s) => (
              <div
                key={s.id}
                className="border border-[#E2E8EE] rounded-xl p-3 space-y-2 hover:border-[#00A884] transition"
              >
                <img
                  src={`data:image/jpeg;base64,${s.image_base64}`}
                  alt={s.app_name || "Screenshot"}
                  onClick={() => setPreviewShot(s)}
                  className="w-full h-36 object-cover rounded-lg bg-slate-100 cursor-pointer"
                />
                <div className="flex items-center justify-between gap-2 text-xs">
                  <span className="font-mono-tabular font-bold text-[#111B21]">
                    {fmtDateTime(s.captured_at)}
                  </span>
                  <span className="px-2 py-0.5 rounded bg-[#E7F8F2] text-[#008069] font-bold truncate max-w-[120px]">
                    {s.app_name || "Screen"}
                  </span>
                </div>
                <div className="text-[11px] text-[#667781] truncate">
                  {s.window_title || "Active Desktop"}
                </div>
              </div>
            ))}
            {data!.screenshots.length === 0 && (
              <div className="col-span-full py-8 text-center text-xs text-[#667781]">
                No screenshots synced for this timeframe yet.
              </div>
            )}
          </div>
        </section>
      </main>

      {/* Lightbox Modal */}
      {previewShot && (
        <div
          onClick={() => setPreviewShot(null)}
          className="fixed inset-0 z-50 bg-black/65 flex items-center justify-center p-4 sm:p-6"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="bg-white rounded-2xl max-w-5xl w-full p-4 space-y-3"
          >
            <div className="flex items-center justify-between gap-3 text-xs font-bold">
              <span className="truncate">
                {u.full_name} (@{u.username}) • {previewShot.app_name} •{" "}
                {fmtDateTime(previewShot.captured_at)}
              </span>
              <button
                onClick={() => setPreviewShot(null)}
                className="p-1.5 rounded-lg bg-[#E7F8F2] text-[#008069] cursor-pointer"
                aria-label="Close preview"
              >
                <X size={16} />
              </button>
            </div>
            <img
              src={`data:image/jpeg;base64,${previewShot.image_base64}`}
              alt={previewShot.app_name}
              className="w-full max-h-[78vh] object-contain rounded-xl bg-[#111B21]"
            />
          </div>
        </div>
      )}
    </div>
  );
}
