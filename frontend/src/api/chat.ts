import { request } from "./client";
import type {
  ChatRequest,
  ChatResponse,
  RetrievalDebugRequest,
  RetrievalDebugResponse,
} from "../types";

export function askChat(payload: ChatRequest) {
  return request<ChatResponse>("/api/v1/chat/completions", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function debugRetrieval(payload: RetrievalDebugRequest) {
  return request<RetrievalDebugResponse>("/api/v1/chat/retrieval-debug", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function createChatSocketUrl(token: string) {
  const url = new URL("/api/v1/chat/stream", import.meta.env.VITE_API_BASE_URL || "http://localhost:8000");
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  url.searchParams.set("token", token);
  return url.toString();
}
