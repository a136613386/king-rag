<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from "vue";

import { askChat, createChatSocketUrl } from "../api/chat";
import { AUTH_TOKEN_KEY } from "../api/client";
import { useAuthStore } from "../stores/auth";
import type { ChatResponse, ChatSource, KnowledgeBaseListItem } from "../types";
import { listKnowledgeBases } from "../api/kb";

interface ChatMessage {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  status: string;
  traceId: string;
  sessionId: string;
  intent: string;
  route: string;
  confidence: number | null;
  refusalReason: string;
  rewrittenQuery: string;
  queryVariants: string[];
  sources: ChatSource[];
}

const auth = useAuthStore();
const loading = ref(true);
const submitting = ref(false);
const streaming = ref(false);
const error = ref("");
const success = ref("");
const query = ref("");
const sessionId = ref("");
const enableDebug = ref(true);
const useStreaming = ref(true);
const selectedKbIds = ref<number[]>([]);
const knowledgeBases = ref<KnowledgeBaseListItem[]>([]);
const messages = ref<ChatMessage[]>([
  {
    id: "welcome",
    role: "system",
    content: "请输入知识问题，系统会根据当前可访问知识库返回答案和来源。",
    status: "",
    traceId: "",
    sessionId: "",
    intent: "",
    route: "",
    confidence: null,
    refusalReason: "",
    rewrittenQuery: "",
    queryVariants: [],
    sources: [],
  },
]);
let socket: WebSocket | null = null;

const selectedKbSummary = computed(() => {
  if (selectedKbIds.value.length === 0) {
    return "未指定知识库时，将按当前租户下可访问的 ACTIVE 知识库检索。";
  }
  return `已选 ${selectedKbIds.value.length} 个知识库。`;
});

async function loadKnowledgeBases() {
  const response = await listKnowledgeBases();
  knowledgeBases.value = response.data;
}

function pushMessage(message: ChatMessage) {
  messages.value = [...messages.value, message];
}

function updateAssistantMessage(id: string, patch: Partial<ChatMessage>) {
  messages.value = messages.value.map((item) => (item.id === id ? { ...item, ...patch } : item));
}

async function scrollToBottom() {
  await nextTick();
  const el = document.querySelector(".chat-log");
  if (el) {
    el.scrollTop = el.scrollHeight;
  }
}

function closeSocket() {
  if (socket) {
    socket.close();
    socket = null;
  }
  streaming.value = false;
}

async function submitQuestion() {
  const text = query.value.trim();
  if (!text) {
    return;
  }

  error.value = "";
  success.value = "";
  const userMessage: ChatMessage = {
    id: crypto.randomUUID(),
    role: "user",
    content: text,
    status: "",
    traceId: "",
    sessionId: sessionId.value,
    intent: "",
    route: "",
    confidence: null,
    refusalReason: "",
    rewrittenQuery: "",
    queryVariants: [],
    sources: [],
  };
  pushMessage(userMessage);
  query.value = "";

  const assistantId = crypto.randomUUID();
  pushMessage({
    id: assistantId,
    role: "assistant",
    content: "",
    status: "thinking",
    traceId: "",
    sessionId: "",
    intent: "",
    route: "",
    confidence: null,
    refusalReason: "",
    rewrittenQuery: "",
    queryVariants: [],
    sources: [],
  });
  submitting.value = true;

  try {
    if (useStreaming.value) {
      await submitStreamingQuestion(assistantId, text);
    } else {
      const response = await askChat({
        query: text,
        kb_ids: selectedKbIds.value.length > 0 ? selectedKbIds.value : null,
        session_id: sessionId.value || null,
        stream: false,
        debug: enableDebug.value,
      });
      applyChatResponse(assistantId, response.data);
    }
  } catch (err) {
    updateAssistantMessage(assistantId, {
      status: "error",
      content: err instanceof Error ? err.message : "知识问答失败。",
    });
    error.value = err instanceof Error ? err.message : "知识问答失败。";
  } finally {
    submitting.value = false;
    await scrollToBottom();
  }
}

