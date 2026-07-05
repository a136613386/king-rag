-- King RAG 文档上传任务与原始文件审计表初始化脚本
-- 适用数据库：MySQL 8.x
-- 说明：补充文档版本上传审计字段，并创建上传任务主表与阶段表。
SET NAMES utf8mb4;

SELECT COUNT(*) INTO @has_original_file_name
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME = 'kb_document_version'
  AND COLUMN_NAME = 'original_file_name';
SET @sql = IF(
  @has_original_file_name = 0,
  "ALTER TABLE kb_document_version ADD COLUMN original_file_name VARCHAR(255) NOT NULL DEFAULT '' COMMENT '原始上传文件名，保留用户上传时的文件名' AFTER file_name",
  'SELECT 1'
);
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SELECT COUNT(*) INTO @has_safe_file_name
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME = 'kb_document_version'
  AND COLUMN_NAME = 'safe_file_name';
SET @sql = IF(
  @has_safe_file_name = 0,
  "ALTER TABLE kb_document_version ADD COLUMN safe_file_name VARCHAR(255) NOT NULL DEFAULT '' COMMENT '清洗后的安全文件名，用于本地或对象存储落盘' AFTER original_file_name",
  'SELECT 1'
);
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SELECT COUNT(*) INTO @has_mime_type
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME = 'kb_document_version'
  AND COLUMN_NAME = 'mime_type';
SET @sql = IF(
  @has_mime_type = 0,
  "ALTER TABLE kb_document_version ADD COLUMN mime_type VARCHAR(128) NOT NULL DEFAULT 'application/octet-stream' COMMENT '上传文件的 MIME 类型' AFTER safe_file_name",
  'SELECT 1'
);
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SELECT COUNT(*) INTO @has_duplicate_of_version_id
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME = 'kb_document_version'
  AND COLUMN_NAME = 'duplicate_of_version_id';
SET @sql = IF(
  @has_duplicate_of_version_id = 0,
  "ALTER TABLE kb_document_version ADD COLUMN duplicate_of_version_id BIGINT NULL COMMENT '重复文件来源版本ID，关联 kb_document_version.id' AFTER storage_uri",
  'SELECT 1'
);
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

