import { useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import {
  Activity,
  Compass,
  LayoutDashboard,
  LogOut,
  Menu,
  X,
} from "lucide-react";

import {
  BackendStatusBadge,
  type BackendStatusSnapshot,
} from "@/components/BackendStatusBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  formatRoleLabel,
  getRoleDashboardPath,
  useAuth,
} from "@/features/auth/AuthContext";
import { cn } from "@/lib/utils";

interface AppShellProps {
  statusSnapshot: BackendStatusSnapshot;
  onRefreshStatus: () => void;
}

export function AppShell({ statusSnapshot, onRefreshStatus }: AppShellProps) {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const { session, logout, changeTenant } = useAuth();
  const navigate = useNavigate();

  const workspacePath = getRoleDashboardPath(session?.active_role);
  const activeMembership = session?.memberships.find(
    (m) => m.tenant_id === session.active_tenant_id,
  );

  const navItems = [
    { to: workspacePath, label: "Workspace", icon: LayoutDashboard, end: true },
    { to: "/status", label: "System Health", icon: Activity, end: false },
  ];

  async function handleLogout() {
    await logout();
    navigate("/login", { replace: true });
  }

  return (
    <div className="min-h-screen bg-background text-foreground flex flex-col md:flex-row">
      <aside className="hidden md:flex md:w-64 md:flex-col border-r bg-card">
        <div className="h-16 px-5 border-b flex items-center gap-2.5">
          <div className="h-8 w-8 rounded-md bg-primary text-primary-foreground flex items-center justify-center">
            <Compass className="h-4 w-4" />
          </div>
          <div>
            <p className="text-sm font-semibold leading-none">PlaceME</p>
            <p className="text-xs text-muted-foreground mt-1">
              {activeMembership?.tenant_name ?? "Placement Intelligence"}
            </p>
          </div>
        </div>

        <nav className="flex-1 p-3 space-y-1" aria-label="Primary navigation">
          {navItems.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  cn(
                    "flex items-center gap-2.5 rounded-md px-3 py-2 text-sm font-medium transition-colors",
                    isActive
                      ? "bg-accent text-accent-foreground"
                      : "text-muted-foreground hover:bg-muted hover:text-foreground",
                  )
                }
              >
                <Icon className="h-4 w-4" />
                {item.label}
              </NavLink>
            );
          })}
        </nav>

        <div className="p-4 border-t space-y-3">
          {session && (
            <div className="space-y-1">
              <p className="text-sm font-medium truncate">
                {session.user.full_name}
              </p>
              <Badge variant="secondary">
                {formatRoleLabel(session.active_role)}
              </Badge>
            </div>
          )}

          {session && session.memberships.length > 1 && (
            <select
              aria-label="Switch college"
              value={session.active_tenant_id ?? ""}
              onChange={(e) => void changeTenant(e.target.value)}
              className="w-full rounded-md border border-input bg-background px-2 py-1.5 text-xs"
            >
              {session.memberships.map((m) => (
                <option key={m.tenant_id} value={m.tenant_id}>
                  {m.tenant_name}
                </option>
              ))}
            </select>
          )}

          <Button
            type="button"
            variant="outline"
            size="sm"
            className="w-full justify-start"
            onClick={() => void handleLogout()}
          >
            <LogOut className="h-3.5 w-3.5" />
            Sign out
          </Button>
        </div>
      </aside>

      <div className="flex-1 flex flex-col min-w-0">
        <header className="h-16 border-b bg-card px-4 md:px-6 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className="md:hidden"
              aria-label="Toggle navigation menu"
              onClick={() => setMobileMenuOpen((prev) => !prev)}
            >
              {mobileMenuOpen ? (
                <X className="h-4 w-4" />
              ) : (
                <Menu className="h-4 w-4" />
              )}
            </Button>
            <span className="font-semibold text-sm md:hidden">PlaceME</span>
            <span className="hidden md:inline text-sm text-muted-foreground">
              {activeMembership?.tenant_name ?? "Multi-Tenant Workspace"}
            </span>
          </div>

          <div className="flex items-center gap-3">
            <BackendStatusBadge
              snapshot={statusSnapshot}
              onRefresh={onRefreshStatus}
            />
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className="md:hidden"
              onClick={() => void handleLogout()}
              aria-label="Sign out"
            >
              <LogOut className="h-4 w-4" />
            </Button>
          </div>
        </header>

        {mobileMenuOpen && (
          <nav
            className="md:hidden border-b bg-card px-4 py-2 space-y-1"
            aria-label="Mobile navigation"
          >
            {navItems.map((item) => {
              const Icon = item.icon;
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  onClick={() => setMobileMenuOpen(false)}
                  className={({ isActive }) =>
                    cn(
                      "flex items-center gap-2.5 rounded-md px-3 py-2 text-sm font-medium",
                      isActive
                        ? "bg-accent text-accent-foreground"
                        : "text-muted-foreground hover:bg-muted",
                    )
                  }
                >
                  <Icon className="h-4 w-4" />
                  {item.label}
                </NavLink>
              );
            })}
          </nav>
        )}

        <main className="flex-1 p-4 md:p-8 max-w-6xl w-full mx-auto">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
