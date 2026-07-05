import { computed, reactive } from "vue";

import { getCurrentUser, login as loginApi, logout as logoutApi } from "../api/auth";
import { AUTH_TOKEN_KEY } from "../api/client";
import type { CurrentUserResponse, User } from "../types";

interface AuthState {
  token: string;
  user: User | null;
  tenantId: string;
  roleCodes: string[];
  permissionCodes: string[];
  loading: boolean;
}

const state = reactive<AuthState>({
  token: localStorage.getItem(AUTH_TOKEN_KEY) || "",
  user: null,
  tenantId: "",
  roleCodes: [],
  permissionCodes: [],
  loading: false,
});

function applyCurrentUser(data: CurrentUserResponse) {
  state.user = data.user;
  state.tenantId = data.tenant_id;
  state.roleCodes = data.role_codes;
  state.permissionCodes = data.permission_codes;
}

function clearAuth() {
  state.token = "";
  state.user = null;
  state.tenantId = "";
  state.roleCodes = [];
  state.permissionCodes = [];
  localStorage.removeItem(AUTH_TOKEN_KEY);
}

export function useAuthStore() {
  async function login(payload: { tenant_id: string; username: string; password: string }) {
    state.loading = true;
    try {
      const response = await loginApi(payload);
      state.token = response.data.access_token;
      localStorage.setItem(AUTH_TOKEN_KEY, response.data.access_token);
      state.user = response.data.user;
      state.tenantId = response.data.user.tenant_id;
      state.roleCodes = response.data.roles;
      state.permissionCodes = response.data.permissions;
    } finally {
      state.loading = false;
    }
  }

  async function loadCurrentUser() {
    if (!state.token) {
      clearAuth();
      return false;
    }
    state.loading = true;
    try {
      const response = await getCurrentUser();
      applyCurrentUser(response.data);
      return true;
    } catch {
      clearAuth();
      return false;
    } finally {
      state.loading = false;
    }
  }

  async function logout() {
    try {
      if (state.token) {
        await logoutApi();
      }
    } finally {
      clearAuth();
    }
  }

  function hasPermission(permissionCode: string) {
    return state.permissionCodes.includes(permissionCode);
  }

  return {
    state,
    isAuthenticated: computed(() => Boolean(state.token)),
    login,
    logout,
    loadCurrentUser,
    hasPermission,
  };
}
