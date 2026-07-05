<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { useRoute, useRouter } from "vue-router";

import {
  activateKnowledgeBaseVersion,
  disableKnowledgeBase,
  getKnowledgeBase,
  listKnowledgeBaseVersions,
  rollbackKnowledgeBaseVersion,
  updateKnowledgeBase,
} from "../api/kb";
import { useAuthStore } from "../stores/auth";
import type { KnowledgeBaseDetail, KnowledgeBaseVersion } from "../types";

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();

const loading = ref(true);
const saving = ref(false);
const versionSubmitting = ref(false);
const error = ref("");
const success = ref("");
const detail = ref<KnowledgeBaseDetail | null>(null);
const versions = ref<KnowledgeBaseVersion[]>([]);

const form = reactive({
  name: "",
  business_domain: "",
  description: "",
  visibility_scope: "TENANT",
  kb_type: "DOCUMENT",
});

const actionForm = reactive({
  activateReason: "",
  rollbackReason: "",
  disableReason: "",
});

const kbId = computed(() => Number(route.params.kbId));
const canManage = computed(() => auth.hasPermission("kb:manage"));
const canActivateVersion = computed(() => auth.hasPermission("version:activate"));

async function loadDetail() {
  loading.value = true;
  error.value = "";
  try {
    const [detailResponse, versionsResponse] = await Promise.all([
      getKnowledgeBase(kbId.value),
      listKnowledgeBaseVersions(kbId.value),
    ]);
    detail.value = detailResponse.data;
    versions.value = versionsResponse.data;
    form.name = detail.value.name;
    form.business_domain = detail.value.business_domain;
    form.description = detail.value.description;
    form.visibility_scope = detail.value.visibility_scope;
    form.kb_type = detail.value.kb_type;
  } catch (err) {
    error.value = err instanceof Error ? err.message : "加载知识库失败。";
  } finally {
    loading.value = false;
  }
}

async function handleUpdate() {
  if (!detail.value) {
    return;
  }
  saving.value = true;
  error.value = "";
  success.value = "";
  try {
    await updateKnowledgeBase(detail.value.id, {
      name: form.name.trim(),
      business_domain: form.business_domain.trim(),
      description: form.description.trim(),
      visibility_scope: form.visibility_scope,
      kb_type: form.kb_type,
    });
    success.value = "知识库已更新。";
    await loadDetail();
  } catch (err) {
    error.value = err instanceof Error ? err.message : "更新知识库失败。";
  } finally {
    saving.value = false;
  }
}

async function handleActivate() {
  if (!detail.value) {
    return;
  }
  versionSubmitting.value = true;
  error.value = "";
  success.value = "";
  try {
    const response = await activateKnowledgeBaseVersion(detail.value.id, {
      reason: actionForm.activateReason.trim(),
    });
    success.value = `已激活版本 ${response.data.version_no}。`;
    actionForm.activateReason = "";
    await loadDetail();
  } catch (err) {
    error.value = err instanceof Error ? err.message : "激活版本失败。";
  } finally {
    versionSubmitting.value = false;
  }
}

async function handleRollback() {
  if (!detail.value) {
    return;
  }
  versionSubmitting.value = true;
  error.value = "";
  success.value = "";
  try {
    const response = await rollbackKnowledgeBaseVersion(detail.value.id, {
      reason: actionForm.rollbackReason.trim(),
    });
    success.value = `已回滚至版本 ${response.data.version_no}。`;
    actionForm.rollbackReason = "";
    await loadDetail();
  } catch (err) {
    error.value = err instanceof Error ? err.message : "回滚版本失败。";
  } finally {
    versionSubmitting.value = false;
  }
}

async function handleDisable() {
  if (!detail.value) {
    return;
  }
  saving.value = true;
  error.value = "";
  success.value = "";
  try {
    await disableKnowledgeBase(detail.value.id, {
      reason: actionForm.disableReason.trim(),
    });
    success.value = "知识库已禁用。";
    actionForm.disableReason = "";
    await loadDetail();
  } catch (err) {
    error.value = err instanceof Error ? err.message : "禁用知识库失败。";
  } finally {
    saving.value = false;
  }
}

onMounted(async () => {
  if (!Number.isFinite(kbId.value) || kbId.value <= 0) {
    await router.push({ name: "kb-list" });
    return;
  }
  await loadDetail();
});
</script>

