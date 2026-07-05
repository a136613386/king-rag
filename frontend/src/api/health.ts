import { request } from "./client";
import type { DependencyHealth, IndexWorkerHealth, LiveHealth } from "../types";

export function getLiveHealth() {
  return request<LiveHealth>("/api/v1/health/live");
}

export function getDependencyHealth() {
  return request<DependencyHealth>("/api/v1/health/dependencies");
}

export function getIndexWorkerHealth() {
  return request<IndexWorkerHealth>("/api/v1/health/index-worker");
}
