import { request } from "./client.js";

export function listDesks() {
  return request("GET", "/desks");
}

export function deskHistory(deskId, hours = 24, limit = 50) {
  // Desk ids are MAC addresses; encoding keeps the colons out of the path syntax.
  return request("GET", `/desks/${encodeURIComponent(deskId)}/history?hours=${hours}&limit=${limit}`);
}

export function listErrors() {
  return request("GET", "/errors?open=true");
}

export function acknowledgeError(errorId) {
  return request("POST", `/errors/${errorId}/acknowledge`);
}

export function claimDesk(deskId) {
  return request("POST", `/desks/${encodeURIComponent(deskId)}/claim`);
}

export function releaseDesk(deskId) {
  return request("DELETE", `/desks/${encodeURIComponent(deskId)}/claim`);
}

// The saved sitting and standing heights are the desk presets of the signed-in user.
export function savePreferences(preferences) {
  return request("PATCH", "/me/preferences", preferences);
}
