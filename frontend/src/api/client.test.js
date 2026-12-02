import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { request, setUnauthorizedHandler } from "./client.js";

function jsonResponse(status, body) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("request", () => {
  let fetchMock;
  let onUnauthorized;

  beforeEach(() => {
    fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    onUnauthorized = vi.fn();
    setUnauthorizedHandler(onUnauthorized);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("calls /api on the same origin and returns the JSON body", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, [{ desk_id: "a" }]));

    await expect(request("GET", "/desks")).resolves.toEqual([{ desk_id: "a" }]);

    const [url, options] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/desks");
    expect(options.method).toBe("GET");
    expect(options.credentials).toBe("same-origin");
  });

  it("sends a body as JSON", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, {}));

    await request("PATCH", "/desks/a", { pos_x: 1 });

    const [, options] = fetchMock.mock.calls[0];
    expect(options.headers["Content-Type"]).toBe("application/json");
    expect(options.body).toBe('{"pos_x":1}');
  });

  it("returns null for 204", async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }));

    await expect(request("POST", "/auth/logout")).resolves.toBeNull();
  });

  it("maps the API error body to status, code and message", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(409, { error: { code: "position_taken", message: "Position is taken." } }),
    );

    await expect(request("PATCH", "/desks/a", { pos_x: 0, pos_y: 0 })).rejects.toEqual({
      status: 409,
      code: "position_taken",
      message: "Position is taken.",
    });
    expect(onUnauthorized).not.toHaveBeenCalled();
  });

  it("maps a non-JSON error to http_error", async () => {
    fetchMock.mockResolvedValue(new Response("proxy error", { status: 502 }));

    await expect(request("GET", "/desks")).rejects.toMatchObject({ status: 502, code: "http_error" });
  });

  it("maps a network failure to network_error", async () => {
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));

    await expect(request("GET", "/desks")).rejects.toMatchObject({ status: 0, code: "network_error" });
  });

  it("gives up after 5 seconds with timeout", async () => {
    vi.useFakeTimers();
    try {
      fetchMock.mockImplementation(
        (_, options) =>
          new Promise((_resolve, reject) => {
            options.signal.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
          }),
      );

      const pending = request("GET", "/desks");
      const check = expect(pending).rejects.toMatchObject({ status: 0, code: "timeout" });
      await vi.advanceTimersByTimeAsync(5000);
      await check;
    } finally {
      vi.useRealTimers();
    }
  });

  it("a 401 sends the person to the login page", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(401, { error: { code: "unauthorized", message: "Please sign in." } }),
    );

    await expect(request("GET", "/desks")).rejects.toEqual({
      status: 401,
      code: "unauthorized",
      message: "Please sign in.",
    });
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
  });

  it("a 401 from the login itself stays on the form", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(401, { error: { code: "invalid_credentials", message: "Email or password is wrong." } }),
    );

    await expect(request("POST", "/auth/login", { email: "a@b.c", password: "x" })).rejects.toMatchObject({
      code: "invalid_credentials",
    });
    expect(onUnauthorized).not.toHaveBeenCalled();
  });
});
