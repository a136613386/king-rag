-- King RAG 知识库、文档版本、版本快照与审计表初始化脚本
-- 适用数据库：MySQL 8.x
-- 说明：每张表和每个字段均通过 COMMENT 说明业务含义。

SET NAMES utf8mb4;

CREATE TABLE IF NOT EXISTS kb_knowledge_base (
  id BIGINT NOT NULL AUTO_INCREMENT COMMENT '知识库主键ID，系统内部唯一标识',
  tenant_id VARCHAR(64) NOT NULL COMMENT '租户标识，用于多租户隔离',
  name VARCHAR(128) NOT NULL COMMENT '知识库名称',
  code VARCHAR(128) NOT NULL COMMENT '知识库编码，同一租户内唯一',
  business_domain VARCHAR(128) NOT NULL COMMENT '业务域，例如理财、风控、投顾',
  description VARCHAR(512) NOT NULL DEFAULT '' COMMENT '知识库描述',
  visibility_scope VARCHAR(32) NOT NULL DEFAULT 'TENANT' COMMENT '可见范围，TENANT/ROLE/USER',
  status VARCHAR(32) NOT NULL DEFAULT 'ENABLED' COMMENT '知识库状态，ENABLED/DISABLED',
  active_version VARCHAR(64) NULL COMMENT '当前线上激活的知识库版本号',
  previous_active_version VARCHAR(64) NULL COMMENT '上一个线上知识库版本号，用于快速回退',
  created_by BIGINT NOT NULL COMMENT '创建人用户ID，关联 sys_user.id',
  updated_by BIGINT NOT NULL COMMENT '最后更新人用户ID，关联 sys_user.id',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '最后更新时间',
  deleted_at DATETIME NULL COMMENT '软删除时间，NULL 表示未删除',
  PRIMARY KEY (id),
  UNIQUE KEY uq_kb_knowledge_base_tenant_code (tenant_id, code),
  KEY idx_kb_knowledge_base_tenant_id (tenant_id),
  KEY idx_kb_knowledge_base_status (status),
  KEY idx_kb_knowledge_base_deleted_at (deleted_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='知识库主表，保存知识库基础信息和当前激活版本指针';

CREATE TABLE IF NOT EXISTS kb_document (
  id BIGINT NOT NULL AUTO_INCREMENT COMMENT '文档主键ID，系统内部唯一标识',
  tenant_id VARCHAR(64) NOT NULL COMMENT '租户标识，用于多租户隔离',
  kb_id BIGINT NOT NULL COMMENT '所属知识库ID，关联 kb_knowledge_base.id',
  name VARCHAR(255) NOT NULL COMMENT '文档名称',
  source_type VARCHAR(32) NOT NULL DEFAULT 'UPLOAD' COMMENT '文档来源类型，UPLOAD/API/IMPORT',
  latest_version_id BIGINT NULL COMMENT '当前最新文档版本ID，关联 kb_document_version.id',
  status VARCHAR(32) NOT NULL DEFAULT 'ENABLED' COMMENT '文档状态，ENABLED/DISABLED',
  created_by BIGINT NOT NULL COMMENT '创建人用户ID，关联 sys_user.id',
  updated_by BIGINT NOT NULL COMMENT '最后更新人用户ID，关联 sys_user.id',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '最后更新时间',
  deleted_at DATETIME NULL COMMENT '软删除时间，NULL 表示未删除',
  PRIMARY KEY (id),
  KEY idx_kb_document_tenant_id (tenant_id),
  KEY idx_kb_document_kb_id (kb_id),
  KEY idx_kb_document_status (status),
  KEY idx_kb_document_deleted_at (deleted_at),
  CONSTRAINT fk_kb_document_kb FOREIGN KEY (kb_id) REFERENCES kb_knowledge_base (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='知识库文档主表，记录文档归属关系和最新版本引用';

CREATE TABLE IF NOT EXISTS kb_document_version (
  id BIGINT NOT NULL AUTO_INCREMENT COMMENT '文档版本主键ID，系统内部唯一标识',
  tenant_id VARCHAR(64) NOT NULL COMMENT '租户标识，用于多租户隔离',
  kb_id BIGINT NOT NULL COMMENT '所属知识库ID，关联 kb_knowledge_base.id',
  document_id BIGINT NOT NULL COMMENT '所属文档ID，关联 kb_document.id',
  version_no INT NOT NULL COMMENT '文档版本号，同一 document_id 下递增',
  file_name VARCHAR(255) NOT NULL COMMENT '原始文件名称',
  file_size BIGINT NOT NULL DEFAULT 0 COMMENT '文件大小，单位字节',
  file_hash VARCHAR(128) NOT NULL DEFAULT '' COMMENT '文件内容哈希，用于去重和校验',
  storage_uri VARCHAR(512) NOT NULL DEFAULT '' COMMENT '原始文件存储地址',
  status VARCHAR(32) NOT NULL COMMENT '文档版本状态：INDEXING/STAGED/ACTIVE/INDEX_FAILED/ARCHIVED/CANCELLED',
  chunk_count INT NOT NULL DEFAULT 0 COMMENT '索引生成的 chunk 数量',
  created_by BIGINT NOT NULL COMMENT '创建人用户ID，关联 sys_user.id',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '最后更新时间',
  deleted_at DATETIME NULL COMMENT '软删除时间，NULL 表示未删除',
  PRIMARY KEY (id),
  UNIQUE KEY uq_kb_document_version_doc_version (document_id, version_no),
  KEY idx_kb_document_version_tenant_id (tenant_id),
  KEY idx_kb_document_version_kb_id (kb_id),
  KEY idx_kb_document_version_document_id (document_id),
  KEY idx_kb_document_version_status (status),
  KEY idx_kb_document_version_deleted_at (deleted_at),
  CONSTRAINT fk_kb_document_version_kb FOREIGN KEY (kb_id) REFERENCES kb_knowledge_base (id) ON DELETE CASCADE,
  CONSTRAINT fk_kb_document_version_document FOREIGN KEY (document_id) REFERENCES kb_document (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='文档版本表，记录每次上传或重建索引后的版本状态';

CREATE TABLE IF NOT EXISTS kb_version (
  id BIGINT NOT NULL AUTO_INCREMENT COMMENT '知识库版本快照主键ID，系统内部唯一标识',
  tenant_id VARCHAR(64) NOT NULL COMMENT '租户标识，用于多租户隔离',
  kb_id BIGINT NOT NULL COMMENT '所属知识库ID，关联 kb_knowledge_base.id',
  version_no VARCHAR(64) NOT NULL COMMENT '知识库版本号，例如 v1、v2',
  status VARCHAR(32) NOT NULL DEFAULT 'ACTIVE' COMMENT '知识库版本状态，ACTIVE/ARCHIVED/ROLLED_BACK',
  snapshot_document_count INT NOT NULL DEFAULT 0 COMMENT '该知识库版本快照包含的文档版本数量',
  activated_by BIGINT NOT NULL COMMENT '激活该知识库版本的用户ID，关联 sys_user.id',
  activated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '激活时间',
  previous_version_no VARCHAR(64) NULL COMMENT '激活前的上一个知识库版本号',
  remark VARCHAR(512) NOT NULL DEFAULT '' COMMENT '激活备注或说明',
  PRIMARY KEY (id),
  UNIQUE KEY uq_kb_version_kb_version_no (kb_id, version_no),
  KEY idx_kb_version_tenant_id (tenant_id),
  KEY idx_kb_version_kb_id (kb_id),
  KEY idx_kb_version_status (status),
  CONSTRAINT fk_kb_version_kb FOREIGN KEY (kb_id) REFERENCES kb_knowledge_base (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='知识库版本快照主表，每次激活生成一个知识库版本';

CREATE TABLE IF NOT EXISTS kb_version_document_snapshot (
  id BIGINT NOT NULL AUTO_INCREMENT COMMENT '知识库版本-文档版本快照关系主键ID',
  tenant_id VARCHAR(64) NOT NULL COMMENT '租户标识，用于多租户隔离',
  kb_id BIGINT NOT NULL COMMENT '所属知识库ID，关联 kb_knowledge_base.id',
  kb_version_id BIGINT NOT NULL COMMENT '所属知识库版本快照ID，关联 kb_version.id',
  kb_version_no VARCHAR(64) NOT NULL COMMENT '知识库版本号冗余字段，便于快速查询',
  document_id BIGINT NOT NULL COMMENT '文档ID，关联 kb_document.id',
  document_version_id BIGINT NOT NULL COMMENT '文档版本ID，关联 kb_document_version.id',
  document_version_no INT NOT NULL COMMENT '文档版本号冗余字段，便于展示',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (id),
  UNIQUE KEY uq_kb_version_document_snapshot (kb_version_id, document_id),
  KEY idx_kb_version_document_snapshot_tenant_id (tenant_id),
  KEY idx_kb_version_document_snapshot_kb_id (kb_id),
  KEY idx_kb_version_document_snapshot_version_no (kb_version_no),
  CONSTRAINT fk_kb_version_document_snapshot_version FOREIGN KEY (kb_version_id) REFERENCES kb_version (id) ON DELETE CASCADE,
  CONSTRAINT fk_kb_version_document_snapshot_document FOREIGN KEY (document_id) REFERENCES kb_document (id) ON DELETE CASCADE,
  CONSTRAINT fk_kb_version_document_snapshot_document_version FOREIGN KEY (document_version_id) REFERENCES kb_document_version (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='知识库版本快照与文档版本关系表，定义某次上线具体包含哪些文档版本';

CREATE TABLE IF NOT EXISTS kb_harness_run (
  id BIGINT NOT NULL AUTO_INCREMENT COMMENT 'Harness 运行主键ID，系统内部唯一标识',
  tenant_id VARCHAR(64) NOT NULL COMMENT '租户标识，用于多租户隔离',
  kb_id BIGINT NOT NULL COMMENT '所属知识库ID，关联 kb_knowledge_base.id',
  document_version_id BIGINT NOT NULL COMMENT '关联的文档版本ID，关联 kb_document_version.id',
  status VARCHAR(32) NOT NULL COMMENT 'Harness 状态：PENDING/PASSED/FAILED',
  score DECIMAL(8,4) NOT NULL DEFAULT 0 COMMENT 'Harness 评分',
  report_uri VARCHAR(512) NOT NULL DEFAULT '' COMMENT 'Harness 报告地址',
  error_message VARCHAR(512) NOT NULL DEFAULT '' COMMENT 'Harness 失败原因',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  finished_at DATETIME NULL COMMENT '完成时间',
  PRIMARY KEY (id),
  KEY idx_kb_harness_run_tenant_id (tenant_id),
  KEY idx_kb_harness_run_kb_id (kb_id),
  KEY idx_kb_harness_run_document_version_id (document_version_id),
  KEY idx_kb_harness_run_status (status),
  CONSTRAINT fk_kb_harness_run_kb FOREIGN KEY (kb_id) REFERENCES kb_knowledge_base (id) ON DELETE CASCADE,
  CONSTRAINT fk_kb_harness_run_document_version FOREIGN KEY (document_version_id) REFERENCES kb_document_version (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Harness 回归验证结果表，用于控制文档版本是否允许激活';

CREATE TABLE IF NOT EXISTS kb_version_audit (
  id BIGINT NOT NULL AUTO_INCREMENT COMMENT '知识库版本操作审计主键ID，系统内部唯一标识',
  tenant_id VARCHAR(64) NOT NULL COMMENT '租户标识，用于多租户隔离',
  kb_id BIGINT NOT NULL COMMENT '所属知识库ID，关联 kb_knowledge_base.id',
  operation VARCHAR(32) NOT NULL COMMENT '操作类型：ACTIVATE/ROLLBACK/DISABLE',
  from_version VARCHAR(64) NULL COMMENT '操作前的知识库版本号',
  to_version VARCHAR(64) NULL COMMENT '操作后的知识库版本号',
  operator_id BIGINT NOT NULL COMMENT '操作人用户ID，关联 sys_user.id',
  reason VARCHAR(512) NOT NULL DEFAULT '' COMMENT '操作原因说明',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '操作时间',
  PRIMARY KEY (id),
  KEY idx_kb_version_audit_tenant_id (tenant_id),
  KEY idx_kb_version_audit_kb_id (kb_id),
  KEY idx_kb_version_audit_operation (operation),
  CONSTRAINT fk_kb_version_audit_kb FOREIGN KEY (kb_id) REFERENCES kb_knowledge_base (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='知识库版本操作审计表，记录激活、回退和停用历史';
