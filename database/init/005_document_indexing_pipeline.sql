-- King RAG 文档索引链路表初始化脚本
-- 适用数据库：MySQL 8.x
-- 说明：补充文档版本索引字段，校准索引任务状态注释，并创建章节、chunk、OCR、质量门禁和 Diff 审计表。
SET NAMES utf8mb4;

SELECT COUNT(*) INTO @has_last_job_id
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME = 'kb_document_version'
  AND COLUMN_NAME = 'last_job_id';
SET @sql = IF(
  @has_last_job_id = 0,
  "ALTER TABLE kb_document_version ADD COLUMN last_job_id BIGINT NULL COMMENT '最近一次索引任务主键ID，关联 kb_index_job.id' AFTER duplicate_of_version_id",
  'SELECT 1'
);
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SELECT COUNT(*) INTO @has_parse_mode
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME = 'kb_document_version'
  AND COLUMN_NAME = 'parse_mode';
SET @sql = IF(
  @has_parse_mode = 0,
  "ALTER TABLE kb_document_version ADD COLUMN parse_mode VARCHAR(32) NOT NULL DEFAULT 'DIRECT_TEXT' COMMENT '解析模式：DIRECT_TEXT/OCR/MIXED' AFTER last_job_id",
  'SELECT 1'
);
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SELECT COUNT(*) INTO @has_parser_name
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME = 'kb_document_version'
  AND COLUMN_NAME = 'parser_name';
SET @sql = IF(
  @has_parser_name = 0,
  "ALTER TABLE kb_document_version ADD COLUMN parser_name VARCHAR(64) NOT NULL DEFAULT '' COMMENT '解析器名称，例如 pypdf/docx/paddleocr-pipeline' AFTER parse_mode",
  'SELECT 1'
);
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SELECT COUNT(*) INTO @has_parser_version
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME = 'kb_document_version'
  AND COLUMN_NAME = 'parser_version';
SET @sql = IF(
  @has_parser_version = 0,
  "ALTER TABLE kb_document_version ADD COLUMN parser_version VARCHAR(64) NOT NULL DEFAULT '' COMMENT '解析器版本，用于审计和回放' AFTER parser_name",
  'SELECT 1'
);
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SELECT COUNT(*) INTO @has_ocr_risk_level
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME = 'kb_document_version'
  AND COLUMN_NAME = 'ocr_risk_level';
SET @sql = IF(
  @has_ocr_risk_level = 0,
  "ALTER TABLE kb_document_version ADD COLUMN ocr_risk_level VARCHAR(32) NOT NULL DEFAULT 'N_A' COMMENT '最终 OCR 风险等级：OCR_LOW/OCR_MEDIUM/OCR_HIGH/OCR_BLOCKED/N_A' AFTER parser_version",
  'SELECT 1'
);
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SELECT COUNT(*) INTO @has_quality_gate_result
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME = 'kb_document_version'
  AND COLUMN_NAME = 'quality_gate_result';
SET @sql = IF(
  @has_quality_gate_result = 0,
  "ALTER TABLE kb_document_version ADD COLUMN quality_gate_result VARCHAR(32) NOT NULL DEFAULT 'N_A' COMMENT '入库质量门禁结论：PASS/WARN/BLOCK/N_A' AFTER ocr_risk_level",
  'SELECT 1'
);
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SELECT COUNT(*) INTO @has_review_status
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME = 'kb_document_version'
  AND COLUMN_NAME = 'review_status';
SET @sql = IF(
  @has_review_status = 0,
  "ALTER TABLE kb_document_version ADD COLUMN review_status VARCHAR(32) NOT NULL DEFAULT 'NOT_REQUIRED' COMMENT '人工复核状态：NOT_REQUIRED/PENDING/APPROVED/REJECTED' AFTER quality_gate_result",
  'SELECT 1'
);
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SELECT COUNT(*) INTO @has_indexed_at
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME = 'kb_document_version'
  AND COLUMN_NAME = 'indexed_at';
SET @sql = IF(
  @has_indexed_at = 0,
  "ALTER TABLE kb_document_version ADD COLUMN indexed_at DATETIME NULL COMMENT '索引链路成功完成时间' AFTER review_status",
  'SELECT 1'
);
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SELECT COUNT(*) INTO @has_staged_at
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME = 'kb_document_version'
  AND COLUMN_NAME = 'staged_at';
