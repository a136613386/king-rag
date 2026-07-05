export interface ApiResponse<T> {
  code: string;
  message: string;
  data: T;
  trace_id: string;
}

export interface Permission {
  id: number;
  code: string;
  name: string;
}

export interface Role {
  id: number;
  code: string;
  name: string;
  is_builtin: boolean;
  permissions: Permission[];
}

export interface User {
  id: number;
  tenant_id: string;
  username: string;
  display_name: string;
  is_active: boolean;
  is_superuser: boolean;
  roles: Role[];
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  expires_at: string;
  user: User;
  roles: string[];
  permissions: string[];
}

export interface CurrentUserResponse {
  user: User;
  role_ids: number[];
  role_codes: string[];
  permission_codes: string[];
  tenant_id: string;
}

export interface LiveHealth {
  status: string;
  service: string;
  version: string;
  environment: string;
}

export interface DependencyCheck {
  name: string;
  status: "ok" | "failed" | "not_configured";
  latency_ms: number | null;
  detail: string;
}

export interface DependencyHealth {
  environment: string;
  configured: Record<string, boolean>;
  checks: DependencyCheck[];
  settings: Record<string, unknown>;
}

export interface IndexWorkerHealth {
  status: "ONLINE" | "OFFLINE" | "BUSY" | "ERROR";
  state: string;
  is_stale: boolean;
  stale_seconds: number;
  worker_id: string;
  pid: number;
  hostname: string;
  current_job_id: string;
  current_stage: string;
  last_result_status: string;
  last_error: string;
  last_heartbeat_at: string | null;
}

export interface HarnessRun {
  id: number;
  kb_id: number;
  document_version_id: number | null;
  baseline_version: string;
  candidate_version: string;
  gate_policy: string;
  status: string;
  score: string;
  recall_at_k: string;
  mrr_at_k: string;
  source_hit_at_k: string;
  answer_correctness: string;
  recall_delta: string;
  mrr_delta: string;
  source_hit_delta: string;
  answer_correctness_delta: string;
  critical_regression_count: number;
  lost_source_count: number;
  permission_regression_count: number;
  permission_leakage_count: number;
  total_case_count: number;
  passed_case_count: number;
  metrics: Record<string, unknown>;
  stage_results: Record<string, unknown>;
  version_context: Record<string, unknown>;
  case_results: Record<string, unknown>[];
  regression_cases: Record<string, unknown>[];
  failed_reasons: string[];
  override_allowed: boolean;
  override_reason: string;
  overridden_by: number | null;
  overridden_at: string | null;
  report_uri: string;
  error_message: string;
  created_at: string;
  finished_at: string | null;
}

export interface HarnessEvalCase {
  id: number;
  case_id: string;
  query: string;
  business_domain: string;
  severity: string;
  expected_sources: Record<string, unknown>[];
  expected_answer_points: Array<string | Record<string, unknown>>;
  permission_context: Record<string, unknown>;
  is_active: boolean;
  created_by: number;
  updated_by: number;
  created_at: string;
  updated_at: string;
}

export interface DocumentVersion {
  id: number;
  version_no: number;
  file_name: string;
  file_size: number;
  file_hash: string;
  storage_uri: string;
  status: string;
  chunk_count: number;
  parse_mode: string;
  parser_name: string;
  parser_version: string;
  parse_profile: string;
  faq_pair_count: number;
  valid_faq_pair_count: number;
  faq_summary: Record<string, unknown>;
  created_by: number;
  created_at: string;
  updated_at: string;
  latest_harness_run: HarnessRun | null;
}

export interface KnowledgeDocument {
  id: number;
  name: string;
  source_type: string;
  content_type: string;
  latest_version_id: number | null;
  status: string;
  created_by: number;
  created_at: string;
  updated_at: string;
  versions: DocumentVersion[];
}

export interface VersionSnapshotDocument {
  document_id: number;
  document_name: string;
  document_version_id: number;
  document_version_no: number;
}

export interface KnowledgeBaseVersion {
  id: number;
  version_no: string;
  status: string;
  snapshot_document_count: number;
  activated_by: number;
  activated_at: string;
  previous_version_no: string | null;
  remark: string;
  documents: VersionSnapshotDocument[];
}