function applyChatResponse(messageId: string, response: ChatResponse) {
  sessionId.value = response.session_id;
  updateAssistantMessage(messageId, {
    status: response.refusal_reason ? "refused" : "done",
    content: response.answer,
    traceId: response.trace_id,
    sessionId: response.session_id,
    intent: response.intent,
    route: response.route,
    confidence: response.confidence,
    refusalReason: response.refusal_reason,
    rewrittenQuery: response.rewritten_query,
    queryVariants: response.query_variants,
    sources: response.sources,
  });
  success.value = response.refusal_reason ? `已返回：${response.refusal_reason}` : "回答已生成。";
}

async function submitStreamingQuestion(messageId: string, text: string) {
  closeSocket();
  const token = localStorage.getItem(AUTH_TOKEN_KEY) || "";
  if (!token) {
    throw new Error("未找到登录令牌。");
  }

  socket = new WebSocket(createChatSocketUrl(token));
  const payload = {
    query: text,
    kb_ids: selectedKbIds.value.length > 0 ? selectedKbIds.value : null,
    session_id: sessionId.value || null,
    stream: true,
    debug: enableDebug.value,
  };

  streaming.value = true;
  let completed = false;
  await new Promise<void>((resolve, reject) => {
    if (!socket) {
      reject(new Error("WebSocket 未初始化。"));
      return;
    }

    socket.onopen = () => {
      socket?.send(JSON.stringify(payload));
    };

    socket.onmessage = (event) => {
      const data = JSON.parse(String(event.data)) as Record<string, unknown>;
      const type = String(data.type || "");
      if (type === "status") {
        updateAssistantMessage(messageId, { status: String(data.message || "streaming") });
        return;
      }
      if (type === "token") {
        const content = String(data.content || "");
        const current = messages.value.find((item) => item.id === messageId)?.content || "";
        updateAssistantMessage(messageId, {
          content: `${current}${content}`,
          status: "streaming",
        });
        return;
      }
      if (type === "start") {
        sessionId.value = String(data.session_id || sessionId.value);
        updateAssistantMessage(messageId, {
          traceId: String(data.trace_id || ""),
          sessionId: String(data.session_id || ""),
          status: "started",
        });
        return;
      }
      if (type === "end") {
        const response = data.data as ChatResponse;
        applyChatResponse(messageId, response);
        completed = true;
        closeSocket();
        resolve();
        return;
      }
      if (type === "error") {
        const message = String(data.message || "WebSocket error");
        updateAssistantMessage(messageId, { status: "error", content: message });
        completed = true;
        closeSocket();
        reject(new Error(message));
      }
    };

    socket.onerror = () => {
      closeSocket();
      reject(new Error("WebSocket 连接失败。"));
    };

    socket.onclose = () => {
      streaming.value = false;
      if (!completed) {
        reject(new Error("WebSocket 连接已关闭。"));
      }
    };
  });
}

function toggleKbId(kbId: number) {
  const next = new Set(selectedKbIds.value);
  if (next.has(kbId)) {
    next.delete(kbId);
  } else {
    next.add(kbId);
  }
  selectedKbIds.value = Array.from(next.values());
}

onBeforeUnmount(() => {
  closeSocket();
});

onMounted(() => {
  loading.value = true;
  loadKnowledgeBases()
    .catch((err) => {
      error.value = err instanceof Error ? err.message : "知识库列表加载失败。";
    })
    .finally(() => {
      loading.value = false;
    });
});
</script>

