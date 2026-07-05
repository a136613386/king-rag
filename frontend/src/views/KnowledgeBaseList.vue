<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";

import { createKnowledgeBase, listKnowledgeBases } from "../api/kb";
import { useAuthStore } from "../stores/auth";
import type { KnowledgeBaseListItem } from "../types";

const router = useRouter();
const auth = useAuthStore();

const loading = ref(true);
const submitting = ref(false);
const error = ref("");
const success = ref("");
const items = ref<KnowledgeBaseListItem[]>([]);

const form = reactive({
  name: "",
  code: "",
  business_domain: "",
  description: "",
  visibility_scope: "TENANT",
  kb_type: "DOCUMENT",
});

const canManage = computed(() => auth.hasPermission("kb:manage"));

async function loadList() {
  loading.value = true;
  error.value = "";
  try {
    const response = await listKnowledgeBases();
    items.value = response.data;
  } catch (err) {
    error.value = err instanceof Error ? err.message : "加载知识库列表失败。";
  } finally {
    loading.value = false;
  }
}

function resetForm() {
  form.name = "";
  form.code = "";
  form.business_domain = "";
  form.description = "";
  form.visibility_scope = "TENANT";
  form.kb_type = "DOCUMENT";
}

async function handleCreate() {
  submitting.value = true;
  error.value = "";
  success.value = "";
  try {
    const response = await createKnowledgeBase({
      name: form.name.trim(),
      code: form.code.trim(),
      business_domain: form.business_domain.trim(),
      description: form.description.trim(),
      visibility_scope: form.visibility_scope,
      kb_type: form.kb_type,
    });
    success.value = `知识库「${response.data.name}」已创建。`;
    resetForm();
    await loadList();
    await router.push({ name: "kb-detail", params: { kbId: response.data.id } });
  } catch (err) {
    error.value = err instanceof Error ? err.message : "创建知识库失败。";
  } finally {
    submitting.value = false;
  }
}

function openDetail(kbId: number) {
  return router.push({ name: "kb-detail", params: { kbId } });
}

onMounted(loadList);
</script>

<template>
  <div class="page">
    <header class="page-header">
      <div>
        <p class="eyebrow">知识库管理</p>
        <h1>知识库</h1>
      </div>
      <button type="button" class="refresh-button" @click="loadList">刷新</button>
    </header>

    <p v-if="error" class="error-message">{{ error }}</p>
    <p v-if="success" class="success-message">{{ success }}</p>

    <section v-if="canManage" class="panel">
      <h2 class="section-title">创建知识库</h2>
      <form class="form-grid" @submit.prevent="handleCreate">
        <label>
          <span>名称</span>
          <input v-model="form.name" maxlength="128" required />
        </label>
        <label>
          <span>编码</span>
          <input v-model="form.code" maxlength="128" required />
        </label>
        <label>
          <span>业务领域</span>
          <input v-model="form.business_domain" maxlength="128" required />
        </label>
        <label>
          <span>可见范围</span>
          <select v-model="form.visibility_scope">
            <option value="TENANT">租户</option>
            <option value="ROLE">角色</option>
            <option value="USER">用户</option>
          </select>
        </label>
        <label>
          <span>kb_type</span>
          <select v-model="form.kb_type">
            <option value="DOCUMENT">DOCUMENT</option>
            <option value="FAQ">FAQ</option>
            <option value="MIXED">MIXED</option>
          </select>
        </label>
        <label style="grid-column: 1 / -1">
          <span>描述</span>
          <textarea v-model="form.description" maxlength="512" />
        </label>
        <div class="inline-actions" style="grid-column: 1 / -1">
          <button type="submit" class="primary-button" :disabled="submitting">
            {{ submitting ? "创建中..." : "创建" }}
          </button>
        </div>
      </form>
    </section>

    <section class="panel">
      <h2 class="section-title">租户知识库</h2>
      <div class="table-wrapper">
        <table class="data-table">
          <thead>
            <tr>
              <th>名称</th>
              <th>编码</th>
              <th>领域</th>
              <th>kb_type</th>
              <th>状态</th>
              <th>当前版本</th>
              <th>上一版本</th>
              <th>文档数</th>
              <th>更新时间</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="!loading && items.length === 0">
              <td colspan="9" class="subtle-text">当前租户下暂无知识库。</td>
            </tr>
            <tr v-for="item in items" :key="item.id">
              <td>
                <a href="" class="table-link" @click.prevent="openDetail(item.id)">{{ item.name }}</a>
              </td>
              <td><span class="code-badge">{{ item.code }}</span></td>
              <td>{{ item.business_domain }}</td>
              <td><span class="code-badge">{{ item.kb_type }}</span></td>
              <td><span class="status-badge">{{ item.status }}</span></td>
              <td>{{ item.active_version || "-" }}</td>
              <td>{{ item.previous_active_version || "-" }}</td>
              <td>{{ item.document_count }}</td>
              <td>{{ new Date(item.updated_at).toLocaleString() }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>
