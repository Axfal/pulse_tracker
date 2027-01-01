export type Timeframe = "daily" | "weekly" | "monthly" | "yearly";

export function fmtDuration(sec: number): string {
  const s = Math.max(0, Math.round(sec));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const rem = s % 60;
  if (h > 0) return `${h}h ${String(m).padStart(2, "0")}m`;
  if (m > 0) return `${m}m ${String(rem).padStart(2, "0")}s`;
  return `${rem}s`;
}

export function toLocalDateStr(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

export function getLocalTimeframeBounds(timeframe: Timeframe): {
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
  let label = dayStart.toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
  });

  if (timeframe === "weekly") {
    start = new Date(dayStart.getFullYear(), dayStart.getMonth(), dayStart.getDate() - 6, 0, 0, 0, 0);
    label = `${start.toLocaleDateString(undefined, {
      month: "short",
      day: "numeric",
    })} – ${dayStart.toLocaleDateString(undefined, {
      month: "short",
      day: "numeric",
      year: "numeric",
    })}`;
  } else if (timeframe === "monthly") {
    start = new Date(dayStart.getFullYear(), dayStart.getMonth(), dayStart.getDate() - 29, 0, 0, 0, 0);
    label = `${start.toLocaleDateString(undefined, {
      month: "short",
      day: "numeric",
    })} – ${dayStart.toLocaleDateString(undefined, {
      month: "short",
      day: "numeric",
      year: "numeric",
    })}`;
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

export function fmtDateTime(iso: string | null | undefined): string {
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

export function fmtTimeOnly(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleTimeString(undefined, {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

export function fmtDateOnly(iso: string | null | undefined): string {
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

export function computeSessionSpanSeconds(checkinAt: string, checkoutAt: string | null): number {
  const start = new Date(checkinAt).getTime();
  const end = checkoutAt ? new Date(checkoutAt).getTime() : Date.now();
  if (!Number.isFinite(start) || !Number.isFinite(end)) return 0;
  return Math.max(0, (end - start) / 1000);
}

export interface HourlyRow {
  hour_start: string;
  active_seconds: number;
  idle_seconds: number;
  break_seconds: number;
}

export interface TimelineBucket {
  key: string;
  label: string;
  active_seconds: number;
  idle_seconds: number;
  break_seconds: number;
}

/** Aggregate hourly telemetry into 24h (daily), 7d (weekly), 30d (monthly), or 12m (yearly) buckets in local time. */
export function buildTimelineBuckets(
  timeframe: Timeframe,
  hourlyRows: HourlyRow[]
): TimelineBucket[] {
  const now = new Date();
  const dayStart = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 0, 0, 0, 0);
  const buckets: TimelineBucket[] = [];
  const indexMap = new Map<string, TimelineBucket>();

  if (timeframe === "daily") {
    for (let h = 0; h < 24; h++) {
      const key = `${toLocalDateStr(dayStart)}-${String(h).padStart(2, "0")}`;
      const b: TimelineBucket = {
        key,
        label: `${String(h).padStart(2, "0")}:00`,
        active_seconds: 0,
        idle_seconds: 0,
        break_seconds: 0,
      };
      buckets.push(b);
      indexMap.set(key, b);
    }
    for (const r of hourlyRows) {
      const d = new Date(r.hour_start);
      if (Number.isNaN(d.getTime())) continue;
      const key = `${toLocalDateStr(d)}-${String(d.getHours()).padStart(2, "0")}`;
      const target = indexMap.get(key);
      if (target) {
        target.active_seconds += Number(r.active_seconds || 0);
        target.idle_seconds += Number(r.idle_seconds || 0);
        target.break_seconds += Number(r.break_seconds || 0);
      }
    }
    return buckets;
  }

  if (timeframe === "weekly" || timeframe === "monthly") {
    const days = timeframe === "weekly" ? 7 : 30;
    const startDay = new Date(dayStart.getFullYear(), dayStart.getMonth(), dayStart.getDate() - (days - 1));
    for (let i = 0; i < days; i++) {
      const d = new Date(startDay.getFullYear(), startDay.getMonth(), startDay.getDate() + i);
      const key = toLocalDateStr(d);
      const label =
        timeframe === "weekly"
          ? d.toLocaleDateString(undefined, { weekday: "short", day: "numeric" })
          : d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
      const b: TimelineBucket = {
        key,
        label,
        active_seconds: 0,
        idle_seconds: 0,
        break_seconds: 0,
      };
      buckets.push(b);
      indexMap.set(key, b);
    }
    for (const r of hourlyRows) {
      const d = new Date(r.hour_start);
      if (Number.isNaN(d.getTime())) continue;
      const target = indexMap.get(toLocalDateStr(d));
      if (target) {
        target.active_seconds += Number(r.active_seconds || 0);
        target.idle_seconds += Number(r.idle_seconds || 0);
        target.break_seconds += Number(r.break_seconds || 0);
      }
    }
    return buckets;
  }

  // Yearly: Jan..Dec
  const year = now.getFullYear();
  for (let m = 0; m < 12; m++) {
    const d = new Date(year, m, 1);
    const key = `${year}-${String(m + 1).padStart(2, "0")}`;
    const b: TimelineBucket = {
      key,
      label: d.toLocaleDateString(undefined, { month: "short" }),
      active_seconds: 0,
      idle_seconds: 0,
      break_seconds: 0,
    };
    buckets.push(b);
    indexMap.set(key, b);
  }
  for (const r of hourlyRows) {
    const d = new Date(r.hour_start);
    if (Number.isNaN(d.getTime())) continue;
    const key = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
    const target = indexMap.get(key);
    if (target) {
      target.active_seconds += Number(r.active_seconds || 0);
      target.idle_seconds += Number(r.idle_seconds || 0);
      target.break_seconds += Number(r.break_seconds || 0);
    }
  }
  return buckets;
}
