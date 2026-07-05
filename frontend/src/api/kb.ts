import { request } from "./client";
import type {
  HarnessEvalCase,
  HarnessRun,
  KnowledgeBaseDetail,
  KnowledgeBaseListItem,
  KnowledgeBaseVersion,
} from "../types";

export interface KnowledgeBasePayload {
  name: string;
  code: string;
  business_domain: string;
  description: string;
  visibility_scope: string;
  kb_type: string;
}

export interface KnowledgeBaseUpdatePayload {
  name?: string;
  business_domain?: string;
  description?: string;
  visibility_scope?: string;
  kb_type?: string;
}

export interface VersionActionPayload {
  reason: string;
}

export interface HarnessRunPayload {
  candidate_version?: string | null;
  baseline_version?: string | null;
  gate_policy: string;
  top_k: number;
  seed_smoke_if_empty: boolean;
}

export interface HarnessOverridePayload {
  reason: string;
}

export function listKnowledgeBases() {
  return request<KnowledgeBaseListItem[]>("/api/v1/kb");
}

export function createKnowledgeBase(payload: KnowledgeBasePayload) {
  return request<KnowledgeBaseDetail>("/api/v1/kb", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getKnowledgeBase(kbId: number) {
  return request<KnowledgeBaseDetail>(`/api/v1/kb/${kbId}`);
}

export function updateKnowledgeBase(kbId: number, payload: KnowledgeBaseUpdatePayload) {
  return request<KnowledgeBaseDetail>(`/api/v1/kb/${kbId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function disableKnowledgeBase(kbId: number, payload: VersionActionPayload) {
  return request<{ disabled: boolean }>(`/api/v1/kb/${kbId}/disable`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function listKnowledgeBaseVersions(kbId: number) {
  return request<KnowledgeBaseVersion[]>(`/api/v1/kb/${kbId}/versions`);
}

export function activateKnowledgeBaseVersion(kbId: number, payload: VersionActionPayload) {
  return request<KnowledgeBaseVersion>(`/api/v1/kb/${kbId}/versions/activate`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function rollbackKnowledgeBaseVersion(kbId: number, payload: VersionActionPayload) {
  return request<KnowledgeBaseVersion>(`/api/v1/kb/${kbId}/versions/rollback`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function listHarnessEvalCases(kbId: number, severity?: string) {
  const query = severity ? `?severity=${encodeURIComponent(severity)}` : "";
  return request<HarnessEvalCase[]>(`/api/v1/kb/${kbId}/harness-eval-cases${query}`);
}

export function createHarnessRun(kbId: number, payload: HarnessRunPayload) {
  return request<HarnessRun>(`/api/v1/kb/${kbId}/harness-runs`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function listHarnessRuns(kbId: number) {
  return request<HarnessRun[]>(`/api/v1/kb/${kbId}/harness-runs`);
}

export function getHarnessRun(kbId: number, runId: number) {
  return request<HarnessRun>(`/api/v1/kb/${kbId}/harness-runs/${runId}`);
}

export function overrideHarnessRun(kbId: number, runId: number, payload: HarnessOverridePayload) {
  return request<HarnessRun>(`/api/v1/kb/${kbId}/harness-runs/${runId}/override`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
