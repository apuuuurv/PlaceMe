import type { BackendStatusSnapshot } from "@/components/BackendStatusBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";

interface SystemStatusPageProps {
  statusSnapshot: BackendStatusSnapshot;
  onRefresh: () => void;
}

export function SystemStatusPage({
  statusSnapshot,
  onRefresh,
}: SystemStatusPageProps) {
  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">
            System Health
          </h1>
          <p className="text-sm text-muted-foreground mt-1">
            Checks FastAPI <code>/health/ready</code> and PostgreSQL database
            connectivity.
          </p>
        </div>
        <Button type="button" variant="outline" onClick={onRefresh}>
          Run Readiness Check
        </Button>
      </div>

      <Card>
        <CardHeader>
          <div className="flex items-center justify-between">
            <CardTitle>Backend Readiness Probe</CardTitle>
            <Badge
              variant={
                statusSnapshot.state === "ready"
                  ? "success"
                  : statusSnapshot.state === "degraded"
                    ? "warning"
                    : statusSnapshot.state === "offline"
                      ? "destructive"
                      : "secondary"
              }
            >
              {statusSnapshot.state}
            </Badge>
          </div>
          <CardDescription>
            Last checked: {statusSnapshot.checkedAt ?? "Pending"}
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3 text-sm">
          <div className="flex justify-between py-2 border-b">
            <span className="text-muted-foreground">Service</span>
            <span className="font-medium">
              {statusSnapshot.payload?.service ?? "—"}
            </span>
          </div>
          <div className="flex justify-between py-2 border-b">
            <span className="text-muted-foreground">Environment</span>
            <span className="font-medium">
              {statusSnapshot.payload?.environment ?? "—"}
            </span>
          </div>
          <div className="flex justify-between py-2 border-b">
            <span className="text-muted-foreground">Database Status</span>
            <span className="font-medium">
              {statusSnapshot.payload?.checks.database ?? "unavailable"}
            </span>
          </div>
          {statusSnapshot.errorMessage && (
            <div className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
              {statusSnapshot.errorMessage}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
