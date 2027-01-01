"use client";

import { useEffect, useRef, useState } from "react";

interface RealtimeSyncOptions {
  enabled: boolean;
  filterUserId?: string;
  onRefresh: () => void | Promise<void>;
  pollIntervalMs?: number;
  heartbeatSyncMs?: number;
}

export function useRealtimeSync({
  enabled,
  filterUserId,
  onRefresh,
  pollIntervalMs = 3500,
  heartbeatSyncMs = 8000,
}: RealtimeSyncOptions) {
  const [streamOnline, setStreamOnline] = useState(false);
  const [lastPulseLabel, setLastPulseLabel] = useState("Connecting...");

  const lastIdRef = useRef<number>(0);
  const lastRefreshAtRef = useRef<number>(0);
  const onRefreshRef = useRef(onRefresh);
  onRefreshRef.current = onRefresh;

  useEffect(() => {
    if (!enabled) return;

    let cancelled = false;
    let es: EventSource | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;

    const triggerRefresh = (label?: string) => {
      if (cancelled) return;
      lastRefreshAtRef.current = Date.now();
      if (label) setLastPulseLabel(label);
      void onRefreshRef.current();
    };

    const matchesUser = (evUserId: number | null | undefined) => {
      if (!filterUserId) return true;
      return !evUserId || String(evUserId) === String(filterUserId);
    };

    const connectSse = () => {
      if (cancelled) return;
      const qs = lastIdRef.current > 0 ? `?sinceId=${lastIdRef.current}` : "";
      es = new EventSource(`/api/realtime/stream${qs}`);

      es.addEventListener("connected", (ev) => {
        if (cancelled) return;
        setStreamOnline(true);
        try {
          const parsed = JSON.parse((ev as MessageEvent).data);
          if (typeof parsed?.cursor === "number" && parsed.cursor > lastIdRef.current) {
            lastIdRef.current = parsed.cursor;
          }
        } catch {
          // ignore
        }
        setLastPulseLabel("Live • Stream + AJAX");
      });

      es.addEventListener("pulse", (ev) => {
        if (cancelled) return;
        setStreamOnline(true);
        try {
          const parsed = JSON.parse((ev as MessageEvent).data);
          if (typeof parsed?.id === "number" && parsed.id > lastIdRef.current) {
            lastIdRef.current = parsed.id;
          }
          if (matchesUser(parsed?.user_id)) {
            triggerRefresh(`Live: ${parsed.event_type}`);
          }
        } catch {
          triggerRefresh("Live update received");
        }
      });

      es.onerror = () => {
        if (cancelled) return;
        setStreamOnline(false);
        setLastPulseLabel("Live • AJAX Sync Active");
        es?.close();
        es = null;
        if (!reconnectTimer) {
          reconnectTimer = setTimeout(() => {
            reconnectTimer = null;
            connectSse();
          }, 3000);
        }
      };
    };

    connectSse();

    // Reliable AJAX delta polling + periodic state refresh (survives Vercel SSE timeouts)
    const ajaxTimer = setInterval(async () => {
      if (cancelled || document.visibilityState === "hidden") return;
      try {
        const res = await fetch(`/api/realtime/poll?sinceId=${lastIdRef.current}`, {
          cache: "no-store",
        });
        if (res.ok) {
          const json = await res.json();
          if (typeof json?.lastId === "number" && json.lastId > lastIdRef.current) {
            lastIdRef.current = json.lastId;
          }
          const events = Array.isArray(json?.events) ? json.events : [];
          const relevant = events.filter((e: { user_id?: number | null }) =>
            matchesUser(e.user_id)
          );
          if (relevant.length > 0) {
            const latest = relevant[relevant.length - 1];
            triggerRefresh(`Live: ${latest.event_type}`);
            return;
          }
        }
      } catch {
        // Fallback to periodic state refresh below
      }

      if (Date.now() - lastRefreshAtRef.current >= heartbeatSyncMs) {
        triggerRefresh();
      }
    }, pollIntervalMs);

    const onFocusOrVisible = () => {
      if (!cancelled && document.visibilityState === "visible") {
        triggerRefresh();
      }
    };
    window.addEventListener("focus", onFocusOrVisible);
    document.addEventListener("visibilitychange", onFocusOrVisible);

    return () => {
      cancelled = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      clearInterval(ajaxTimer);
      es?.close();
      window.removeEventListener("focus", onFocusOrVisible);
      document.removeEventListener("visibilitychange", onFocusOrVisible);
    };
  }, [enabled, filterUserId, pollIntervalMs, heartbeatSyncMs]);

  return { streamOnline, lastPulseLabel };
}
