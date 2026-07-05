<script setup lang="ts">
import { computed } from "vue";
import { useRouter } from "vue-router";

import { useAuthStore } from "./stores/auth";

const auth = useAuthStore();
const router = useRouter();

const navItems = computed(() => {
  if (!auth.isAuthenticated.value) {
    return [];
  }

  return [
    { to: "/", label: "系统概览", visible: true },
    { to: "/kb", label: "知识库", visible: auth.hasPermission("kb:view") },
    { to: "/chat", label: "知识问答", visible: auth.hasPermission("chat:ask") },
    { to: "/upload", label: "文档上传", visible: auth.hasPermission("document:upload") },
  ].filter((item) => item.visible);
});

async function handleLogout() {
  await auth.logout();
  await router.push({ name: "login" });
}
</script>

<template>
  <main class="app-shell">
    <aside class="sidebar">
      <div class="brand">
        <span class="brand-mark">K</span>
        <div>
          <strong>King RAG</strong>
          <small>企业知识平台</small>
        </div>
      </div>

      <nav v-if="navItems.length > 0" class="nav-list">
        <RouterLink v-for="item in navItems" :key="item.to" :to="item.to">
          {{ item.label }}
        </RouterLink>
      </nav>

      <div v-if="auth.state.user" class="user-panel">
        <span class="label">当前用户</span>
        <strong>{{ auth.state.user.display_name || auth.state.user.username }}</strong>
        <small>{{ auth.state.tenantId }}</small>
        <button type="button" class="text-button" @click="handleLogout">退出登录</button>
      </div>
    </aside>

    <section class="content">
      <RouterView />
    </section>
  </main>
</template>
