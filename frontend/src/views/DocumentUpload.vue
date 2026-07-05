<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";

import { getIndexJob, listIndexJobs, uploadDocument } from "../api/documents";
import { getIndexWorkerHealth } from "../api/health";
import { listKnowledgeBases } from "../api/kb";
import type { IndexJobDetail, IndexJobListItem, IndexWorkerHealth, KnowledgeBaseListItem } from "../types";

const loading = ref(true);
const uploading = ref(false);
const progress = ref(0);
const error = ref("");
const success = ref("");
const knowledgeBases = ref<KnowledgeBaseListItem[]>([]);
const jobs = ref<IndexJobListItem[]>([]);
const workerHealth = ref<IndexWorkerHealth | null>(null);
const selectedKbId = ref<number | null>(null);
const selectedJobId = ref("");
const selectedJob = ref<IndexJobDetail | null>(null);
const file = ref<File | null>(null);
const documentName = ref("");
const contentType = ref("AUTO");
let pollingTimer: number | null = null;

const acceptedTypes = ".pdf,.doc,.docx,.txt,.md,.csv,.xls,.xlsx,.png,.jpg,.jpeg";
const selectedKb = computed(() => knowledgeBases.value.find((item) => item.id === selectedKbId.value) ?? null);
const contentTypeOptions = ["AUTO", "NORMAL_DOCUMENT", "FAQ_DOCUMENT", "TABLE_QA", "RESUME_DOCUMENT"];
const workerStatusClass = computed(() => {
  if (!workerHealth.value) {
    return "";
  }
  return workerHealth.value.status.toLowerCase();
});
const workerStatusText = computed(() => {
  if (!workerHealth.value) {
    return "UNKNOWN";
  }
  return workerHealth.value.status;
});
const workerStatusDetail = computed(() => {
  if (!workerHealth.value) {
    return "索引工作器状态不可用。";
  }
  if (workerHealth.value.status === "OFFLINE") {
    return "索引工作器未运行。上传任务将保持等待状态，直到启动 worker.py。";
  }
  if (workerHealth.value.status === "BUSY") {
    return `正在处理任务 ${workerHealth.value.current_job_id || "-" }，阶段：${workerHealth.value.current_stage || "-"}。`;
  }
  if (workerHealth.value.status === "ERROR") {
    return workerHealth.value.last_error || "工作器报告错误。";
  }
  return `工作器 ${workerHealth.value.worker_id || "-"} 空闲中，等待接收任务。`;
});
const fileSummary = computed(() => {
  if (!file.value) {
    return "";
  }
  const sizeMb = (file.value.size / 1024 / 1024).toFixed(2);
  return `${file.value.name} · ${sizeMb} MB`;
});

function defaultContentTypeForSelectedKb() {
  if (selectedKb.value?.kb_type === "FAQ") {
    return "FAQ_DOCUMENT";
  }
  return "AUTO";
}

async function loadKnowledgeBases() {
  const response = await listKnowledgeBases();
  knowledgeBases.value = response.data;
  if (!selectedKbId.value && response.data.length > 0) {
    selectedKbId.value = response.data[0].id;
  }
  contentType.value = defaultContentTypeForSelectedKb();
}

async function loadJobs() {
  const response = await listIndexJobs(selectedKbId.value ?? undefined);
  jobs.value = response.data;
  if (selectedJobId.value) {
    const exists = response.data.some((item) => item.job_id === selectedJobId.value);
    if (!exists) {
      selectedJobId.value = "";
      selectedJob.value = null;
    }
  }
}

async function loadJobDetail(jobId: string) {
  selectedJobId.value = jobId;
  const response = await getIndexJob(jobId);
  selectedJob.value = response.data;
}

async function loadWorkerHealth() {
  const response = await getIndexWorkerHealth();
  workerHealth.value = response.data;
}

async function refreshPage() {
  loading.value = true;
  error.value = "";
  try {
    await Promise.all([loadKnowledgeBases(), loadJobs(), loadWorkerHealth()]);
    if (selectedJobId.value) {
      await loadJobDetail(selectedJobId.value);
    }
  } catch (err) {
    error.value = err instanceof Error ? err.message : "加载上传页面失败。";
  } finally {
    loading.value = false;
  }
}

