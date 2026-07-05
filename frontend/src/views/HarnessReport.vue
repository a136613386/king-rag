<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { useRoute, useRouter } from "vue-router";

import {
  createHarnessRun,
  getHarnessRun,
  listHarnessEvalCases,
  listHarnessRuns,
  overrideHarnessRun,
} from "../api/kb";
import { useAuthStore } from "../stores/auth";
import type { HarnessEvalCase, HarnessRun } from "../types";

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();

const loading = ref(true);
const running = ref(false);
const overriding = ref(false);
const error = ref("");
const success = ref("");
const runs = ref<HarnessRun[]>([]);
const cases = ref<HarnessEvalCase[]>([]);
const selectedRun = ref<HarnessRun | null>(null);

const runForm = reactive({
  candidate_version: "",
  baseline_version: "",
  gate_policy: "standard",
  top_k: 5,
  seed_smoke_if_empty: true,
});

const overrideForm = reactive({
  reason: "",
});

const kbId = computed(() => Number(route.params.kbId));
const canRunHarness = computed(() => auth.hasPermission("version:activate"));
const versionContext = computed(() => selectedRun.value?.version_context ?? {});
const stageRows = computed(() => {
  const stages = selectedRun.value?.stage_results ?? {};
  return Object.entries(stages).map(([name, value]) => ({
    name,
    data: asRecord(value),
  }));
});
const caseRows = computed(() => selectedRun.value?.case_results ?? []);

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value) ? (value as Record<string, unknown>) : {};
}

function formatValue(value: unknown) {
  if (Array.isArray(value)) {
    return value.length ? value.join(", ") : "-";
  }
  if (value === null || value === undefined || value === "") {
    return "-";
  }
  if (typeof value === "object") {
    return JSON.stringify(value);
  }
  return String(value);
}

function stageStatus(value: Record<string, unknown>) {
  return formatValue(value.status);
}

function caseMetric(item: Record<string, unknown>, side: "baseline" | "candidate", key: string) {
  return asRecord(item[side])[key] as string | number | undefined;
}

function casePassed(item: Record<string, unknown>) {
  return item.passed ? "通过" : "未通过";
}

function formatPercent(value: string | number) {
  const num = Number(value);
  if (!Number.isFinite(num)) {
    return "-";
  }
  return `${(num * 100).toFixed(1)}%`;
}

async function loadData(runId?: number) {
  loading.value = true;
  error.value = "";
  try {
    const [runResponse, caseResponse] = await Promise.all([
      listHarnessRuns(kbId.value),
      listHarnessEvalCases(kbId.value),
    ]);
    runs.value = runResponse.data;
    cases.value = caseResponse.data;
    if (runId) {
      selectedRun.value = (await getHarnessRun(kbId.value, runId)).data;
    } else {
      selectedRun.value = runs.value[0] || null;
    }
  } catch (err) {
    error.value = err instanceof Error ? err.message : "加载测试报告失败。";
  } finally {
    loading.value = false;
  }
}

async function handleRunHarness() {
  running.value = true;
  error.value = "";
  success.value = "";
  try {
    const response = await createHarnessRun(kbId.value, {
      candidate_version: runForm.candidate_version.trim() || null,
      baseline_version: runForm.baseline_version.trim() || null,
      gate_policy: runForm.gate_policy,
      top_k: Number(runForm.top_k),
      seed_smoke_if_empty: runForm.seed_smoke_if_empty,
    });
    selectedRun.value = response.data;
    success.value = `测试运行${response.data.status}。`;
    await loadData(response.data.id);
  } catch (err) {
    error.value = err instanceof Error ? err.message : "运行测试失败。";
  } finally {
    running.value = false;
  }
}

async function handleOverride() {
  if (!selectedRun.value) {
    return;
  }
  overriding.value = true;
  error.value = "";
  success.value = "";
  try {
    const response = await overrideHarnessRun(kbId.value, selectedRun.value.id, {
      reason: overrideForm.reason.trim(),
    });
    selectedRun.value = response.data;
    overrideForm.reason = "";
    success.value = "测试覆盖已记录。";
    await loadData(response.data.id);
  } catch (err) {
    error.value = err instanceof Error ? err.message : "记录覆盖失败。";
  } finally {
    overriding.value = false;
  }
}

onMounted(async () => {
  if (!Number.isFinite(kbId.value) || kbId.value <= 0) {
    await router.push({ name: "kb-list" });
    return;
  }
  await loadData();
});
</script>

