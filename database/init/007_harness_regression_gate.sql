-- King RAG Harness 回归门禁表初始化脚本
-- 适用数据库：MySQL 8.x
-- 说明：补齐 Harness 评估用例、版本对比指标、case 明细、失败原因和人工覆盖字段。

SET NAMES utf8mb4;

CREATE TABLE IF NOT EXISTS kb_harness_eval_case (
  id BIGINT NOT NULL AUTO_INCREMENT COMMENT 'Harness 评估用例主键ID',
  tenant_id VARCHAR(64) NOT NULL COMMENT '租户标识，用于多租户隔离',
  kb_id BIGINT NOT NULL COMMENT '所属知识库ID，关联 kb_knowledge_base.id',
  case_id VARCHAR(128) NOT NULL COMMENT '稳定评估用例编号，同一知识库内唯一',
  query TEXT NOT NULL COMMENT '评估查询问题',
  business_domain VARCHAR(64) NOT NULL DEFAULT '' COMMENT '业务领域，例如风控、合规、产品、客服',
  severity VARCHAR(32) NOT NULL DEFAULT 'normal' COMMENT '用例严重级别：critical/normal',
  expected_sources_json TEXT NOT NULL COMMENT '期望命中的来源列表，JSON 字符串',
  expected_answer_points_json TEXT NOT NULL COMMENT '期望覆盖的答案要点列表，JSON 字符串',
  permission_context_json TEXT NOT NULL COMMENT '执行评估时使用的权限上下文，JSON 字符串',
  is_active TINYINT(1) NOT NULL DEFAULT 1 COMMENT '是否参与 Harness 运行，1 表示参与',
  created_by BIGINT NOT NULL COMMENT '创建人用户ID，关联 sys_user.id',
  updated_by BIGINT NOT NULL COMMENT '最后更新人用户ID，关联 sys_user.id',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '最后更新时间',
  PRIMARY KEY (id),
  UNIQUE KEY uq_kb_harness_eval_case (tenant_id, kb_id, case_id),
  KEY idx_kb_harness_eval_case_tenant_id (tenant_id),
  KEY idx_kb_harness_eval_case_kb_id (kb_id),
  KEY idx_kb_harness_eval_case_severity (severity),
  CONSTRAINT fk_kb_harness_eval_case_kb FOREIGN KEY (kb_id) REFERENCES kb_knowledge_base (id) ON DELETE CASCADE,
  CONSTRAINT fk_kb_harness_eval_case_created_by FOREIGN KEY (created_by) REFERENCES sys_user (id) ON DELETE RESTRICT,
  CONSTRAINT fk_kb_harness_eval_case_updated_by FOREIGN KEY (updated_by) REFERENCES sys_user (id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Harness 评估用例表，记录知识库版本评估所需的查询、期望来源、答案要点和权限上下文';

ALTER TABLE kb_harness_run
  MODIFY COLUMN document_version_id BIGINT NULL COMMENT '文档级 Harness 运行对应的文档版本ID；知识库级运行为空';

DROP PROCEDURE IF EXISTS add_harness_run_column_if_missing;
DELIMITER //
CREATE PROCEDURE add_harness_run_column_if_missing(IN column_name_value VARCHAR(64), IN column_ddl TEXT)
BEGIN
  SELECT COUNT(*) INTO @column_exists
  FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE()
    AND TABLE_NAME = 'kb_harness_run'
    AND COLUMN_NAME = column_name_value;
  IF @column_exists = 0 THEN
    SET @sql = CONCAT('ALTER TABLE kb_harness_run ADD COLUMN ', column_ddl);
    PREPARE stmt FROM @sql;
    EXECUTE stmt;
    DEALLOCATE PREPARE stmt;
  END IF;
END//
DELIMITER ;

CALL add_harness_run_column_if_missing('baseline_version', 'baseline_version VARCHAR(64) NOT NULL DEFAULT '''' COMMENT ''基线知识库版本号，通常为运行时 active_version'' AFTER document_version_id');
CALL add_harness_run_column_if_missing('candidate_version', 'candidate_version VARCHAR(64) NOT NULL DEFAULT '''' COMMENT ''候选知识库版本号，用于激活前评估'' AFTER baseline_version');
CALL add_harness_run_column_if_missing('gate_policy', 'gate_policy VARCHAR(64) NOT NULL DEFAULT ''standard'' COMMENT ''门禁策略名称，例如 financial_strict/standard/smoke'' AFTER candidate_version');
CALL add_harness_run_column_if_missing('recall_at_k', 'recall_at_k DECIMAL(8,4) NOT NULL DEFAULT 0 COMMENT ''候选版本 Recall@K 平均值'' AFTER score');
CALL add_harness_run_column_if_missing('mrr_at_k', 'mrr_at_k DECIMAL(8,4) NOT NULL DEFAULT 0 COMMENT ''候选版本 MRR@K 平均值'' AFTER recall_at_k');
CALL add_harness_run_column_if_missing('source_hit_at_k', 'source_hit_at_k DECIMAL(8,4) NOT NULL DEFAULT 0 COMMENT ''候选版本 Source Hit@K 平均值'' AFTER mrr_at_k');
CALL add_harness_run_column_if_missing('answer_correctness', 'answer_correctness DECIMAL(8,4) NOT NULL DEFAULT 0 COMMENT ''候选版本答案正确性平均值'' AFTER source_hit_at_k');
CALL add_harness_run_column_if_missing('recall_delta', 'recall_delta DECIMAL(8,4) NOT NULL DEFAULT 0 COMMENT ''候选版本相对基线的 Recall@K 变化值'' AFTER answer_correctness');
CALL add_harness_run_column_if_missing('mrr_delta', 'mrr_delta DECIMAL(8,4) NOT NULL DEFAULT 0 COMMENT ''候选版本相对基线的 MRR@K 变化值'' AFTER recall_delta');
CALL add_harness_run_column_if_missing('source_hit_delta', 'source_hit_delta DECIMAL(8,4) NOT NULL DEFAULT 0 COMMENT ''候选版本相对基线的 Source Hit@K 变化值'' AFTER mrr_delta');
CALL add_harness_run_column_if_missing('answer_correctness_delta', 'answer_correctness_delta DECIMAL(8,4) NOT NULL DEFAULT 0 COMMENT ''候选版本相对基线的答案正确性变化值'' AFTER source_hit_delta');
CALL add_harness_run_column_if_missing('critical_regression_count', 'critical_regression_count INT NOT NULL DEFAULT 0 COMMENT ''critical 用例回归数量'' AFTER answer_correctness_delta');
CALL add_harness_run_column_if_missing('lost_source_count', 'lost_source_count INT NOT NULL DEFAULT 0 COMMENT ''关键来源丢失数量'' AFTER critical_regression_count');
CALL add_harness_run_column_if_missing('permission_regression_count', 'permission_regression_count INT NOT NULL DEFAULT 0 COMMENT ''权限相关回归用例数量'' AFTER lost_source_count');
CALL add_harness_run_column_if_missing('permission_leakage_count', 'permission_leakage_count INT NOT NULL DEFAULT 0 COMMENT ''权限泄露命中数量，大于 0 时阻断通过'' AFTER permission_regression_count');
CALL add_harness_run_column_if_missing('total_case_count', 'total_case_count INT NOT NULL DEFAULT 0 COMMENT ''本次运行参与评估的用例总数'' AFTER permission_leakage_count');
CALL add_harness_run_column_if_missing('passed_case_count', 'passed_case_count INT NOT NULL DEFAULT 0 COMMENT ''本次运行通过的用例数量'' AFTER total_case_count');
CALL add_harness_run_column_if_missing('metrics_json', 'metrics_json TEXT NOT NULL COMMENT ''聚合指标、版本上下文、stage 结果和策略快照，JSON 字符串'' AFTER passed_case_count');
CALL add_harness_run_column_if_missing('case_results_json', 'case_results_json TEXT NOT NULL COMMENT ''case 级 baseline/candidate 指标、答案和 trace 明细，JSON 字符串'' AFTER metrics_json');
CALL add_harness_run_column_if_missing('regression_cases_json', 'regression_cases_json TEXT NOT NULL COMMENT ''发生回归的用例列表，JSON 字符串'' AFTER case_results_json');
CALL add_harness_run_column_if_missing('failed_reasons_json', 'failed_reasons_json TEXT NOT NULL COMMENT ''门禁失败原因列表，JSON 字符串'' AFTER regression_cases_json');
CALL add_harness_run_column_if_missing('override_allowed', 'override_allowed TINYINT(1) NOT NULL DEFAULT 0 COMMENT ''是否允许人工覆盖非关键回归，1 表示允许'' AFTER failed_reasons_json');
CALL add_harness_run_column_if_missing('override_reason', 'override_reason VARCHAR(512) NOT NULL DEFAULT '''' COMMENT ''人工覆盖原因说明'' AFTER override_allowed');
CALL add_harness_run_column_if_missing('overridden_by', 'overridden_by BIGINT NULL COMMENT ''执行人工覆盖的用户ID，关联 sys_user.id'' AFTER override_reason');
CALL add_harness_run_column_if_missing('overridden_at', 'overridden_at DATETIME NULL COMMENT ''人工覆盖时间'' AFTER overridden_by');

DROP PROCEDURE IF EXISTS add_harness_run_column_if_missing;

SELECT COUNT(*) INTO @has_candidate_idx
FROM information_schema.STATISTICS
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME = 'kb_harness_run'
  AND INDEX_NAME = 'idx_kb_harness_run_candidate_version';
SET @sql = IF(
  @has_candidate_idx = 0,
  'ALTER TABLE kb_harness_run ADD KEY idx_kb_harness_run_candidate_version (candidate_version)',
  'SELECT 1'
);
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;
