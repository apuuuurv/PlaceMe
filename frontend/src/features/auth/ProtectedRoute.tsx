import { Navigate, useLocation } from "react-router-dom";

import { useAuth } from "@/features/auth/AuthContext";
import type { Role } from "@/lib/api-client";

interface ProtectedRouteProps {
  allowedRoles?: Role[];
  children: React.ReactNode;
}

export function ProtectedRoute({
  allowedRoles,
  children,
}: ProtectedRouteProps) {
  const { status, session } = useAuth();
  const location = useLocation();

  if (status === "loading") {
    return (
      <div className="min-h-screen flex items-center justify-center bg-background text-sm text-muted-foreground">
        Verifying session...
      </div>
    );
  }

  if (status === "unauthenticated" || !session) {
    return <Navigate to="/login" state={{ from: location }} replace />;
  }

  if (
    allowedRoles &&
    (!session.active_role || !allowedRoles.includes(session.active_role))
  ) {
    return <Navigate to="/unauthorized" replace />;
  }

  return <>{children}</>;
}
