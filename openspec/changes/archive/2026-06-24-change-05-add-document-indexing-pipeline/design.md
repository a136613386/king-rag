## Context

索引链路是 RAG 知识库质量的核心。PRD 已确认第一阶段使用本地 `models/bge-m3`，支持扫描 PDF OCR，并且上传内容必须先进入 `STAGED`，经过激活后才可上线。

## Goals / Non-Goals

**Goals:**
- 消费上传任务并异步执行索引。
- 支持文档解析、OCR、清洗、结构化和 chunk 切分。
- 使用本地 BGE-M3 生成向量。
- 写入 Milvus，并写入 MySQL manifest。
- 支持索引验收、失败状态、低置信度复核和待激活状态。
- 支持入库质量门禁，阻断明显低质量内容进入 `STAGED`。

**Non-Goals:**
- 不实现在线知识问答。
- 不实现 CrossEncoder 重排。
- 不执行 LLM 回答生成。
- 不自动激活索引结果。

## Decisions

- 索引主流水线阶段固定为 12 个：`FILE_VALIDATE` → `STORE_RAW_FILE` → `PARSE_DOCUMENT` → `OCR_RECOGNIZE` → `CONTENT_CLEAN` → `SECTION_STRUCT` → `CHUNK_SPLIT` → `METADATA_BUILD` → `EMBEDDING` → `MILVUS_INDEX` → `MYSQL_COMMIT` → `HARNESS_EVAL`。
- `WAITING_REVIEW`、`MYSQL_COMMIT_FAILED`、`FAILED`、`DEAD_LETTER` 等仅作为任务状态或补偿状态存在，不计入索引主流水线阶段数。
- OCR 仅在入库链路执行，不在在线问答链路执行。
- OCR 使用 PyMuPDF 渲染 PDF 页面，PaddleOCR 识别文本，并记录页级文本、行数、平均置信度和报告路径。
- OCR 必须执行风险分级（OCR_LOW/MEDIUM/HIGH/BLOCKED），涉及金额、账号、日期、合同编号等金融敏感字段时进行额外风险判定。OCR_BLOCKED 不得写入 Milvus。
- Milvus chunk 元数据必须包含 `tenant_id`、`kb_id`、`kb_version`、`document_id`、`document_version_id`、权限过滤字段和来源定位字段。
- MySQL manifest 是权威索引清单，Milvus 用于召回，不作为业务状态权威。
- 文档更新采用 Section Diff + Chunk Diff 两层差异策略：先比较 `section_hash` 判定章节状态（UNCHANGED/ADDED/MODIFIED/DELETED/MOVED），再在 MODIFIED 章节内比较 `chunk_hash` 判定 chunk 状态（UNCHANGED/ADDED/MODIFIED/DELETED）。仅对新增/变更的 chunk 重新 Embedding，复用未变更 chunk 的向量引用。embedding_model_version 或 chunk_schema_version 变化时禁止复用旧向量。
- 任务调度采用 MySQL 队列表 + Worker 锁机制：Worker 通过 `locked_by`/`locked_until`/`heartbeat_at` 字段抢占任务，长任务定期刷新心跳，锁超时后其他 Worker 可接管。
- Milvus 写入成功但 MySQL 提交失败时，任务进入补偿状态（MYSQL_COMMIT_FAILED），后台补偿器按 `document_version_id` 清理孤儿 chunk 后重试。
- `HARNESS_EVAL` 阶段增加入库质量门禁，至少输出 `parse_success_rate`、`low_quality_chunk_ratio`、`empty_chunk_ratio`、`duplicate_chunk_ratio`、`faq_empty_ratio`、`faq_duplicate_ratio` 和 `faq_body_conflict_count`。
- 入库质量门禁采用 `PASS` / `WARN` / `BLOCK` 三级结果：
  - `PASS`：允许文档版本进入 `STAGED`。
  - `WARN`：要求人工复核后才允许进入 `STAGED`。
  - `BLOCK`：直接失败，不允许进入 `STAGED`，也不得写入可发布清单。
