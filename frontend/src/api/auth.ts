import { request } from "./client";
import type { CurrentUserResponse, LoginResponse, Permission, Role, User } from "../types";

export interface LoginPayload {
  tenant_id: string;
  username: string;
  password: string;
}

export function login(payload: LoginPayload) {
  return request<LoginResponse>("/api/v1/auth/login", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function logout() {
  return request<{ revoked: boolean }>("/api/v1/auth/logout", {
    method: "POST",
  });
}

export function getCurrentUser() {
  return request<CurrentUserResponse>("/api/v1/auth/me");
}

export function listUsers() {
  return request<User[]>("/api/v1/auth/users");
}

export function listRoles() {
  return request<Role[]>("/api/v1/auth/roles");
}

export function listPermissions() {
  return request<Permission[]>("/api/v1/auth/permissions");
}
