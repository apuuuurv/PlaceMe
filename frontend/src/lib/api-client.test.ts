import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, apiRequest } from "@/lib/api-client";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

describe("apiRequest session refresh", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("refreshes once and retries a request that failed with 401", async () => {
    let studentCalls = 0;
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.endsWith("/auth/refresh")) {
        return Promise.resolve(jsonResponse({}));
      }
      studentCalls += 1;
      return Promise.resolve(
        studentCalls === 1
          ? jsonResponse({ status: 401, detail: "expired" }, 401)
          : jsonResponse([{ id: "p-1" }]),
      );
    });

    await expect(apiRequest("/students")).resolves.toEqual([{ id: "p-1" }]);
    expect(studentCalls).toBe(2);
    expect(
      fetchMock.mock.calls.filter(([url]) => String(url).endsWith("/auth/refresh")),
    ).toHaveLength(1);
  });

  it("surfaces 401 when the refresh also fails, without looping", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(() =>
        Promise.resolve(jsonResponse({ status: 401, detail: "expired" }, 401)),
      );

    await expect(apiRequest("/students")).rejects.toBeInstanceOf(ApiError);
    expect(fetchMock).toHaveBeenCalledTimes(2); // original + one refresh attempt
  });

  it("never retries auth endpoints", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(() =>
        Promise.resolve(jsonResponse({ status: 401, detail: "nope" }, 401)),
      );

    await expect(apiRequest("/auth/me")).rejects.toBeInstanceOf(ApiError);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});
