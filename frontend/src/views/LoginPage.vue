<script setup lang="ts">
import { reactive, ref } from "vue";
import { useRoute, useRouter } from "vue-router";

import { useAuthStore } from "../stores/auth";

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();
const error = ref("");
const form = reactive({
  tenant_id: "default",
  username: "admin",
  password: "admin123456",
});

async function submit() {
  error.value = "";
  try {
    await auth.login(form);
    const redirect = typeof route.query.redirect === "string" ? route.query.redirect : "/";
    await router.push(redirect);
  } catch (err) {
    error.value = err instanceof Error ? err.message : "登录失败";
  }
}
</script>

<template>
  <div class="login-page">
    <section class="login-panel">
      <div class="login-header">
        <p class="eyebrow">King RAG</p>
        <h1>登录</h1>
      </div>

      <form class="login-form" @submit.prevent="submit">
        <label>
          租户
          <input v-model="form.tenant_id" autocomplete="organization" />
        </label>
        <label>
          账号
          <input v-model="form.username" autocomplete="username" />
        </label>
        <label>
          密码
          <input v-model="form.password" type="password" autocomplete="current-password" />
        </label>

        <p v-if="error" class="error-message">{{ error }}</p>

        <button type="submit" class="primary-button" :disabled="auth.state.loading">
          {{ auth.state.loading ? "登录中" : "登录" }}
        </button>
      </form>
    </section>
  </div>
</template>