export interface VersionAudit {
  id: number;
  operation: string;
  from_version: string | null;
  to_version: string | null;
  operator_id: number;
  reason: string;
  created_at: string;
}

export interface KnowledgeBaseListItem {
  id: number;
  tenant_id: string;
  name: string;
  code: string;
  business_domain: string;
  description: string;
  visibility_scope: string;
  kb_type: string;
  status: string;
  active_version: string | null;
  previous_active_version: string | null;
  document_count: number;
  created_by: number;
  created_at: string;
  updated_at: string;
}

export interface KnowledgeBaseDetail {
  id: number;
  tenant_id: string;
  name: string;
  code: string;
  business_domain: string;
  description: string;
  visibility_scope: string;
  kb_type: string;
  status: string;
  active_version: string | null;
  previous_active_version: string | null;
  created_by: number;
  updated_by: number;
  created_at: string;
  updated_at: string;
  documents: KnowledgeDocument[];
  versions: KnowledgeBaseVersion[];
  audits: VersionAudit[];
}

export interface UploadDocumentResult {
  document_id: number;
  document_version_id: number;
  job_id: string;
  status: string;
  current_stage: string;
  content_type: string;
  parse_profile: string;
}

export interface IndexJobStage {
  stage_name: string;
  status: string;
  retry_count: number;
  error_code: string;
  error_message: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface IndexJobListItem {
  job_id: string;
  kb_id: number;
  document_id: number;
  document_version_id: number;
  document_name: string;
  file_name: string;
  mime_type: string;
  content_type: string;
  parse_profile: string;
  faq_pair_count: number;
  valid_faq_pair_count: number;
  status: string;
  current_stage: string;
  error_code: string;
  error_message: string;
  created_at: string;
  updated_at: string;
}

export interface IndexJobDetail extends IndexJobListItem {
  retry_count: number;
  max_retry: number;
  stages: IndexJobStage[];
}

export type ChatIntentCode =
  | "GREETING"
  | "HELP"
  | "FAQ_QUERY"
  | "KNOWLEDGE_QUERY"
  | "FOLLOW_UP"
  | "CLARIFY_REQUIRED"
  | "SENSITIVE_RESTRICTED"
  | "OUT_OF_SCOPE"
  | "SQL_QUERY"
  | "HYBRID_QUERY";

export type ChatRouteCode =
  | "DIRECT_ANSWER"
  | "FAQ_DIRECT"
  | "RAG"
  | "REWRITE_THEN_RAG"
  | "CLARIFY"
  | "REFUSE"
  | "FUTURE_SQL"
  | "FUTURE_HYBRID";

export interface ChatRequest {
  query: string;
  kb_ids?: number[] | null;
  session_id?: string | null;
  stream?: boolean;
  debug?: boolean;
}

export interface ChatSource {
  chunk_id: string;
  document_id: number;
  document_version_id: number;
  document_name: string;
  section: string;
  page_start: number | null;
  page_end: number | null;
  score: number;
  excerpt: string;
  chunk_type: string;
  kb_id: number;
  kb_version: string;
  faq_question: string;
  faq_answer: string;
  faq_category: string;
  faq_tags: string[];
  faq_confidence: number | null;
  faq_hit_type: string;
}

export interface ChatResponse {
  trace_id: string;
  session_id: string;
  answer: string;
  intent: ChatIntentCode;
  route: ChatRouteCode;
  confidence: number;
  refusal_reason: string;
  rewritten_query: string;
  query_variants: string[];
  sources: ChatSource[];
  debug: Record<string, unknown> | null;
}

export interface RetrievalDebugRequest {
  query: string;
  kb_ids?: number[] | null;
  session_id?: string | null;
}

export interface RetrievalDebugResponse {
  trace_id: string;
  session_id: string;
  query: string;
  rewritten_query: string;
  intent: Record<string, unknown>;
  query_analysis: Record<string, unknown>;
  retrieval_plan: Record<string, unknown>;
  query_variants: string[];
  milvus_filter: string;
  rrf_candidates: Record<string, unknown>[];
  rerank_candidates: Record<string, unknown>[];
  context_selected: Record<string, unknown>[];
  context_rejected: Record<string, unknown>[];
  sources: ChatSource[];
}