CREATE TABLE IF NOT EXISTS kb_index_job (
  id BIGINT NOT NULL AUTO_INCREMENT COMMENT '索引任务主键ID，系统内部唯一标识',
  tenant_id VARCHAR(64) NOT NULL COMMENT '租户标识，用于多租户隔离',
  kb_id BIGINT NOT NULL COMMENT '所属知识库ID，关联 kb_knowledge_base.id',
  document_id BIGINT NOT NULL COMMENT '所属文档ID，关联 kb_document.id',
  document_version_id BIGINT NOT NULL COMMENT '所属文档版本ID，关联 kb_document_version.id',
  job_id VARCHAR(64) NOT NULL COMMENT '对外展示的任务ID',
  job_type VARCHAR(32) NOT NULL DEFAULT 'UPLOAD' COMMENT '任务类型，首期固定为 UPLOAD',
  status VARCHAR(32) NOT NULL COMMENT '任务状态：PENDING/RUNNING/SUCCEEDED/FAILED/CANCELLED/DEAD_LETTER',
  current_stage VARCHAR(64) NOT NULL COMMENT '当前阶段名称，例如 PARSE_DOCUMENT',
  priority INT NOT NULL DEFAULT 100 COMMENT '任务优先级，数值越大优先级越高',
  retry_count INT NOT NULL DEFAULT 0 COMMENT '已重试次数',
  max_retry INT NOT NULL DEFAULT 3 COMMENT '最大重试次数',
  error_code VARCHAR(64) NOT NULL DEFAULT '' COMMENT '当前任务错误码',
  error_message TEXT NOT NULL COMMENT '当前任务错误摘要',
  dead_letter_reason TEXT NOT NULL COMMENT '进入死信队列的原因',
  locked_by VARCHAR(128) NOT NULL DEFAULT '' COMMENT '当前持有任务锁的 Worker 标识',
  locked_until DATETIME NULL COMMENT '任务锁失效时间',
  heartbeat_at DATETIME NULL COMMENT 'Worker 最近一次心跳时间',
  next_run_at DATETIME NULL COMMENT '下一次允许运行时间，用于失败退避',
  created_by BIGINT NOT NULL COMMENT '创建任务的用户ID，关联 sys_user.id',
  started_at DATETIME NULL COMMENT '任务首次开始执行时间',
  finished_at DATETIME NULL COMMENT '任务最终完成时间',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '最后更新时间',
  PRIMARY KEY (id),
  UNIQUE KEY uq_kb_index_job_job_id (job_id),
  KEY idx_kb_index_job_tenant_id (tenant_id),
  KEY idx_kb_index_job_kb_id (kb_id),
  KEY idx_kb_index_job_document_id (document_id),
  KEY idx_kb_index_job_document_version_id (document_version_id),
  KEY idx_kb_index_job_status (status),
  KEY idx_kb_index_job_current_stage (current_stage),
  CONSTRAINT fk_kb_index_job_kb FOREIGN KEY (kb_id) REFERENCES kb_knowledge_base (id) ON DELETE CASCADE,
  CONSTRAINT fk_kb_index_job_document FOREIGN KEY (document_id) REFERENCES kb_document (id) ON DELETE CASCADE,
  CONSTRAINT fk_kb_index_job_document_version FOREIGN KEY (document_version_id) REFERENCES kb_document_version (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='索引任务主表，记录上传后创建的异步索引任务';

CREATE TABLE IF NOT EXISTS kb_index_job_stage (
  id BIGINT NOT NULL AUTO_INCREMENT COMMENT '任务阶段主键ID，系统内部唯一标识',
  tenant_id VARCHAR(64) NOT NULL COMMENT '租户标识，用于多租户隔离',
  job_id BIGINT NOT NULL COMMENT '所属任务主键ID，关联 kb_index_job.id',
  document_version_id BIGINT NOT NULL COMMENT '所属文档版本ID，关联 kb_document_version.id',
  stage_name VARCHAR(64) NOT NULL COMMENT '阶段名称，例如 FILE_VALIDATE/STORE_RAW_FILE',
  status VARCHAR(32) NOT NULL COMMENT '阶段状态：PENDING/RUNNING/SUCCEEDED/FAILED/SKIPPED',
  retry_count INT NOT NULL DEFAULT 0 COMMENT '当前阶段已重试次数',
  input_summary TEXT NOT NULL COMMENT '阶段输入摘要，JSON 字符串',
  output_summary TEXT NOT NULL COMMENT '阶段输出摘要，JSON 字符串',
  error_code VARCHAR(64) NOT NULL DEFAULT '' COMMENT '阶段错误码',
  error_message TEXT NOT NULL COMMENT '阶段错误摘要',
  started_at DATETIME NULL COMMENT '阶段开始时间',
  finished_at DATETIME NULL COMMENT '阶段完成时间',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '最后更新时间',
  PRIMARY KEY (id),
  KEY idx_kb_index_job_stage_tenant_id (tenant_id),
  KEY idx_kb_index_job_stage_job_id (job_id),
  KEY idx_kb_index_job_stage_document_version_id (document_version_id),
  KEY idx_kb_index_job_stage_stage_name (stage_name),
  KEY idx_kb_index_job_stage_status (status),
  CONSTRAINT fk_kb_index_job_stage_job FOREIGN KEY (job_id) REFERENCES kb_index_job (id) ON DELETE CASCADE,
  CONSTRAINT fk_kb_index_job_stage_document_version FOREIGN KEY (document_version_id) REFERENCES kb_document_version (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='索引任务阶段流水表，记录每个 stage 的状态、耗时和错误信息';
