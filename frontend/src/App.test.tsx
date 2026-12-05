import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AppRoutes } from "@/App";
import { AuthProvider } from "@/features/auth/AuthContext";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

const studentSession = {
  user: {
    id: "u-1",
    email: "student@northbridge.demo",
    full_name: "Aarav Sharma",
    is_active: true,
  },
  active_tenant_id: "t-1",
  active_role: "student",
  memberships: [
    {
      tenant_id: "t-1",
      tenant_slug: "northbridge-tech",
      tenant_name: "Northbridge Tech",
      role: "student",
      status: "active",
    },
  ],
};

describe("PlaceME Auth & Role-Based Routing", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("redirects unauthenticated user from protected route to /login", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/auth/me") || url.includes("/auth/refresh")) {
        return Promise.resolve(jsonResponse({ detail: "Unauthenticated" }, 401));
      }
      if (url.includes("/tenants")) {
        return Promise.resolve(jsonResponse([]));
      }
      return Promise.resolve(
        jsonResponse({
          status: "ready",
          service: "PlaceME",
          environment: "test",
          checks: { database: "ok" },
        }),
      );
    });

    render(
      <MemoryRouter initialEntries={["/student"]}>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText("Sign in to your campus")).toBeInTheDocument();
    });
  });

  it("displays authentication error on invalid login", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/auth/me") || url.includes("/auth/refresh")) {
        return Promise.resolve(jsonResponse({ detail: "Unauthenticated" }, 401));
      }
      if (url.includes("/tenants")) {
        return Promise.resolve(
          jsonResponse([
            { id: "t-1", slug: "northbridge-tech", name: "Northbridge Tech" },
          ]),
        );
      }
      if (url.includes("/auth/login")) {
        return Promise.resolve(
          jsonResponse(
            {
              status: 401,
              detail: "Invalid email or password.",
              error_code: "AUTH_INVALID_CREDENTIALS",
            },
            401,
          ),
        );
      }
      return Promise.resolve(
        jsonResponse({
          status: "ready",
          service: "PlaceME",
          environment: "test",
          checks: { database: "ok" },
        }),
      );
    });

    render(
      <MemoryRouter initialEntries={["/login"]}>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByLabelText("Email")).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText("Email"), {
      target: { value: "student@northbridge.demo" },
    });
    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "WrongPass123" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(
        "Invalid email or password.",
      );
    });
  });

  it("blocks student role from accessing /tnp route", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/auth/me")) {
        return Promise.resolve(jsonResponse(studentSession));
      }
      return Promise.resolve(
        jsonResponse({
          status: "ready",
          service: "PlaceME",
          environment: "test",
          checks: { database: "ok" },
        }),
      );
    });

    render(
      <MemoryRouter initialEntries={["/tnp"]}>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText("Access Denied")).toBeInTheDocument();
    });
  });

  it("persists student session and supports logout", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation((input) => {
        const url = String(input);
        if (url.includes("/auth/me")) {
          return Promise.resolve(jsonResponse(studentSession));
        }
        if (url.includes("/auth/logout")) {
          return Promise.resolve(new Response(null, { status: 204 }));
        }
        if (url.includes("/tenants")) {
          return Promise.resolve(jsonResponse([]));
        }
        return Promise.resolve(
          jsonResponse({
            status: "ready",
            service: "PlaceME",
            environment: "test",
            checks: { database: "ok" },
          }),
        );
      });

    render(
      <MemoryRouter initialEntries={["/student"]}>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText("Student Workspace")).toBeInTheDocument();
      expect(screen.getByTestId("backend-status-badge")).toHaveTextContent(
        "Backend & DB Connected",
      );
    });

    fireEvent.click(screen.getAllByRole("button", { name: "Sign out" })[0]);

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/v1/auth/logout",
        expect.objectContaining({ method: "POST" }),
      );
      expect(screen.getByText("Sign in to your campus")).toBeInTheDocument();
    });
  });
});
