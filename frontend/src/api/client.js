const TIMEOUT_MS = 5000;

let onUnauthorized = () => {
  if (window.location.pathname !== "/login") window.location.assign("/login");
};

// AuthContext replaces the default so a lost session goes to /login without a page reload.
export function setUnauthorizedHandler(handler) {
  onUnauthorized = handler;
}

function apiError(status, code, message) {
  return { status, code, message };
}

async function readError(response) {
  try {
    const body = await response.json();
    if (body && body.error && typeof body.error.code === "string") {
      return apiError(response.status, body.error.code, body.error.message ?? "");
    }
  } catch {
    // Not JSON: the Vite proxy answers in plain text when the backend is down.
  }
  return apiError(response.status, "http_error", `The server answered ${response.status}.`);
}

export async function request(method, path, body) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
  let response;
  try {
    response = await fetch("/api" + path, {
      method,
      credentials: "same-origin",
      headers: body === undefined ? {} : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: controller.signal,
    });
  } catch {
    throw controller.signal.aborted
      ? apiError(0, "timeout", "The server did not answer in time.")
      : apiError(0, "network_error", "The server cannot be reached.");
  } finally {
    clearTimeout(timer);
  }

  if (!response.ok) {
    const error = await readError(response);
    // A 401 from the login itself means a wrong password, not a lost session.
    if (response.status === 401 && path !== "/auth/login") onUnauthorized();
    throw error;
  }
  if (response.status === 204) return null;
  return response.json();
}
