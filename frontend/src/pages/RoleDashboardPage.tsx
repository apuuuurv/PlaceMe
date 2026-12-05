import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { formatRoleLabel, useAuth } from "@/features/auth/AuthContext";
import type { Role } from "@/lib/api-client";

interface RoleDashboardPageProps {
  expectedRole: Role;
  title: string;
  description: string;
}

export function RoleDashboardPage({
  expectedRole,
  title,
  description,
}: RoleDashboardPageProps) {
  const { session } = useAuth();
  const activeMembership = session?.memberships.find(
    (m) => m.tenant_id === session.active_tenant_id,
  );

  return (
    <div className="space-y-6">
      <div>
        <Badge variant="secondary" className="mb-2">
          {formatRoleLabel(expectedRole)}
        </Badge>
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        <p className="text-sm text-muted-foreground mt-1">{description}</p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Verified Session & Tenant Context</CardTitle>
          <CardDescription>
            Authenticated via HttpOnly cookie with backend-enforced RBAC and
            PostgreSQL Row-Level Security.
          </CardDescription>
        </CardHeader>
        <CardContent className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-sm">
          <div className="rounded-md border p-3.5 bg-background">
            <p className="text-xs text-muted-foreground">Signed-in User</p>
            <p className="font-medium mt-1">{session?.user.full_name}</p>
            <p className="text-xs text-muted-foreground">{session?.user.email}</p>
          </div>
          <div className="rounded-md border p-3.5 bg-background">
            <p className="text-xs text-muted-foreground">Active College</p>
            <p className="font-medium mt-1">
              {activeMembership?.tenant_name ?? "None"}
            </p>
            <p className="text-xs text-muted-foreground">
              {activeMembership?.tenant_slug ?? "—"}
            </p>
          </div>
          <div className="rounded-md border p-3.5 bg-background">
            <p className="text-xs text-muted-foreground">Role Scope</p>
            <p className="font-medium mt-1">
              {formatRoleLabel(session?.active_role)}
            </p>
            <p className="text-xs text-muted-foreground">
              Phase 2 Foundation Shell
            </p>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
