import { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  fetchBackendReadiness,
  type HealthReadinessResponse,
} from "@/lib/api-client";

type ConnectionState = "checking" | "ready" | "degraded" | "offline";

export interface BackendStatusSnapshot {
  state: ConnectionState;
  payload: HealthReadinessResponse | null;
  checkedAt: string | null;
  errorMessage: string | null;
}

export function useBackendStatus() {
  const [snapshot, setSnapshot] = useState<BackendStatusSnapshot>({
    state: "checking",
    payload: null,
    checkedAt: null,
    errorMessage: null,
  });

  const refresh = useCallback(async () => {
    setSnapshot((prev) => ({ ...prev, state: "checking", errorMessage: null }));
    try {
      const { httpStatus, payload } = await fetchBackendReadiness();
      const ready =
        httpStatus === 200 &&
        payload.status === "ready" &&
        payload.checks?.database === "ok";

      setSnapshot({
        state: ready ? "ready" : "degraded",
        payload,
        checkedAt: new Date().toLocaleTimeString(),
        errorMessage: ready ? null : "Backend reachable, PostgreSQL unavailable",
      });
    } catch (err) {
      setSnapshot({
        state: "offline",
        payload: null,
        checkedAt: new Date().toLocaleTimeString(),
        errorMessage:
          err instanceof Error ? err.message : "Unable to reach backend API",
      });
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  return { snapshot, refresh };
}

interface BackendStatusBadgeProps {
  snapshot: BackendStatusSnapshot;
  onRefresh: () => void;
}

export function BackendStatusBadge({
  snapshot,
  onRefresh,
}: BackendStatusBadgeProps) {
  const variant =
    snapshot.state === "ready"
      ? "success"
      : snapshot.state === "degraded"
        ? "warning"
        : snapshot.state === "offline"
          ? "destructive"
          : "secondary";

  const label =
    snapshot.state === "ready"
      ? "Backend & DB Connected"
      : snapshot.state === "degraded"
        ? "Database Unavailable"
        : snapshot.state === "offline"
          ? "Backend Offline"
          : "Checking API...";

  return (
    <div className="flex items-center gap-2">
      <Badge variant={variant} data-testid="backend-status-badge">
        <span
          aria-hidden="true"
          className={
            snapshot.state === "ready"
              ? "h-2 w-2 rounded-full bg-emerald-600"
              : snapshot.state === "degraded"
                ? "h-2 w-2 rounded-full bg-amber-600"
                : snapshot.state === "offline"
                  ? "h-2 w-2 rounded-full bg-red-600"
                  : "h-2 w-2 rounded-full bg-slate-500"
          }
        />
        <span>{label}</span>
      </Badge>
      <Button
        type="button"
        variant="ghost"
        size="sm"
        onClick={onRefresh}
        aria-label="Refresh backend connection status"
      >
        <RefreshCw className="h-3.5 w-3.5" />
      </Button>
    </div>
  );
}
