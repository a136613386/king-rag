-- change-06-add-rag-question-answering
-- RAG 问答 trace 与关键操作审计表初始化脚本。

CREATE TABLE IF NOT EXISTS rag_trace (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键 ID',
    trace_id VARCHAR(64) NOT NULL COMMENT '单次问答链路追踪 ID',
    tenant_id VARCHAR(64) NOT NULL COMMENT '租户 ID，用于租户隔离',
    user_id BIGINT NOT NULL COMMENT '发起问答的用户 ID',
    session_id VARCHAR(64) NOT NULL COMMENT '会话 ID，用于多轮追问关联',
    query TEXT NOT NULL COMMENT '用户原始问题',
    rewritten_query TEXT NOT NULL COMMENT '改写后的独立检索问题；未改写时等于原始问题',
    intent VARCHAR(64) NOT NULL COMMENT '意图识别结果',
    route VARCHAR(64) NOT NULL COMMENT '问答处理路由',
    query_analysis_json JSON NOT NULL COMMENT '查询分析结果，包括是否改写、是否生成变体、问题类别等',
    retrieval_plan_json JSON NOT NULL COMMENT '检索计划，包括 top_k、RRF、重排和上下文参数',
    query_variants_json JSON NOT NULL COMMENT '本轮实际使用的查询变体列表',
    sources_json JSON NOT NULL COMMENT '最终返回给用户的来源引用',
    retrieval_json JSON NOT NULL COMMENT '检索诊断信息，包括 Milvus filter、RRF 候选、rerank 候选、上下文选中和拒绝原因',
    answer MEDIUMTEXT NOT NULL COMMENT '最终回答内容',
    confidence INT NOT NULL DEFAULT 0 COMMENT '问答置信度，按 0-10000 存储',
    refusal_reason VARCHAR(512) NOT NULL DEFAULT '' COMMENT '拒答或澄清原因',
    elapsed_ms INT NOT NULL DEFAULT 0 COMMENT '问答链路总耗时，单位毫秒',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    UNIQUE KEY uq_rag_trace_trace_id (trace_id),
    KEY idx_rag_trace_tenant_user (tenant_id, user_id),
    KEY idx_rag_trace_session (session_id),
    KEY idx_rag_trace_intent_route (intent, route),
    KEY idx_rag_trace_created_at (created_at)
) COMMENT='RAG 问答 trace 表';

CREATE TABLE IF NOT EXISTS kb_audit_log (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键 ID',
    tenant_id VARCHAR(64) NOT NULL COMMENT '租户 ID，用于租户隔离',
    user_id BIGINT NOT NULL COMMENT '操作用户 ID',
    action VARCHAR(64) NOT NULL COMMENT '操作类型，例如 ACTIVATE、ROLLBACK、DISABLE、PERMISSION_CHANGE',
    target_type VARCHAR(64) NOT NULL COMMENT '操作对象类型，例如 KB_VERSION、KNOWLEDGE_BASE、DOCUMENT、PERMISSION',
    target_id VARCHAR(128) NOT NULL DEFAULT '' COMMENT '操作对象 ID',
    detail_json JSON NOT NULL COMMENT '操作详情 JSON',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    KEY idx_kb_audit_log_tenant_user (tenant_id, user_id),
    KEY idx_kb_audit_log_action (action),
    KEY idx_kb_audit_log_target (target_type, target_id),
    KEY idx_kb_audit_log_created_at (created_at)
) COMMENT='知识库关键操作审计表';
