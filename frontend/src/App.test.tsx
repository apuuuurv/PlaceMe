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
  available_roles: ["student"],
  role_selection_required: false,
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

const readyPayload = {
  status: "ready",
  service: "PlaceME",
  environment: "test",
  checks: { database: "ok" },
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
            { slug: "northbridge-tech", name: "Northbridge Tech" },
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
  it("sends multi-role users to the role picker and switches to the chosen role", async () => {
    const multiRole = {
      user: { ...studentSession.user, email: "multirole@northbridge.demo" },
      active_tenant_id: "t-1",
      active_role: null,
      available_roles: ["assessor", "tnp_admin"],
      role_selection_required: true,
      memberships: [
        { ...studentSession.memberships[0], role: "assessor" },
        { ...studentSession.memberships[0], role: "tnp_admin" },
      ],
    };
    const asTnp = {
      ...multiRole,
      active_role: "tnp_admin",
      role_selection_required: false,
    };
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation((input) => {
        const url = String(input);
        if (url.includes("/auth/me")) {
          return Promise.resolve(jsonResponse(multiRole));
        }
        if (url.includes("/auth/switch-tenant")) {
          return Promise.resolve(jsonResponse(asTnp));
        }
        return Promise.resolve(jsonResponse(readyPayload));
      });

    render(
      <MemoryRouter initialEntries={["/tnp"]}>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText("Choose your role")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: "T&P Officer / Admin" }));

    await waitFor(() => {
      expect(screen.getByText("T&P Officer Workspace")).toBeInTheDocument();
    });
    const switchCall = fetchMock.mock.calls.find(([url]) =>
      String(url).includes("/auth/switch-tenant"),
    );
    expect(JSON.parse(String(switchCall?.[1]?.body))).toEqual({
      tenant_id: "t-1",
      role: "tnp_admin",
    });
  });

  it("navigates to the new role's workspace after switching college", async () => {
    const twoColleges = {
      ...studentSession,
      memberships: [
        studentSession.memberships[0],
        {
          tenant_id: "t-2",
          tenant_slug: "southgate-univ",
          tenant_name: "Southgate University",
          role: "recruiter",
          status: "active",
        },
      ],
    };
    const inSouthgate = {
      ...twoColleges,
      active_tenant_id: "t-2",
      active_role: "recruiter",
      available_roles: ["recruiter"],
    };
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/auth/me")) {
        return Promise.resolve(jsonResponse(twoColleges));
      }
      if (url.includes("/auth/switch-tenant")) {
        return Promise.resolve(jsonResponse(inSouthgate));
      }
      return Promise.resolve(jsonResponse(readyPayload));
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
    });
    fireEvent.change(screen.getByLabelText("Switch college"), {
      target: { value: "t-2" },
    });

    await waitFor(() => {
      expect(screen.getByText("Recruiter Workspace")).toBeInTheDocument();
    });
    expect(screen.queryByText("Access Denied")).not.toBeInTheDocument();
  });

  it("shows a switch error instead of failing silently", async () => {
    const twoColleges = {
      ...studentSession,
      memberships: [
        studentSession.memberships[0],
        { ...studentSession.memberships[0], tenant_id: "t-2", tenant_name: "Other" },
      ],
    };
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/auth/me")) {
        return Promise.resolve(jsonResponse(twoColleges));
      }
      if (url.includes("/auth/switch-tenant")) {
        return Promise.resolve(
          jsonResponse(
            {
              status: 403,
              detail: "You do not have an active membership in this college.",
              error_code: "AUTH_TENANT_FORBIDDEN",
            },
            403,
          ),
        );
      }
      return Promise.resolve(jsonResponse(readyPayload));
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
    });
    fireEvent.change(screen.getByLabelText("Switch college"), {
      target: { value: "t-2" },
    });
    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(
        "You do not have an active membership in this college.",
      );
    });
    expect(screen.getByText("Student Workspace")).toBeInTheDocument();
  });

  it("does not offer self-registration by default", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/auth/me") || url.includes("/auth/refresh")) {
        return Promise.resolve(jsonResponse({ detail: "Unauthenticated" }, 401));
      }
      if (url.includes("/tenants")) {
        return Promise.resolve(jsonResponse([]));
      }
      return Promise.resolve(jsonResponse(readyPayload));
    });

    const { unmount } = render(
      <MemoryRouter initialEntries={["/login"]}>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>,
    );
    await waitFor(() => {
      expect(screen.getByText("Sign in to your campus")).toBeInTheDocument();
    });
    expect(screen.queryByText("Register account")).not.toBeInTheDocument();
    unmount();

    render(
      <MemoryRouter initialEntries={["/register"]}>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>,
    );
    await waitFor(() => {
      expect(
        screen.getByText("Self-registration is unavailable"),
      ).toBeInTheDocument();
    });
  });
});
