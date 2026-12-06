import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";

import { useBackendStatus } from "@/components/BackendStatusBadge";
import { AppShell } from "@/components/layout/AppShell";
import {
  AuthProvider,
  getLandingPath,
  useAuth,
} from "@/features/auth/AuthContext";
import { ProtectedRoute } from "@/features/auth/ProtectedRoute";
import { LoginPage } from "@/pages/LoginPage";
import { RegisterPage } from "@/pages/RegisterPage";
import { RoleDashboardPage } from "@/pages/RoleDashboardPage";
import { SelectRolePage } from "@/pages/SelectRolePage";
import { SystemStatusPage } from "@/pages/SystemStatusPage";
import { UnauthorizedPage } from "@/pages/UnauthorizedPage";

function HomeRedirect() {
  const { status, session } = useAuth();
  if (status === "loading") {
    return (
      <div className="min-h-screen flex items-center justify-center bg-background text-sm text-muted-foreground">
        Loading PlaceME...
      </div>
    );
  }
  if (status === "authenticated" && session) {
    return <Navigate to={getLandingPath(session)} replace />;
  }
  return <Navigate to="/login" replace />;
}

export function AppRoutes() {
  const { snapshot, refresh } = useBackendStatus();

  return (
    <Routes>
      <Route path="/" element={<HomeRedirect />} />
      <Route path="/login" element={<LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />
      <Route path="/unauthorized" element={<UnauthorizedPage />} />

      <Route
        element={
          <ProtectedRoute>
            <AppShell statusSnapshot={snapshot} onRefreshStatus={refresh} />
          </ProtectedRoute>
        }
      >
        <Route
          path="/student"
          element={
            <ProtectedRoute allowedRoles={["student"]}>
              <RoleDashboardPage
                expectedRole="student"
                title="Student Workspace"
                description="Your verified competency profile, evidence portfolio, and placement drives will appear here."
              />
            </ProtectedRoute>
          }
        />
        <Route
          path="/tnp"
          element={
            <ProtectedRoute allowedRoles={["tnp_admin"]}>
              <RoleDashboardPage
                expectedRole="tnp_admin"
                title="T&P Officer Workspace"
                description="Campus placement drives, eligibility rules, and cohort readiness tools will appear here."
              />
            </ProtectedRoute>
          }
        />
        <Route
          path="/recruiter"
          element={
            <ProtectedRoute allowedRoles={["recruiter"]}>
              <RoleDashboardPage
                expectedRole="recruiter"
                title="Recruiter Workspace"
                description="Consent-gated candidate discovery and placement drive shortlists will appear here."
              />
            </ProtectedRoute>
          }
        />
        <Route
          path="/assessor"
          element={
            <ProtectedRoute allowedRoles={["assessor"]}>
              <RoleDashboardPage
                expectedRole="assessor"
                title="Assessor Workspace"
                description="Evidence verification queues and assessment management will appear here."
              />
            </ProtectedRoute>
          }
        />
        <Route
          path="/university-admin"
          element={
            <ProtectedRoute allowedRoles={["university_admin"]}>
              <RoleDashboardPage
                expectedRole="university_admin"
                title="University Admin Workspace"
                description="Institutional governance, fairness monitoring, and audit logs will appear here."
              />
            </ProtectedRoute>
          }
        />
        <Route path="/select-role" element={<SelectRolePage />} />
        <Route
          path="/status"
          element={
            <SystemStatusPage statusSnapshot={snapshot} onRefresh={refresh} />
          }
        />
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </BrowserRouter>
  );
}
