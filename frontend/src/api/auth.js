import { request } from "./client.js";

export function login(email, password) {
  return request("POST", "/auth/login", { email, password });
}

export function logout() {
  return request("POST", "/auth/logout");
}

export function me() {
  return request("GET", "/me");
}