function handleFileChange(event: Event) {
  const target = event.target as HTMLInputElement;
  file.value = target.files?.[0] ?? null;
  if (!documentName.value && file.value) {
    documentName.value = file.value.name.replace(/\.[^.]+$/, "");
  }
}

async function handleUpload() {
  if (!selectedKbId.value || !file.value) {
    return;
  }
  uploading.value = true;
  progress.value = 0;
  error.value = "";
  success.value = "";
  try {
    const response = await uploadDocument(
      {
        kbId: selectedKbId.value,
        file: file.value,
        documentName: documentName.value,
        contentType: contentType.value,
      },
      (percent) => {
        progress.value = percent;
      },
    );
    success.value = `上传已接受。任务 ${response.data.job_id} 等待索引处理。`;
    await loadJobs();
    await loadJobDetail(response.data.job_id);
    file.value = null;
    documentName.value = "";
    contentType.value = defaultContentTypeForSelectedKb();
    progress.value = 100;
  } catch (err) {
    error.value = err instanceof Error ? err.message : "上传失败。";
  } finally {
    uploading.value = false;
  }
}

function startPolling() {
  stopPolling();
  pollingTimer = window.setInterval(async () => {
    try {
      await Promise.all([loadJobs(), loadWorkerHealth()]);
      if (selectedJobId.value) {
        await loadJobDetail(selectedJobId.value);
      }
    } catch {
      // keep latest visible state
    }
  }, 4000);
}

function stopPolling() {
  if (pollingTimer !== null) {
    window.clearInterval(pollingTimer);
    pollingTimer = null;
  }
}

watch(selectedKbId, async () => {
  if (loading.value) {
    return;
  }
  selectedJobId.value = "";
  selectedJob.value = null;
  contentType.value = defaultContentTypeForSelectedKb();
  await loadJobs();
});

onMounted(async () => {
  await refreshPage();
  startPolling();
});

onBeforeUnmount(() => {
  stopPolling();
});
</script>

