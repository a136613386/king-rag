<script setup lang="ts">
import { onMounted, ref } from "vue";

import { API_BASE_URL } from "../api/client";
import { getDependencyHealth, getLiveHealth } from "../api/health";
import type { DependencyCheck, LiveHealth } from "../types";

const loading = ref(true);
const error = ref("");
const live = ref<LiveHealth | null>(null);
const checks = ref<DependencyCheck[]>([]);

async function loadHealth() {
  loading.value = true;
  error.value = "";
  try {
    const [liveResponse, dependencyResponse] = await Promise.all([
      getLiveHealth(),
      getDependencyHealth(),
    ]);
    live.value = liveResponse.data;
    checks.value = dependencyResponse.data.checks;
  } catch (err) {
    error.value = err instanceof Error ? err.message : "健康检查请求失败";
  } finally {
    loading.value = false;
  }
}

onMounted(loadHealth);
</script>

<template>
  <div class="page">
    <header class="page-header">
      <div>
        <p class="eyebrow">平台基础</p>
        <h1>系统概览</h1>
      </div>
      <button type="button" class="refresh-button" @click="loadHealth">刷新</button>
    </header>

    <section class="status-panel">
      <div>
        <span class="label">API 地址</span>
        <strong>{{ API_BASE_URL }}</strong>
      </div>
      <div>
        <span class="label">服务状态</span>
        <strong>{{ live?.status ?? (loading ? "checking" : "unknown") }}</strong>
      </div>
      <div>
        <span class="label">环境</span>
        <strong>{{ live?.environment ?? "-" }}</strong>
      </div>
      <div>
        <span class="label">版本</span>
        <strong>{{ live?.version ?? "-" }}</strong>
      </div>
    </section>

    <p v-if="error" class="error-message">{{ error }}</p>

    <section class="dependency-section">
      <h2>依赖预检</h2>
      <div class="dependency-grid">
        <article v-for="item in checks" :key="item.name" class="dependency-item">
          <div class="dependency-title">
            <strong>{{ item.name }}</strong>
            <span :class="['status-badge', item.status]">{{ item.status }}</span>
          </div>
          <p>{{ item.detail || "连接正常" }}</p>
          <small>耗时：{{ item.latency_ms ?? "-" }} ms</small>
        </article>
      </div>
    </section>
  </div>
</template>