<template>
  <div class="page">
    <header class="page-header">
      <div>
        <p class="eyebrow">测试报告</p>
        <h1>回归测试门禁</h1>
      </div>
      <div class="inline-actions">
        <button type="button" class="secondary-button" @click="router.push({ name: 'kb-detail', params: { kbId } })">
          返回
        </button>
        <button type="button" class="refresh-button" @click="loadData()">刷新</button>
      </div>
    </header>

    <p v-if="error" class="error-message">{{ error }}</p>
    <p v-if="success" class="success-message">{{ success }}</p>

    <section v-if="canRunHarness" class="panel">
      <h2 class="section-title">运行测试</h2>
      <form class="stack-form" @submit.prevent="handleRunHarness">
        <div class="form-grid">
          <label>
            <span>候选版本</span>
            <input v-model="runForm.candidate_version" placeholder="自动下一版本" maxlength="64" />
          </label>
          <label>
            <span>基线版本</span>
            <input v-model="runForm.baseline_version" placeholder="当前激活版本" maxlength="64" />
          </label>
          <label>
            <span>门禁策略</span>
            <select v-model="runForm.gate_policy">
              <option value="financial_strict">金融严格</option>
              <option value="standard">标准</option>
              <option value="smoke">冒烟测试</option>
            </select>
          </label>
          <label>
            <span>Top K</span>
            <input v-model.number="runForm.top_k" type="number" min="1" max="20" />
          </label>
        </div>
        <label class="inline-check">
          <input v-model="runForm.seed_smoke_if_empty" type="checkbox" />
          <span>为空时自动创建冒烟测试集</span>
        </label>
        <div class="inline-actions">
          <button type="submit" class="primary-button" :disabled="running">
            {{ running ? "运行中..." : "运行测试" }}
          </button>
        </div>
      </form>
    </section>

    <section class="panel">
      <h2 class="section-title">最新结果</h2>
      <p v-if="loading" class="subtle-text">加载中...</p>
      <p v-else-if="!selectedRun" class="subtle-text">暂无测试运行记录。</p>
      <div v-else>
        <div class="detail-grid">
          <div class="detail-card">
            <strong>状态</strong>
            <span>{{ selectedRun.status }}</span>
          </div>
          <div class="detail-card">
            <strong>策略</strong>
            <span>{{ selectedRun.gate_policy }}</span>
          </div>
          <div class="detail-card">
            <strong>候选版本</strong>
            <span>{{ selectedRun.candidate_version || "-" }}</span>
          </div>
          <div class="detail-card">
            <strong>基线版本</strong>
            <span>{{ selectedRun.baseline_version || "-" }}</span>
          </div>
          <div class="detail-card">
            <strong>测试用例</strong>
            <span>{{ selectedRun.passed_case_count }} / {{ selectedRun.total_case_count }}</span>
          </div>
          <div class="detail-card">
            <strong>权限泄漏</strong>
            <span>{{ selectedRun.permission_leakage_count }}</span>
          </div>
        </div>

        <div class="table-wrapper" style="margin-top: 16px">
          <table class="data-table">
            <thead>
              <tr>
                <th>召回率@K</th>
                <th>MRR@K</th>
                <th>来源命中</th>
                <th>答案正确性</th>
                <th>召回变化</th>
                <th>MRR 变化</th>
                <th>来源变化</th>
                <th>答案变化</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>{{ formatPercent(selectedRun.recall_at_k) }}</td>
                <td>{{ formatPercent(selectedRun.mrr_at_k) }}</td>
                <td>{{ formatPercent(selectedRun.source_hit_at_k) }}</td>
                <td>{{ formatPercent(selectedRun.answer_correctness) }}</td>
                <td>{{ formatPercent(selectedRun.recall_delta) }}</td>
                <td>{{ formatPercent(selectedRun.mrr_delta) }}</td>
                <td>{{ formatPercent(selectedRun.source_hit_delta) }}</td>
                <td>{{ formatPercent(selectedRun.answer_correctness_delta) }}</td>
              </tr>
            </tbody>
          </table>
        </div>

        <div class="table-wrapper" style="margin-top: 16px">
          <table class="data-table">
            <thead>
              <tr>
                <th>active_version</th>
                <th>baseline_version</th>
                <th>candidate_version</th>
                <th>baseline_document_version_ids</th>
                <th>candidate_document_version_ids</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>{{ formatValue(versionContext.active_version) }}</td>
                <td>{{ formatValue(versionContext.baseline_version) }}</td>
                <td>{{ formatValue(versionContext.candidate_version) }}</td>
                <td>{{ formatValue(versionContext.baseline_document_version_ids) }}</td>
                <td>{{ formatValue(versionContext.candidate_document_version_ids) }}</td>
              </tr>
            </tbody>
          </table>
        </div>

        <div class="table-wrapper" style="margin-top: 16px">
          <table class="data-table">
            <thead>
              <tr>
                <th>Stage</th>
                <th>Status</th>
                <th>Document Versions</th>
                <th>Failed Reasons</th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="stageRows.length === 0">
                <td colspan="4" class="subtle-text">暂无阶段结果。</td>
              </tr>
              <tr v-for="stage in stageRows" :key="stage.name">
                <td>{{ stage.name }}</td>
                <td>{{ stageStatus(stage.data) }}</td>
                <td>{{ formatValue(stage.data.document_version_ids) }}</td>
                <td>{{ formatValue(stage.data.failed_reasons || stage.data.blocking_reasons || stage.data.warnings) }}</td>
              </tr>
            </tbody>
          </table>
        </div>

        <div class="table-wrapper" style="margin-top: 16px">
          <table class="data-table">
            <thead>
              <tr>
                <th>Case ID</th>
                <th>Severity</th>
                <th>Result</th>
                <th>Recall</th>
                <th>Source Hit</th>
                <th>Answer Correctness</th>
                <th>Permission Leakage</th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="caseRows.length === 0">
                <td colspan="7" class="subtle-text">暂无 case 明细。</td>
              </tr>
              <tr v-for="item in caseRows" :key="String(item.case_id)">
                <td>{{ formatValue(item.case_id) }}</td>
                <td>{{ formatValue(item.severity) }}</td>
                <td>{{ casePassed(item) }}</td>
                <td>{{ formatPercent(caseMetric(item, 'candidate', 'recall_at_k') || 0) }}</td>
                <td>{{ formatPercent(caseMetric(item, 'candidate', 'source_hit_at_k') || 0) }}</td>
                <td>{{ formatPercent(caseMetric(item, 'candidate', 'answer_correctness') || 0) }}</td>
                <td>{{ formatValue(item.permission_leakage_count) }}</td>
              </tr>
            </tbody>
          </table>
        </div>

        <p v-if="selectedRun.failed_reasons.length" class="error-message">
          失败原因：{{ selectedRun.failed_reasons.join(", ") }}
        </p>

        <form
          v-if="canRunHarness && selectedRun.override_allowed && !selectedRun.override_reason"
          class="stack-form"
          style="margin-top: 16px"
          @submit.prevent="handleOverride"
        >
          <label>
            <span>覆盖原因</span>
            <textarea v-model="overrideForm.reason" maxlength="512" required />
          </label>
          <div class="inline-actions">
            <button type="submit" class="secondary-button" :disabled="overriding">
              记录覆盖
            </button>
          </div>
        </form>
        <p v-if="selectedRun.override_reason" class="success-message">
          覆盖原因：{{ selectedRun.override_reason }}
        </p>
      </div>
    </section>

    <section class="panel">
      <h2 class="section-title">运行记录</h2>
      <div class="table-wrapper">
        <table class="data-table">
          <thead>
            <tr>
              <th>ID</th>
              <th>状态</th>
              <th>候选版本</th>
              <th>策略</th>
              <th>用例</th>
              <th>时间</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="runs.length === 0">
              <td colspan="6" class="subtle-text">暂无运行记录。</td>
            </tr>
            <tr v-for="run in runs" :key="run.id" @click="selectedRun = run">
              <td>#{{ run.id }}</td>
              <td>{{ run.status }}</td>
              <td>{{ run.candidate_version || "-" }}</td>
              <td>{{ run.gate_policy }}</td>
              <td>{{ run.passed_case_count }} / {{ run.total_case_count }}</td>
              <td>{{ new Date(run.created_at).toLocaleString() }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <section class="panel">
      <h2 class="section-title">测试用例</h2>
      <div class="table-wrapper">
        <table class="data-table">
          <thead>
            <tr>
              <th>用例 ID</th>
              <th>领域</th>
              <th>严重程度</th>
              <th>查询</th>
              <th>启用</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="cases.length === 0">
              <td colspan="5" class="subtle-text">暂无测试用例。</td>
            </tr>
            <tr v-for="item in cases" :key="item.id">
              <td>{{ item.case_id }}</td>
              <td>{{ item.business_domain || "-" }}</td>
              <td>{{ item.severity }}</td>
              <td>{{ item.query }}</td>
              <td>{{ item.is_active ? "是" : "否" }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>
