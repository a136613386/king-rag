-- King RAG FAQ 入库与混合知识库扩展脚本
-- 适用数据库：MySQL 8.x
-- 说明：补齐知识库类型、文档内容类型、解析画像和 FAQ 抽取质量摘要字段。

DELIMITER $$

DROP PROCEDURE IF EXISTS add_column_if_missing $$
CREATE PROCEDURE add_column_if_missing(
  IN table_name_value VARCHAR(64),
  IN column_name_value VARCHAR(64),
  IN alter_statement_value TEXT
)
BEGIN
  IF NOT EXISTS (
    SELECT 1
    FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = table_name_value
      AND COLUMN_NAME = column_name_value
  ) THEN
    SET @ddl = alter_statement_value;
    PREPARE stmt FROM @ddl;
    EXECUTE stmt;
    DEALLOCATE PREPARE stmt;
  END IF;
END $$

CALL add_column_if_missing(
  'kb_knowledge_base',
  'kb_type',
  'ALTER TABLE kb_knowledge_base ADD COLUMN kb_type VARCHAR(32) NOT NULL DEFAULT ''DOCUMENT'' COMMENT ''知识库类型：DOCUMENT/FAQ/MIXED'' AFTER visibility_scope'
) $$

CALL add_column_if_missing(
  'kb_document',
  'content_type',
  'ALTER TABLE kb_document ADD COLUMN content_type VARCHAR(32) NOT NULL DEFAULT ''AUTO'' COMMENT ''文档内容类型：NORMAL_DOCUMENT/FAQ_DOCUMENT/TABLE_QA/RESUME_DOCUMENT/AUTO'' AFTER source_type'
) $$

CALL add_column_if_missing(
  'kb_document_version',
  'parse_profile',
  'ALTER TABLE kb_document_version ADD COLUMN parse_profile VARCHAR(32) NOT NULL DEFAULT ''AUTO'' COMMENT ''解析画像：NORMAL_DOCUMENT/FAQ_DOCUMENT/TABLE_QA/RESUME_DOCUMENT/AUTO'' AFTER review_status'
) $$

CALL add_column_if_missing(
  'kb_document_version',
  'faq_pair_count',
  'ALTER TABLE kb_document_version ADD COLUMN faq_pair_count INT NOT NULL DEFAULT 0 COMMENT ''抽取到的 FAQ 问答对数量'' AFTER parse_profile'
) $$

CALL add_column_if_missing(
  'kb_document_version',
  'valid_faq_pair_count',
  'ALTER TABLE kb_document_version ADD COLUMN valid_faq_pair_count INT NOT NULL DEFAULT 0 COMMENT ''通过质量校验的 FAQ 问答对数量'' AFTER faq_pair_count'
) $$

CALL add_column_if_missing(
  'kb_document_version',
  'faq_summary',
  'ALTER TABLE kb_document_version ADD COLUMN faq_summary TEXT NULL COMMENT ''FAQ 抽取与质量摘要，JSON 字符串'' AFTER valid_faq_pair_count'
) $$

UPDATE kb_document_version
SET faq_summary = '{}'
WHERE faq_summary IS NULL OR faq_summary = '';

DROP PROCEDURE IF EXISTS add_column_if_missing $$

DELIMITER ;