- 首期默认门槛固定为：`parse_success_rate >= 0.95`、`low_quality_chunk_ratio <= 0.10`、`empty_chunk_ratio = 0`、`duplicate_chunk_ratio <= 0.10`、`faq_empty_ratio = 0`、`faq_duplicate_ratio <= 0.05`、`faq_body_conflict_count = 0`。后续如需调优，必须通过配置版本化管理。
- FAQ 质量检查仅在解析器产出 FAQ 对时执行；若文档未产出 FAQ 结构，则 `faq_*` 指标记为 `N/A`，不得因此阻断普通正文文档入库。
- FAQ/正文冲突检测首期采用规则化校验：比较 FAQ 答案与同文档命中章节中的金额、日期、等级、禁止/允许类结论是否一致；命中冲突时至少进入 `WARN`，关键制度字段冲突时进入 `BLOCK`。

## Database Schema

### 复用现有表，不新增结构

- `kb_knowledge_base`：知识库主表，继续作为知识库归属和 `active_version` 指针的权威来源。
- `kb_document`：文档主表，继续保存文档归属、文档名称和 `latest_version_id`。
- `kb_version` / `kb_version_document_snapshot`：继续负责知识库发布快照，不承接索引中间态。
- `kb_harness_run`：继续保存 Harness/验收运行结果，不承担章节、chunk、OCR 或质量门禁明细。

### 复用现有表，并补充字段

- `kb_document_version`：文档版本生命周期主表，继续作为“某次上传/重建后的版本实体”。
  - 保留现有字段：`status`、`chunk_count`、`file_hash`、`storage_uri`、`mime_type` 等。
  - 新增 `last_job_id`：最近一次索引任务主键ID，便于从版本反查任务。
  - 新增 `parse_mode`：解析模式，固定枚举 `DIRECT_TEXT/OCR/MIXED`。
  - 新增 `parser_name` / `parser_version`：记录本次解析器实现和版本，便于审计与回放。
  - 新增 `ocr_risk_level`：记录最终 OCR 风险结论，固定枚举 `OCR_LOW/OCR_MEDIUM/OCR_HIGH/OCR_BLOCKED/N_A`。
  - 新增 `quality_gate_result`：记录最终质量门禁结论，固定枚举 `PASS/WARN/BLOCK/N_A`。
  - 新增 `review_status`：人工复核状态，固定枚举 `NOT_REQUIRED/PENDING/APPROVED/REJECTED`。
  - 新增 `indexed_at`：索引链路成功完成时间。
  - 新增 `staged_at`：版本进入 `STAGED` 的时间。
- `kb_index_job`：索引任务主表，继续作为 Worker 调度和任务补偿的权威来源。
  - 保留现有锁字段：`locked_by`、`locked_until`、`heartbeat_at`。
  - `status` 固定为 `PENDING/RUNNING/WAITING_REVIEW/SUCCEEDED/FAILED/DEAD_LETTER/MYSQL_COMMIT_FAILED/CANCELLED`。
  - `current_stage` 只允许取 12 个主流水线阶段之一。
- `kb_index_job_stage`：阶段流水表，继续记录每个 stage 的输入摘要、输出摘要、耗时和错误，不承接最终业务结论。

### 新增表

- `kb_section_manifest`：章节级权威清单，一行代表一个文档版本中的一个章节节点。
  - 主关联字段：`tenant_id`、`kb_id`、`document_id`、`document_version_id`。
  - 结构字段：`section_key`、`parent_section_id`、`level`、`order_no`、`title`、`section_path`。
  - 定位字段：`page_start`、`page_end`、`source_locator_json`。
  - 质量字段：`char_count`、`token_count`、`section_hash`。
  - Diff 字段：`section_diff_status`、`previous_section_id`。
  - 约束：同一 `document_version_id + section_key` 唯一。
- `kb_chunk_manifest`：chunk 级权威清单，一行代表一个可检索或可复用的 chunk。
  - 主关联字段：`tenant_id`、`kb_id`、`document_id`、`document_version_id`、`section_id`。
  - 分层字段：`parent_chunk_id`、`chunk_type`（`PARENT/CHILD`）、`chunk_index`。
  - 内容字段：`chunk_text`、`chunk_hash`、`char_count`、`token_count`。
  - 定位字段：`page_start`、`page_end`、`source_start_offset`、`source_end_offset`。
  - Diff/复用字段：`diff_status`、`reused_from_chunk_id`。
  - 向量字段：`embedding_model_version`、`chunk_schema_version`、`milvus_collection`、`milvus_partition`、`milvus_entity_id`。
  - 过滤字段：`permission_scope_json`、`source_locator_json`。
  - 约束：同一 `document_version_id + chunk_type + chunk_index` 唯一。
