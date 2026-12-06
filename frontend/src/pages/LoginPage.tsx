import { useEffect, useState, type FormEvent } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import { Compass } from "lucide-react";

import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { getLandingPath, useAuth } from "@/features/auth/AuthContext";
import {
  ApiError,
  fetchTenants,
  type TenantSummary,
} from "@/lib/api-client";
import { SELF_REGISTRATION_ENABLED } from "@/lib/config";

export function LoginPage() {
  const { status, session, login } = useAuth();
  const navigate = useNavigate();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [tenantSlug, setTenantSlug] = useState("");
  const [tenants, setTenants] = useState<TenantSummary[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  useEffect(() => {
    void fetchTenants()
      .then(setTenants)
      .catch(() => setTenants([]));
  }, []);

  if (status === "authenticated" && session) {
    return (
      <Navigate to={getLandingPath(session)} replace />
    );
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setErrorMessage(null);
    setSubmitting(true);
    try {
      const nextSession = await login({
        email,
        password,
        ...(tenantSlug ? { tenant_slug: tenantSlug } : {}),
      });
      navigate(getLandingPath(nextSession), {
        replace: true,
      });
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError
          ? err.message
          : "Unable to sign in. Please try again.",
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center bg-background px-4 py-10">
      <Card className="w-full max-w-md">
        <CardHeader className="space-y-2">
          <div className="flex items-center gap-2.5">
            <div className="h-8 w-8 rounded-md bg-primary text-primary-foreground flex items-center justify-center">
              <Compass className="h-4 w-4" />
            </div>
            <span className="font-semibold text-base">PlaceME</span>
          </div>
          <CardTitle className="text-xl">Sign in to your campus</CardTitle>
          <CardDescription>
            Authenticated sessions use secure HttpOnly cookies.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit} className="space-y-4">
            {errorMessage && (
              <div
                role="alert"
                className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700"
              >
                {errorMessage}
              </div>
            )}

            <div className="space-y-1.5">
              <label htmlFor="login-email" className="text-sm font-medium">
                Email
              </label>
              <input
                id="login-email"
                type="email"
                required
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@college.edu"
                className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-ring"
              />
            </div>

            <div className="space-y-1.5">
              <label htmlFor="login-password" className="text-sm font-medium">
                Password
              </label>
              <input
                id="login-password"
                type="password"
                required
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-ring"
              />
            </div>

            {tenants.length > 0 && (
              <div className="space-y-1.5">
                <label htmlFor="login-tenant" className="text-sm font-medium">
                  College (optional)
                </label>
                <select
                  id="login-tenant"
                  value={tenantSlug}
                  onChange={(e) => setTenantSlug(e.target.value)}
                  className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-ring"
                >
                  <option value="">Default college membership</option>
                  {tenants.map((t) => (
                    <option key={t.slug} value={t.slug}>
                      {t.name}
                    </option>
                  ))}
                </select>
              </div>
            )}

            <Button type="submit" className="w-full" disabled={submitting}>
              {submitting ? "Signing in..." : "Sign in"}
            </Button>
          </form>

          {SELF_REGISTRATION_ENABLED ? (
            <p className="mt-4 text-center text-sm text-muted-foreground">
              New student?{" "}
              <Link
                to="/register"
                className="font-medium text-primary underline-offset-4 hover:underline"
              >
                Register account
              </Link>
            </p>
          ) : (
            <p className="mt-4 text-center text-sm text-muted-foreground">
              Accounts are issued by your college&apos;s Training &amp; Placement
              office.
            </p>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