SET @sql = IF(
  @has_staged_at = 0,
  "ALTER TABLE kb_document_version ADD COLUMN staged_at DATETIME NULL COMMENT '文档版本进入 STAGED 的时间' AFTER indexed_at",
  'SELECT 1'
);
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

ALTER TABLE kb_index_job
  MODIFY COLUMN status VARCHAR(32) NOT NULL COMMENT '任务状态：PENDING/RUNNING/WAITING_REVIEW/SUCCEEDED/FAILED/DEAD_LETTER/MYSQL_COMMIT_FAILED/CANCELLED',
  MODIFY COLUMN current_stage VARCHAR(64) NOT NULL COMMENT '当前主流水线阶段：FILE_VALIDATE/STORE_RAW_FILE/PARSE_DOCUMENT/OCR_RECOGNIZE/CONTENT_CLEAN/SECTION_STRUCT/CHUNK_SPLIT/METADATA_BUILD/EMBEDDING/MILVUS_INDEX/MYSQL_COMMIT/HARNESS_EVAL';

SELECT COUNT(*) INTO @has_idx_document_version_last_job
FROM information_schema.STATISTICS
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME = 'kb_document_version'
  AND INDEX_NAME = 'idx_kb_document_version_last_job';
SET @sql = IF(
  @has_idx_document_version_last_job = 0,
  "ALTER TABLE kb_document_version ADD KEY idx_kb_document_version_last_job (last_job_id)",
  'SELECT 1'
);
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

