export type Role =
  | "student"
  | "tnp_admin"
  | "recruiter"
  | "assessor"
  | "university_admin";

export interface ProblemDetail {
  type?: string;
  title?: string;
  status: number;
  detail: string;
  instance?: string;
  error_code?: string;
  request_id?: string | null;
}

export class ApiError extends Error {
  readonly status: number;
  readonly errorCode?: string;
  readonly requestId?: string | null;
  readonly problem?: ProblemDetail;

  constructor(message: string, status: number, problem?: ProblemDetail) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.errorCode = problem?.error_code;
    this.requestId = problem?.request_id;
    this.problem = problem;
  }
}

export interface HealthReadinessResponse {
  status: "ready" | "not_ready";
  service: string;
  environment: string;
  checks: {
    database: "ok" | "unavailable" | string;
  };
}

export interface TenantSummary {
  id: string;
  slug: string;
  name: string;
}

export interface MembershipInfo {
  tenant_id: string;
  tenant_slug: string;
  tenant_name: string;
  role: Role;
  status: string;
}

export interface UserInfo {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
}

export interface AuthSession {
  user: UserInfo;
  active_tenant_id: string | null;
  active_role: Role | null;
  memberships: MembershipInfo[];
}

export interface LoginPayload {
  email: string;
  password: string;
  tenant_slug?: string;
}

export interface RegisterPayload {
  email: string;
  password: string;
  full_name: string;
  tenant_slug: string;
  roll_number?: string;
  department?: string;
  graduation_year?: number;
}

const DEFAULT_API_BASE = import.meta.env.VITE_API_BASE_URL || "/api/v1";
const MUTATING_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);

function getCookie(name: string): string | null {
  if (typeof document === "undefined") {
    return null;
  }
  const cookies = document.cookie.split(";");
  for (const part of cookies) {
    const trimmed = part.trim();
    if (trimmed.startsWith(`${name}=`)) {
      return decodeURIComponent(trimmed.slice(name.length + 1));
    }
  }
  return null;
}

function resolveUrl(path: string, useApiPrefix: boolean): string {
  if (path.startsWith("http://") || path.startsWith("https://")) {
    return path;
  }
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  if (!useApiPrefix) {
    return normalizedPath;
  }
  const base = DEFAULT_API_BASE.replace(/\/+$/, "");
  return `${base}${normalizedPath}`;
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit & { useApiPrefix?: boolean } = {},
): Promise<T> {
  const { useApiPrefix = true, headers, method = "GET", ...rest } = options;
  const url = resolveUrl(path, useApiPrefix);
  const upperMethod = method.toUpperCase();

  const csrfToken = MUTATING_METHODS.has(upperMethod)
    ? getCookie("placeme_csrf")
    : null;

  const response = await fetch(url, {
    method: upperMethod,
    credentials: "include",
    headers: {
      Accept: "application/json",
      ...(rest.body ? { "Content-Type": "application/json" } : {}),
      ...(csrfToken ? { "X-CSRF-Token": csrfToken } : {}),
      ...headers,
    },
    ...rest,
  });

  const contentType = response.headers.get("content-type") ?? "";
  const isJson =
    contentType.includes("application/json") ||
    contentType.includes("application/problem+json");

  if (!response.ok) {
    let problem: ProblemDetail | undefined;
    if (isJson) {
      try {
        problem = (await response.json()) as ProblemDetail;
      } catch {
        problem = undefined;
      }
    }
    throw new ApiError(
      problem?.detail || `Request failed with status ${response.status}`,
      response.status,
      problem,
    );
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}

export async function fetchBackendReadiness(): Promise<{
  httpStatus: number;
  payload: HealthReadinessResponse;
}> {
  const response = await fetch("/health/ready", {
    credentials: "include",
    headers: { Accept: "application/json" },
  });

  const payload = (await response.json()) as HealthReadinessResponse;
  return { httpStatus: response.status, payload };
}

export function fetchTenants(): Promise<TenantSummary[]> {
  return apiRequest<TenantSummary[]>("/tenants");
}

export function fetchCurrentSession(): Promise<AuthSession> {
  return apiRequest<AuthSession>("/auth/me");
}

export function loginUser(payload: LoginPayload): Promise<AuthSession> {
  return apiRequest<AuthSession>("/auth/login", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function registerStudent(payload: RegisterPayload): Promise<AuthSession> {
  return apiRequest<AuthSession>("/auth/register", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function refreshSession(): Promise<AuthSession> {
  return apiRequest<AuthSession>("/auth/refresh", {
    method: "POST",
  });
}

export function logoutUser(): Promise<void> {
  return apiRequest<void>("/auth/logout", {
    method: "POST",
  });
}

export function switchTenant(tenantId: string): Promise<AuthSession> {
  return apiRequest<AuthSession>("/auth/switch-tenant", {
    method: "POST",
    body: JSON.stringify({ tenant_id: tenantId }),
  });
}