<template>
  <div class="page">
    <header class="page-header">
      <div>
        <p class="eyebrow">文档管理</p>
        <h1>文档上传</h1>
      </div>
      <button type="button" class="refresh-button" @click="refreshPage">刷新</button>
    </header>

    <p v-if="error" class="error-message">{{ error }}</p>
    <p v-if="success" class="success-message">{{ success }}</p>

    <section class="panel">
      <h2 class="section-title">索引工作器</h2>
      <div class="detail-grid worker-health-grid">
        <div class="detail-card">
          <strong>状态</strong>
          <span><span class="status-badge" :class="workerStatusClass">{{ workerStatusText }}</span></span>
        </div>
        <div class="detail-card">
          <strong>工作器 ID</strong>
          <span>{{ workerHealth?.worker_id || "-" }}</span>
        </div>
        <div class="detail-card">
          <strong>最后心跳</strong>
          <span>{{ workerHealth?.last_heartbeat_at ? new Date(workerHealth.last_heartbeat_at).toLocaleString() : "-" }}</span>
        </div>
      </div>
      <p class="subtle-text">{{ workerStatusDetail }}</p>
      <p v-if="workerHealth?.status === 'OFFLINE'" class="subtle-text">
        手动启动：<code>python worker.py</code>
      </p>
    </section>

    <section class="panel">
      <h2 class="section-title">创建上传任务</h2>
      <form class="stack-form" @submit.prevent="handleUpload">
        <div class="form-grid">
          <label>
            <span>知识库</span>
            <select v-model="selectedKbId">
              <option v-for="item in knowledgeBases" :key="item.id" :value="item.id">
                {{ item.name }} ({{ item.code }})
              </option>
            </select>
          </label>
          <label>
            <span>文档名称</span>
            <input v-model="documentName" maxlength="255" placeholder="可选的逻辑名称" />
          </label>
          <label>
            <span>content_type</span>
            <select v-model="contentType">
              <option v-for="item in contentTypeOptions" :key="item" :value="item">{{ item }}</option>
            </select>
          </label>
        </div>

        <label>
          <span>选择文件</span>
          <input :accept="acceptedTypes" type="file" @change="handleFileChange" />
        </label>

        <p class="subtle-text">
          支持格式：PDF、DOC、DOCX、TXT、MD、CSV、XLS、XLSX、PNG、JPG、JPEG，最大 100MB。
        </p>
        <p v-if="fileSummary" class="subtle-text">{{ fileSummary }}</p>

        <div v-if="uploading || progress > 0" class="progress-track">
          <div class="progress-fill" :style="{ width: `${progress}%` }"></div>
        </div>

        <div class="inline-actions">
          <button
            type="submit"
            class="primary-button"
            :disabled="uploading || !selectedKbId || !file"
          >
            {{ uploading ? "上传中..." : "开始上传" }}
          </button>
          <span v-if="selectedKb" class="code-badge">{{ selectedKb.business_domain }}</span>
          <span v-if="selectedKb" class="code-badge">{{ selectedKb.kb_type }}</span>
        </div>
      </form>
    </section>

    <section class="upload-layout">
      <div class="panel">
        <h2 class="section-title">最近任务</h2>
        <div class="table-wrapper">
          <table class="data-table">
            <thead>
              <tr>
                <th>任务 ID</th>
                <th>文档</th>
                <th>状态</th>
                <th>当前阶段</th>
                <th>更新时间</th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="!loading && jobs.length === 0">
                <td colspan="5" class="subtle-text">当前视图下暂无上传任务。</td>
              </tr>
              <tr
                v-for="job in jobs"
                :key="job.job_id"
                class="clickable-row"
                @click="loadJobDetail(job.job_id)"
              >
                <td>{{ job.job_id }}</td>
                <td>
                  <strong>{{ job.document_name }}</strong>
                  <div class="subtle-text">{{ job.file_name }}</div>
                  <div class="subtle-text">{{ job.content_type }} / {{ job.parse_profile }}</div>
                  <div class="subtle-text">FAQ {{ job.valid_faq_pair_count }}/{{ job.faq_pair_count }}</div>
                </td>
                <td><span class="status-badge">{{ job.status }}</span></td>
                <td>{{ job.current_stage }}</td>
                <td>{{ new Date(job.updated_at).toLocaleString() }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div class="panel">
        <h2 class="section-title">任务详情</h2>
        <div v-if="!selectedJob" class="subtle-text">选择任务以查看阶段详情。</div>
        <div v-else class="stack-form">
          <div class="detail-grid">
            <div class="detail-card">
              <strong>文档</strong>
              <span>{{ selectedJob.document_name }}</span>
            </div>
            <div class="detail-card">
              <strong>状态</strong>
              <span>{{ selectedJob.status }}</span>
            </div>
            <div class="detail-card">
              <strong>当前阶段</strong>
              <span>{{ selectedJob.current_stage }}</span>
            </div>
            <div class="detail-card">
              <strong>content_type</strong>
              <span>{{ selectedJob.content_type }}</span>
            </div>
            <div class="detail-card">
              <strong>parse_profile</strong>
              <span>{{ selectedJob.parse_profile }}</span>
            </div>
            <div class="detail-card">
              <strong>FAQ</strong>
              <span>{{ selectedJob.valid_faq_pair_count }}/{{ selectedJob.faq_pair_count }}</span>
            </div>
          </div>

          <p v-if="selectedJob.error_message" class="error-message">
            {{ selectedJob.error_code || "任务错误" }}: {{ selectedJob.error_message }}
          </p>

          <div class="table-wrapper">
            <table class="data-table">
              <thead>
                <tr>
                  <th>阶段</th>
                  <th>状态</th>
                  <th>重试次数</th>
                  <th>开始时间</th>
                  <th>完成时间</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="stage in selectedJob.stages" :key="stage.stage_name">
                  <td>{{ stage.stage_name }}</td>
                  <td><span class="status-badge">{{ stage.status }}</span></td>
                  <td>{{ stage.retry_count }}</td>
                  <td>{{ stage.started_at ? new Date(stage.started_at).toLocaleString() : "-" }}</td>
                  <td>{{ stage.finished_at ? new Date(stage.finished_at).toLocaleString() : "-" }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </section>
  </div>
</template>