<template>
  <div class="page chat-page">
    <header class="page-header">
      <div>
        <p class="eyebrow">知识问答</p>
        <h1>知识问答</h1>
      </div>
      <div class="inline-actions">
        <button type="button" class="secondary-button" @click="closeSocket">停止流式传输</button>
      </div>
    </header>

    <p v-if="error" class="error-message">{{ error }}</p>
    <p v-if="success" class="success-message">{{ success }}</p>

    <section class="panel chat-toolbar">
      <div class="chat-switches">
        <label class="switch-item">
          <input v-model="useStreaming" type="checkbox" />
          <span>流式传输</span>
        </label>
        <label class="switch-item">
          <input v-model="enableDebug" type="checkbox" />
          <span>调试追踪</span>
        </label>
      </div>
      <div class="subtle-text">{{ selectedKbSummary }}</div>
    </section>

    <section class="chat-layout">
      <aside class="panel chat-sidebar">
        <h2 class="section-title">知识库</h2>
        <div class="stack-form">
          <label v-for="kb in knowledgeBases" :key="kb.id" class="switch-item kb-switch">
            <input :checked="selectedKbIds.includes(kb.id)" type="checkbox" @change="toggleKbId(kb.id)" />
            <span>
              <strong>{{ kb.name }}</strong>
              <small>{{ kb.code }} / {{ kb.business_domain }}</small>
            </span>
          </label>
        </div>
      </aside>

      <section class="panel chat-main">
        <div class="chat-log" role="log">
          <article v-for="message in messages" :key="message.id" :class="['chat-message', message.role]">
            <div class="chat-message-meta">
              <strong>{{ message.role }}</strong>
              <span v-if="message.status">{{ message.status }}</span>
            </div>
            <p>{{ message.content }}</p>
            <div v-if="message.role === 'assistant' && (message.traceId || message.sources.length > 0)" class="chat-details">
              <div class="chat-detail-row">
                <span>追踪 ID</span>
                <code>{{ message.traceId || "-" }}</code>
              </div>
              <div class="chat-detail-row">
                <span>意图 / 路由</span>
                <code>{{ message.intent || "-" }} / {{ message.route || "-" }}</code>
              </div>
              <div class="chat-detail-row">
                <span>置信度</span>
                <code>{{ message.confidence?.toFixed(2) || "-" }}</code>
              </div>
              <div v-if="message.refusalReason" class="chat-detail-row">
                <span>拒绝原因</span>
                <code>{{ message.refusalReason }}</code>
              </div>
              <div v-if="message.rewrittenQuery" class="chat-detail-row">
                <span>重写查询</span>
                <code>{{ message.rewrittenQuery }}</code>
              </div>
              <div v-if="message.queryVariants.length > 0" class="chat-detail-row">
                <span>查询变体</span>
                <code>{{ message.queryVariants.join(" | ") }}</code>
              </div>
              <div v-if="message.sources.length > 0" class="source-list">
                <article v-for="source in message.sources" :key="source.chunk_id" class="source-item">
                  <strong>{{ source.document_name || source.chunk_id }}</strong>
                  <span>{{ source.section || "-" }} / 第{{ source.page_start || "-" }}页</span>
                  <div v-if="source.chunk_type === 'FAQ'" class="subtle-text">
                    {{ source.faq_question || "FAQ" }}
                    <span v-if="source.faq_category"> · {{ source.faq_category }}</span>
                    <span v-if="source.faq_hit_type"> · {{ source.faq_hit_type }}</span>
                    <span v-if="source.faq_confidence !== null"> · {{ source.faq_confidence.toFixed(2) }}</span>
                  </div>
                  <p>{{ source.excerpt }}</p>
                  <small>相关度 {{ source.score.toFixed(4) }} · {{ source.chunk_type }} · 版本{{ source.kb_version || "-" }}</small>
                </article>
              </div>
            </div>
          </article>
        </div>

        <form class="chat-input" @submit.prevent="submitQuestion">
          <textarea
            v-model="query"
            rows="4"
            placeholder="输入你的知识问题"
            :disabled="submitting"
          />
          <div class="inline-actions">
            <button type="submit" class="primary-button" :disabled="submitting || !query.trim()">
              {{ submitting ? "发送中..." : "提问" }}
            </button>
          </div>
        </form>
      </section>
    </section>
  </div>
</template>
