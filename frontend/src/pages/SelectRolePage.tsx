import { useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";

import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  formatRoleLabel,
  getLandingPath,
  useAuth,
} from "@/features/auth/AuthContext";
import { ApiError, type Role } from "@/lib/api-client";

/** Lets a user who holds several roles in the active college pick one explicitly. */
export function SelectRolePage() {
  const { session, changeTenant } = useAuth();
  const navigate = useNavigate();
  const [pendingRole, setPendingRole] = useState<Role | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  if (!session || !session.active_tenant_id) {
    return <Navigate to="/login" replace />;
  }

  const tenantId = session.active_tenant_id;
  const tenantName =
    session.memberships.find((m) => m.tenant_id === tenantId)?.tenant_name ??
    "your college";

  async function choose(role: Role) {
    setErrorMessage(null);
    setPendingRole(role);
    try {
      const next = await changeTenant(tenantId, role);
      navigate(getLandingPath(next), { replace: true });
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError
          ? err.message
          : "Could not switch role. Please try again.",
      );
    } finally {
      setPendingRole(null);
    }
  }

  return (
    <div className="space-y-6">
      <Card className="max-w-lg">
        <CardHeader>
          <CardTitle>Choose your role</CardTitle>
          <CardDescription>
            You hold more than one role at {tenantName}. Select the role to use
            for this session; you can switch later from the sidebar.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          {errorMessage && (
            <div
              role="alert"
              className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700"
            >
              {errorMessage}
            </div>
          )}
          {session.available_roles.length === 0 && (
            <p className="text-sm text-muted-foreground">
              You have no active role in this college.
            </p>
          )}
          {session.available_roles.map((role) => (
            <Button
              key={role}
              type="button"
              variant={role === session.active_role ? "default" : "outline"}
              className="w-full justify-start"
              disabled={pendingRole !== null}
              onClick={() => void choose(role)}
            >
              {pendingRole === role ? "Switching..." : formatRoleLabel(role)}
            </Button>
          ))}
        </CardContent>
      </Card>
    </div>
  );
}