- `kb_ocr_report`：OCR 摘要结果表，一行代表一个文档版本的一次 OCR 结果。
  - 主关联字段：`tenant_id`、`kb_id`、`document_id`、`document_version_id`、`job_id`。
  - 引擎字段：`engine_name`、`engine_version`、`page_count`、`recognized_page_count`。
  - 质量字段：`avg_confidence`、`low_conf_line_ratio`、`risk_level`、`sensitive_hit_count`。
  - 结果字段：`blocked_reason`、`report_uri`、`page_metrics_json`。
  - 作用：作为 OCR 阶段的权威摘要，不把页级明细拆成独立表，页级细节统一进报告文件或 JSON。
- `kb_quality_gate_result`：入库质量门禁结果表，一行代表一个文档版本的一次门禁判定。
  - 主关联字段：`tenant_id`、`kb_id`、`document_id`、`document_version_id`、`job_id`。
  - 指标字段：`parse_success_rate`、`low_quality_chunk_ratio`、`empty_chunk_ratio`、`duplicate_chunk_ratio`、`faq_empty_ratio`、`faq_duplicate_ratio`、`faq_body_conflict_count`。
  - 结论字段：`gate_result`、`issue_summary_json`、`sampled_chunk_ids_json`。
  - 复核字段：`review_status`、`review_reason`、`reviewed_by`、`reviewed_at`。
  - 作用：作为 `HARNESS_EVAL` 阶段的权威输出，是否允许进 `STAGED` 以此表为准。
- `kb_diff_audit`：增量更新审计表，一行代表一次新旧版本对比的摘要结果。
  - 主关联字段：`tenant_id`、`kb_id`、`document_id`、`document_version_id`、`previous_document_version_id`、`job_id`。
  - 章节统计字段：`section_added_count`、`section_modified_count`、`section_deleted_count`、`section_moved_count`、`section_unchanged_count`。
  - chunk 统计字段：`chunk_added_count`、`chunk_modified_count`、`chunk_deleted_count`、`chunk_reused_count`。
  - 结果字段：`full_rebuild_required`、`reason_code`、`detail_uri`。
  - 作用：沉淀 Section Diff + Chunk Diff 的审计证据，便于解释为什么复用或重建向量。

### SQL 交付边界

- `change-05` 必须新增 `database/init/005_document_indexing_pipeline.sql`。
- `005_document_indexing_pipeline.sql` 负责：
  - 创建 `kb_section_manifest`、`kb_chunk_manifest`、`kb_ocr_report`、`kb_quality_gate_result`、`kb_diff_audit`。
  - 扩展 `kb_document_version` 必需字段。
  - 按需调整 `kb_index_job` 状态注释，确保与 Worker/补偿状态一致。
- 所有新增表和新增字段必须提供 MySQL `COMMENT`，且索引、唯一键和外键在 SQL 中一次性定义清楚。

## Risks / Trade-offs

- OCR 质量不稳定会影响召回 → 低置信度结果进入复核或失败状态，不允许自动激活；引入 OCR 风险分级（LOW/MEDIUM/HIGH/BLOCKED）避免低质量文本污染检索。
- 本地 BGE-M3 加载耗时较长 → 服务启动或索引前进行模型预热和失败提示。
- Milvus 写入成功但 MySQL 提交失败可能造成孤儿数据 → 使用 manifest 状态和可重试清理机制，后台补偿器定期扫描并修复。
- chunk 策略不稳定会影响后续问答质量 → 首期固定 chunk 参数并记录版本，后续可调优。
- Section Diff + Chunk Diff 误判可能导致错误复用旧向量 → embedding_model_version 或 chunk_schema_version 变更时强制全量重建，Diff 结果写入审计表。
- Worker 崩溃可能导致任务死锁 → locked_until 过期后任务可被其他 Worker 接管，长任务定期刷新 heartbeat_at。
- OCR_BLOCKED 文档无法自动入库 → 提供人工复核入口和重新扫描引导。
- 质量门槛过严可能提高人工复核量 → 首期固定阈值并记录审计结果，积累样本后再调优。