<template>
  <div class="page">
    <header class="page-header">
      <div>
        <p class="eyebrow">知识库详情</p>
        <h1>{{ detail?.name || "知识库" }}</h1>
      </div>
      <div class="inline-actions">
        <button type="button" class="secondary-button" @click="router.push({ name: 'kb-list' })">
          返回
        </button>
        <button
          type="button"
          class="secondary-button"
          @click="router.push({ name: 'harness-report', params: { kbId } })"
        >
          测试报告
        </button>
        <button type="button" class="refresh-button" @click="loadDetail">刷新</button>
      </div>
    </header>

    <p v-if="error" class="error-message">{{ error }}</p>
    <p v-if="success" class="success-message">{{ success }}</p>

    <section v-if="detail" class="panel">
      <div class="detail-grid">
        <div class="detail-card">
          <strong>编码</strong>
          <span>{{ detail.code }}</span>
        </div>
        <div class="detail-card">
          <strong>状态</strong>
          <span>{{ detail.status }}</span>
        </div>
        <div class="detail-card">
          <strong>租户</strong>
          <span>{{ detail.tenant_id }}</span>
        </div>
        <div class="detail-card">
          <strong>当前版本</strong>
          <span>{{ detail.active_version || "-" }}</span>
        </div>
        <div class="detail-card">
          <strong>上一版本</strong>
          <span>{{ detail.previous_active_version || "-" }}</span>
        </div>
        <div class="detail-card">
          <strong>可见范围</strong>
          <span>{{ detail.visibility_scope }}</span>
        </div>
        <div class="detail-card">
          <strong>kb_type</strong>
          <span>{{ detail.kb_type }}</span>
        </div>
      </div>
    </section>

    <section v-if="detail && canManage" class="panel">
      <h2 class="section-title">更新元数据</h2>
      <form class="stack-form" @submit.prevent="handleUpdate">
        <div class="form-grid">
          <label>
            <span>名称</span>
            <input v-model="form.name" maxlength="128" required />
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
        </div>
        <label>
          <span>描述</span>
          <textarea v-model="form.description" maxlength="512" />
        </label>
        <div class="inline-actions">
          <button type="submit" class="primary-button" :disabled="saving">
            {{ saving ? "保存中..." : "保存" }}
          </button>
        </div>
      </form>
    </section>

    <section v-if="detail && (canManage || canActivateVersion)" class="panel">
      <h2 class="section-title">版本操作</h2>
      <div class="form-grid">
        <form v-if="canActivateVersion" class="stack-form" @submit.prevent="handleActivate">
          <label>
            <span>激活原因</span>
            <textarea v-model="actionForm.activateReason" maxlength="512" />
          </label>
          <div class="inline-actions">
            <button type="submit" class="primary-button" :disabled="versionSubmitting">
              激活暂存版本
            </button>
          </div>
        </form>

        <form v-if="canActivateVersion" class="stack-form" @submit.prevent="handleRollback">
          <label>
            <span>回滚原因</span>
            <textarea v-model="actionForm.rollbackReason" maxlength="512" />
          </label>
          <div class="inline-actions">
            <button type="submit" class="secondary-button" :disabled="versionSubmitting">
              回滚
            </button>
          </div>
        </form>
      </div>

      <form
        v-if="canManage"
        class="stack-form"
        style="margin-top: 16px"
        @submit.prevent="handleDisable"
      >
        <label>
          <span>禁用原因</span>
          <textarea v-model="actionForm.disableReason" maxlength="512" />
        </label>
        <div class="inline-actions">
          <button type="submit" class="secondary-button" :disabled="saving">禁用</button>
        </div>
      </form>
    </section>

    <section v-if="detail" class="panel">
      <h2 class="section-title">文档列表</h2>
      <div class="table-wrapper">
        <table class="data-table">
          <thead>
            <tr>
              <th>名称</th>
              <th>来源</th>
              <th>状态</th>
              <th>最新版本</th>
              <th>版本信息</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="detail.documents.length === 0">
              <td colspan="5" class="subtle-text">该知识库暂无文档。</td>
            </tr>
            <tr v-for="document in detail.documents" :key="document.id">
              <td>{{ document.name }}</td>
              <td>
                {{ document.source_type }}
                <div class="subtle-text">{{ document.content_type }}</div>
              </td>
              <td>{{ document.status }}</td>
              <td>{{ document.latest_version_id || "-" }}</td>
              <td>
                <div
                  v-for="version in document.versions"
                  :key="version.id"
                  style="margin-bottom: 10px"
                >
                  <strong>v{{ version.version_no }}</strong>
                  <span class="subtle-text">
                    {{ version.file_name }} | {{ version.status }} | {{ version.parse_profile }} | chunks: {{ version.chunk_count }}
                  </span>
                  <div class="subtle-text">
                    FAQ: {{ version.valid_faq_pair_count }}/{{ version.faq_pair_count }}
                    <span v-if="version.faq_summary?.profile_reason"> · {{ version.faq_summary.profile_reason }}</span>
                  </div>
                  <div class="subtle-text" v-if="version.latest_harness_run">
                    harness: {{ version.latest_harness_run.status }} /
                    score: {{ version.latest_harness_run.score }}
                  </div>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <section v-if="detail" class="panel">
      <h2 class="section-title">已发布版本</h2>
      <div class="table-wrapper">
        <table class="data-table">
          <thead>
            <tr>
              <th>版本</th>
              <th>状态</th>
              <th>上一版本</th>
              <th>文档数</th>
              <th>激活时间</th>
              <th>备注</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="versions.length === 0">
              <td colspan="6" class="subtle-text">暂无已发布版本。</td>
            </tr>
            <tr v-for="version in versions" :key="version.id">
              <td>{{ version.version_no }}</td>
              <td>{{ version.status }}</td>
              <td>{{ version.previous_version_no || "-" }}</td>
              <td>{{ version.snapshot_document_count }}</td>
              <td>{{ new Date(version.activated_at).toLocaleString() }}</td>
              <td>{{ version.remark || "-" }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <section v-if="detail" class="panel">
      <h2 class="section-title">审计日志</h2>
      <div class="table-wrapper">
        <table class="data-table">
          <thead>
            <tr>
              <th>操作</th>
              <th>源版本</th>
              <th>目标版本</th>
              <th>操作人</th>
              <th>原因</th>
              <th>时间</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="detail.audits.length === 0">
              <td colspan="6" class="subtle-text">暂无审计记录。</td>
            </tr>
            <tr v-for="audit in detail.audits" :key="audit.id">
              <td>{{ audit.operation }}</td>
              <td>{{ audit.from_version || "-" }}</td>
              <td>{{ audit.to_version || "-" }}</td>
              <td>{{ audit.operator_id }}</td>
              <td>{{ audit.reason || "-" }}</td>
              <td>{{ new Date(audit.created_at).toLocaleString() }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>
