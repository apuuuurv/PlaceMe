import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";

import {
  fetchCurrentSession,
  loginUser,
  logoutUser,
  refreshSession,
  registerStudent,
  switchTenant,
  type AuthSession,
  type LoginPayload,
  type RegisterPayload,
  type Role,
} from "@/lib/api-client";

type AuthStatus = "loading" | "authenticated" | "unauthenticated";

interface AuthContextValue {
  status: AuthStatus;
  session: AuthSession | null;
  login: (payload: LoginPayload) => Promise<AuthSession>;
  register: (payload: RegisterPayload) => Promise<AuthSession>;
  logout: () => Promise<void>;
  /** Switch active tenant and/or role (server-verified). */
  changeTenant: (tenantId: string, role?: Role) => Promise<AuthSession>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function getRoleDashboardPath(role: Role | null | undefined): string {
  switch (role) {
    case "student":
      return "/student";
    case "tnp_admin":
      return "/tnp";
    case "recruiter":
      return "/recruiter";
    case "assessor":
      return "/assessor";
    case "university_admin":
      return "/university-admin";
    default:
      return "/login";
  }
}

/** Where an authenticated session should land: role picker first if a role must be chosen. */
export function getLandingPath(session: AuthSession | null | undefined): string {
  if (!session) {
    return "/login";
  }
  if (session.role_selection_required || !session.active_role) {
    return session.available_roles.length > 0 ? "/select-role" : "/unauthorized";
  }
  return getRoleDashboardPath(session.active_role);
}

export function formatRoleLabel(role: Role | null | undefined): string {
  switch (role) {
    case "student":
      return "Student";
    case "tnp_admin":
      return "T&P Officer / Admin";
    case "recruiter":
      return "Recruiter";
    case "assessor":
      return "Assessor";
    case "university_admin":
      return "University Admin";
    default:
      return "Guest";
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>("loading");
  const [session, setSession] = useState<AuthSession | null>(null);

  useEffect(() => {
    let active = true;

    async function hydrate() {
      try {
        const current = await fetchCurrentSession();
        if (active) {
          setSession(current);
          setStatus("authenticated");
        }
      } catch {
        try {
          const refreshed = await refreshSession();
          if (active) {
            setSession(refreshed);
            setStatus("authenticated");
          }
        } catch {
          if (active) {
            setSession(null);
            setStatus("unauthenticated");
          }
        }
      }
    }

    void hydrate();
    return () => {
      active = false;
    };
  }, []);

  const login = useCallback(async (payload: LoginPayload) => {
    const next = await loginUser(payload);
    setSession(next);
    setStatus("authenticated");
    return next;
  }, []);

  const register = useCallback(async (payload: RegisterPayload) => {
    const next = await registerStudent(payload);
    setSession(next);
    setStatus("authenticated");
    return next;
  }, []);

  const logout = useCallback(async () => {
    try {
      await logoutUser();
    } finally {
      setSession(null);
      setStatus("unauthenticated");
    }
  }, []);

  const changeTenant = useCallback(async (tenantId: string, role?: Role) => {
    const next = await switchTenant(tenantId, role);
    setSession(next);
    setStatus("authenticated");
    return next;
  }, []);

  return (
    <AuthContext.Provider
      value={{ status, session, login, register, logout, changeTenant }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