CREATE TABLE IF NOT EXISTS kb_section_manifest (
  id BIGINT NOT NULL AUTO_INCREMENT COMMENT '章节清单主键ID，系统内部唯一标识',
  tenant_id VARCHAR(64) NOT NULL COMMENT '租户标识，用于多租户隔离',
  kb_id BIGINT NOT NULL COMMENT '所属知识库ID，关联 kb_knowledge_base.id',
  document_id BIGINT NOT NULL COMMENT '所属文档ID，关联 kb_document.id',
  document_version_id BIGINT NOT NULL COMMENT '所属文档版本ID，关联 kb_document_version.id',
  section_key VARCHAR(128) NOT NULL COMMENT '章节稳定键，同一文档版本内唯一',
  parent_section_id BIGINT NULL COMMENT '父章节ID，关联 kb_section_manifest.id',
  previous_section_id BIGINT NULL COMMENT '上一个版本中可复用的章节ID，关联 kb_section_manifest.id',
  level INT NOT NULL DEFAULT 1 COMMENT '章节层级，从 1 开始递增',
  order_no INT NOT NULL DEFAULT 0 COMMENT '章节顺序号，按文档正文顺序递增',
  title VARCHAR(512) NOT NULL DEFAULT '' COMMENT '章节标题',
  section_path VARCHAR(1024) NOT NULL DEFAULT '' COMMENT '章节路径，例如 第一章/1.2/（一）',
  page_start INT NOT NULL DEFAULT 0 COMMENT '章节起始页码，从 1 开始，未知时为 0',
  page_end INT NOT NULL DEFAULT 0 COMMENT '章节结束页码，从 1 开始，未知时为 0',
  char_count INT NOT NULL DEFAULT 0 COMMENT '章节字符数',
  token_count INT NOT NULL DEFAULT 0 COMMENT '章节 token 数估算值',
  section_hash VARCHAR(128) NOT NULL DEFAULT '' COMMENT '章节内容哈希，用于 Section Diff',
  section_diff_status VARCHAR(32) NOT NULL DEFAULT 'ADDED' COMMENT '章节差异状态：UNCHANGED/ADDED/MODIFIED/DELETED/MOVED',
  source_locator_json TEXT NOT NULL COMMENT '来源定位摘要，JSON 字符串',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '最后更新时间',
  PRIMARY KEY (id),
  UNIQUE KEY uq_kb_section_manifest_doc_version_key (document_version_id, section_key),
  KEY idx_kb_section_manifest_tenant_id (tenant_id),
  KEY idx_kb_section_manifest_kb_id (kb_id),
  KEY idx_kb_section_manifest_document_id (document_id),
  KEY idx_kb_section_manifest_document_version_id (document_version_id),
  KEY idx_kb_section_manifest_parent_section_id (parent_section_id),
  KEY idx_kb_section_manifest_previous_section_id (previous_section_id),
  KEY idx_kb_section_manifest_section_diff_status (section_diff_status),
  CONSTRAINT fk_kb_section_manifest_kb FOREIGN KEY (kb_id) REFERENCES kb_knowledge_base (id) ON DELETE CASCADE,
  CONSTRAINT fk_kb_section_manifest_document FOREIGN KEY (document_id) REFERENCES kb_document (id) ON DELETE CASCADE,
  CONSTRAINT fk_kb_section_manifest_document_version FOREIGN KEY (document_version_id) REFERENCES kb_document_version (id) ON DELETE CASCADE,
  CONSTRAINT fk_kb_section_manifest_parent FOREIGN KEY (parent_section_id) REFERENCES kb_section_manifest (id) ON DELETE SET NULL,
  CONSTRAINT fk_kb_section_manifest_previous FOREIGN KEY (previous_section_id) REFERENCES kb_section_manifest (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='章节级权威清单表，记录文档章节结构、定位信息和 Section Diff 结果';

CREATE TABLE IF NOT EXISTS kb_chunk_manifest (
  id BIGINT NOT NULL AUTO_INCREMENT COMMENT 'Chunk 清单主键ID，系统内部唯一标识',
  tenant_id VARCHAR(64) NOT NULL COMMENT '租户标识，用于多租户隔离',
  kb_id BIGINT NOT NULL COMMENT '所属知识库ID，关联 kb_knowledge_base.id',
  document_id BIGINT NOT NULL COMMENT '所属文档ID，关联 kb_document.id',
  document_version_id BIGINT NOT NULL COMMENT '所属文档版本ID，关联 kb_document_version.id',
  section_id BIGINT NOT NULL COMMENT '所属章节ID，关联 kb_section_manifest.id',
  parent_chunk_id BIGINT NULL COMMENT '父 chunk ID，关联 kb_chunk_manifest.id',
  reused_from_chunk_id BIGINT NULL COMMENT '复用来源 chunk ID，关联 kb_chunk_manifest.id',
  chunk_type VARCHAR(16) NOT NULL COMMENT 'Chunk 类型：PARENT/CHILD',
  chunk_index INT NOT NULL DEFAULT 0 COMMENT '同一文档版本内的 chunk 顺序号',
  chunk_text TEXT NOT NULL COMMENT 'chunk 正文内容',
  chunk_hash VARCHAR(128) NOT NULL DEFAULT '' COMMENT 'chunk 内容哈希，用于 Chunk Diff',
  char_count INT NOT NULL DEFAULT 0 COMMENT 'chunk 字符数',
  token_count INT NOT NULL DEFAULT 0 COMMENT 'chunk token 数估算值',
  page_start INT NOT NULL DEFAULT 0 COMMENT 'chunk 起始页码，从 1 开始，未知时为 0',
  page_end INT NOT NULL DEFAULT 0 COMMENT 'chunk 结束页码，从 1 开始，未知时为 0',
  source_start_offset INT NOT NULL DEFAULT 0 COMMENT '在原始文本中的起始偏移',
  source_end_offset INT NOT NULL DEFAULT 0 COMMENT '在原始文本中的结束偏移',
  diff_status VARCHAR(32) NOT NULL DEFAULT 'ADDED' COMMENT 'chunk 差异状态：UNCHANGED/ADDED/MODIFIED/DELETED/MOVED',
  embedding_model_version VARCHAR(64) NOT NULL DEFAULT '' COMMENT 'Embedding 模型版本',
  chunk_schema_version VARCHAR(64) NOT NULL DEFAULT '' COMMENT 'Chunk 结构版本',
  milvus_collection VARCHAR(128) NOT NULL DEFAULT '' COMMENT 'Milvus collection 名称',
  milvus_partition VARCHAR(128) NOT NULL DEFAULT '' COMMENT 'Milvus partition 名称',
  milvus_entity_id VARCHAR(128) NOT NULL DEFAULT '' COMMENT 'Milvus 中的实体主键',
  permission_scope_json TEXT NOT NULL COMMENT '权限过滤元数据，JSON 字符串',
  source_locator_json TEXT NOT NULL COMMENT '来源定位摘要，JSON 字符串',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '最后更新时间',
  PRIMARY KEY (id),
  UNIQUE KEY uq_kb_chunk_manifest_doc_version_type_index (document_version_id, chunk_type, chunk_index),
  KEY idx_kb_chunk_manifest_tenant_id (tenant_id),
  KEY idx_kb_chunk_manifest_kb_id (kb_id),
  KEY idx_kb_chunk_manifest_document_id (document_id),
  KEY idx_kb_chunk_manifest_document_version_id (document_version_id),
  KEY idx_kb_chunk_manifest_section_id (section_id),
  KEY idx_kb_chunk_manifest_parent_chunk_id (parent_chunk_id),
  KEY idx_kb_chunk_manifest_reused_from_chunk_id (reused_from_chunk_id),
  KEY idx_kb_chunk_manifest_diff_status (diff_status),
  KEY idx_kb_chunk_manifest_chunk_hash (chunk_hash),
  CONSTRAINT fk_kb_chunk_manifest_kb FOREIGN KEY (kb_id) REFERENCES kb_knowledge_base (id) ON DELETE CASCADE,
  CONSTRAINT fk_kb_chunk_manifest_document FOREIGN KEY (document_id) REFERENCES kb_document (id) ON DELETE CASCADE,
  CONSTRAINT fk_kb_chunk_manifest_document_version FOREIGN KEY (document_version_id) REFERENCES kb_document_version (id) ON DELETE CASCADE,
  CONSTRAINT fk_kb_chunk_manifest_section FOREIGN KEY (section_id) REFERENCES kb_section_manifest (id) ON DELETE CASCADE,
  CONSTRAINT fk_kb_chunk_manifest_parent FOREIGN KEY (parent_chunk_id) REFERENCES kb_chunk_manifest (id) ON DELETE SET NULL,
  CONSTRAINT fk_kb_chunk_manifest_reused_from FOREIGN KEY (reused_from_chunk_id) REFERENCES kb_chunk_manifest (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Chunk 级权威清单表，记录可检索或可复用的 chunk、Milvus 映射和权限元数据';

CREATE TABLE IF NOT EXISTS kb_ocr_report (
  id BIGINT NOT NULL AUTO_INCREMENT COMMENT 'OCR 报告主键ID，系统内部唯一标识',
  tenant_id VARCHAR(64) NOT NULL COMMENT '租户标识，用于多租户隔离',
  kb_id BIGINT NOT NULL COMMENT '所属知识库ID，关联 kb_knowledge_base.id',
  document_id BIGINT NOT NULL COMMENT '所属文档ID，关联 kb_document.id',
  document_version_id BIGINT NOT NULL COMMENT '所属文档版本ID，关联 kb_document_version.id',
  job_id BIGINT NOT NULL COMMENT '所属索引任务主键ID，关联 kb_index_job.id',
  engine_name VARCHAR(64) NOT NULL DEFAULT '' COMMENT 'OCR 引擎名称，例如 PaddleOCR',
  engine_version VARCHAR(64) NOT NULL DEFAULT '' COMMENT 'OCR 引擎版本',
  page_count INT NOT NULL DEFAULT 0 COMMENT '文档总页数',
  recognized_page_count INT NOT NULL DEFAULT 0 COMMENT '成功识别的页数',
  avg_confidence DECIMAL(8,4) NOT NULL DEFAULT 0 COMMENT '平均置信度',
  low_conf_line_ratio DECIMAL(8,4) NOT NULL DEFAULT 0 COMMENT '低置信行比例',
  risk_level VARCHAR(32) NOT NULL DEFAULT 'N_A' COMMENT 'OCR 风险等级：OCR_LOW/OCR_MEDIUM/OCR_HIGH/OCR_BLOCKED/N_A',
  sensitive_hit_count INT NOT NULL DEFAULT 0 COMMENT '金融敏感字段命中数量',
  blocked_reason VARCHAR(512) NOT NULL DEFAULT '' COMMENT '阻断原因摘要',
  report_uri VARCHAR(512) NOT NULL DEFAULT '' COMMENT 'OCR 报告文件地址',
  page_metrics_json TEXT NOT NULL COMMENT '页级 OCR 指标摘要，JSON 字符串',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '最后更新时间',
  PRIMARY KEY (id),
  KEY idx_kb_ocr_report_tenant_id (tenant_id),
  KEY idx_kb_ocr_report_kb_id (kb_id),
  KEY idx_kb_ocr_report_document_id (document_id),
  KEY idx_kb_ocr_report_document_version_id (document_version_id),
  KEY idx_kb_ocr_report_job_id (job_id),
  KEY idx_kb_ocr_report_risk_level (risk_level),
  CONSTRAINT fk_kb_ocr_report_kb FOREIGN KEY (kb_id) REFERENCES kb_knowledge_base (id) ON DELETE CASCADE,
  CONSTRAINT fk_kb_ocr_report_document FOREIGN KEY (document_id) REFERENCES kb_document (id) ON DELETE CASCADE,
  CONSTRAINT fk_kb_ocr_report_document_version FOREIGN KEY (document_version_id) REFERENCES kb_document_version (id) ON DELETE CASCADE,
  CONSTRAINT fk_kb_ocr_report_job FOREIGN KEY (job_id) REFERENCES kb_index_job (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='OCR 摘要结果表，记录一次索引任务中的 OCR 引擎结果和风险结论';

CREATE TABLE IF NOT EXISTS kb_quality_gate_result (
  id BIGINT NOT NULL AUTO_INCREMENT COMMENT '质量门禁结果主键ID，系统内部唯一标识',
  tenant_id VARCHAR(64) NOT NULL COMMENT '租户标识，用于多租户隔离',
  kb_id BIGINT NOT NULL COMMENT '所属知识库ID，关联 kb_knowledge_base.id',
  document_id BIGINT NOT NULL COMMENT '所属文档ID，关联 kb_document.id',
  document_version_id BIGINT NOT NULL COMMENT '所属文档版本ID，关联 kb_document_version.id',
  job_id BIGINT NOT NULL COMMENT '所属索引任务主键ID，关联 kb_index_job.id',
  parse_success_rate DECIMAL(8,4) NOT NULL DEFAULT 0 COMMENT '文件解析成功率',
  low_quality_chunk_ratio DECIMAL(8,4) NOT NULL DEFAULT 0 COMMENT '低质量 chunk 比例',
  empty_chunk_ratio DECIMAL(8,4) NOT NULL DEFAULT 0 COMMENT '空 chunk 比例',
  duplicate_chunk_ratio DECIMAL(8,4) NOT NULL DEFAULT 0 COMMENT '重复 chunk 比例',
  faq_empty_ratio DECIMAL(8,4) NULL COMMENT 'FAQ 空值比例，无 FAQ 时为 NULL',
  faq_duplicate_ratio DECIMAL(8,4) NULL COMMENT 'FAQ 重复率，无 FAQ 时为 NULL',
  faq_body_conflict_count INT NULL COMMENT 'FAQ 与正文冲突数，无 FAQ 时为 NULL',
  gate_result VARCHAR(16) NOT NULL DEFAULT 'N_A' COMMENT '质量门禁结果：PASS/WARN/BLOCK/N_A',
  issue_summary_json TEXT NOT NULL COMMENT '命中问题摘要，JSON 字符串',
  sampled_chunk_ids_json TEXT NOT NULL COMMENT '抽样问题 chunk ID 列表，JSON 字符串',
  review_status VARCHAR(32) NOT NULL DEFAULT 'NOT_REQUIRED' COMMENT '复核状态：NOT_REQUIRED/PENDING/APPROVED/REJECTED',
  review_reason VARCHAR(512) NOT NULL DEFAULT '' COMMENT '复核意见或阻断原因',
  reviewed_by BIGINT NULL COMMENT '复核人用户ID，关联 sys_user.id',
  reviewed_at DATETIME NULL COMMENT '复核完成时间',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '最后更新时间',
  PRIMARY KEY (id),
  KEY idx_kb_quality_gate_result_tenant_id (tenant_id),
  KEY idx_kb_quality_gate_result_kb_id (kb_id),
  KEY idx_kb_quality_gate_result_document_id (document_id),
  KEY idx_kb_quality_gate_result_document_version_id (document_version_id),
  KEY idx_kb_quality_gate_result_job_id (job_id),
  KEY idx_kb_quality_gate_result_gate_result (gate_result),
  KEY idx_kb_quality_gate_result_review_status (review_status),
  CONSTRAINT fk_kb_quality_gate_result_kb FOREIGN KEY (kb_id) REFERENCES kb_knowledge_base (id) ON DELETE CASCADE,
  CONSTRAINT fk_kb_quality_gate_result_document FOREIGN KEY (document_id) REFERENCES kb_document (id) ON DELETE CASCADE,
  CONSTRAINT fk_kb_quality_gate_result_document_version FOREIGN KEY (document_version_id) REFERENCES kb_document_version (id) ON DELETE CASCADE,
  CONSTRAINT fk_kb_quality_gate_result_job FOREIGN KEY (job_id) REFERENCES kb_index_job (id) ON DELETE CASCADE,
  CONSTRAINT fk_kb_quality_gate_result_reviewed_by FOREIGN KEY (reviewed_by) REFERENCES sys_user (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='入库质量门禁结果表，记录文档版本是否允许进入 STAGED 的权威结论';

CREATE TABLE IF NOT EXISTS kb_diff_audit (
  id BIGINT NOT NULL AUTO_INCREMENT COMMENT 'Diff 审计主键ID，系统内部唯一标识',
  tenant_id VARCHAR(64) NOT NULL COMMENT '租户标识，用于多租户隔离',
  kb_id BIGINT NOT NULL COMMENT '所属知识库ID，关联 kb_knowledge_base.id',
  document_id BIGINT NOT NULL COMMENT '所属文档ID，关联 kb_document.id',
  document_version_id BIGINT NOT NULL COMMENT '当前文档版本ID，关联 kb_document_version.id',
  previous_document_version_id BIGINT NULL COMMENT '上一版文档版本ID，关联 kb_document_version.id',
  job_id BIGINT NOT NULL COMMENT '所属索引任务主键ID，关联 kb_index_job.id',
  section_added_count INT NOT NULL DEFAULT 0 COMMENT '新增章节数量',
  section_modified_count INT NOT NULL DEFAULT 0 COMMENT '变更章节数量',
  section_deleted_count INT NOT NULL DEFAULT 0 COMMENT '删除章节数量',
  section_moved_count INT NOT NULL DEFAULT 0 COMMENT '移动章节数量',
  section_unchanged_count INT NOT NULL DEFAULT 0 COMMENT '未变化章节数量',
  chunk_added_count INT NOT NULL DEFAULT 0 COMMENT '新增 chunk 数量',
  chunk_modified_count INT NOT NULL DEFAULT 0 COMMENT '变更 chunk 数量',
  chunk_deleted_count INT NOT NULL DEFAULT 0 COMMENT '删除 chunk 数量',
  chunk_reused_count INT NOT NULL DEFAULT 0 COMMENT '复用旧向量的 chunk 数量',
  full_rebuild_required TINYINT(1) NOT NULL DEFAULT 0 COMMENT '是否必须全量重建，1 表示是',
  reason_code VARCHAR(64) NOT NULL DEFAULT '' COMMENT '全量重建或特殊处理原因码',
  detail_uri VARCHAR(512) NOT NULL DEFAULT '' COMMENT 'Diff 详细报告地址',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '最后更新时间',
  PRIMARY KEY (id),
  KEY idx_kb_diff_audit_tenant_id (tenant_id),
  KEY idx_kb_diff_audit_kb_id (kb_id),
  KEY idx_kb_diff_audit_document_id (document_id),
  KEY idx_kb_diff_audit_document_version_id (document_version_id),
  KEY idx_kb_diff_audit_previous_document_version_id (previous_document_version_id),
  KEY idx_kb_diff_audit_job_id (job_id),
  KEY idx_kb_diff_audit_reason_code (reason_code),
  CONSTRAINT fk_kb_diff_audit_kb FOREIGN KEY (kb_id) REFERENCES kb_knowledge_base (id) ON DELETE CASCADE,
  CONSTRAINT fk_kb_diff_audit_document FOREIGN KEY (document_id) REFERENCES kb_document (id) ON DELETE CASCADE,
  CONSTRAINT fk_kb_diff_audit_document_version FOREIGN KEY (document_version_id) REFERENCES kb_document_version (id) ON DELETE CASCADE,
  CONSTRAINT fk_kb_diff_audit_previous_document_version FOREIGN KEY (previous_document_version_id) REFERENCES kb_document_version (id) ON DELETE SET NULL,
  CONSTRAINT fk_kb_diff_audit_job FOREIGN KEY (job_id) REFERENCES kb_index_job (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Section Diff 与 Chunk Diff 审计表，解释向量复用或重建的原因';
