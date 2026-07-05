## 0. 数据库基线

- [x] 0.1 新增 `database/init/005_document_indexing_pipeline.sql`，创建 `kb_section_manifest`、`kb_chunk_manifest`、`kb_ocr_report`、`kb_quality_gate_result`、`kb_diff_audit`。
- [x] 0.2 在 `005_document_indexing_pipeline.sql` 中补充 `kb_document_version` 必需字段：`last_job_id`、`parse_mode`、`parser_name`、`parser_version`、`ocr_risk_level`、`quality_gate_result`、`review_status`、`indexed_at`、`staged_at`。
- [x] 0.3 校准 `kb_index_job.status`、`kb_index_job.current_stage` 的注释和枚举约束，明确 12 个主流水线阶段与任务异常状态的边界。
- [x] 0.4 更新 ORM model、数据库初始化 README 和字段注释，确保表职责与设计文档一致。

## 1. 索引任务执行器与调度

- [x] 1.1 实现索引任务状态机和阶段状态更新（12 个主流水线阶段）。
- [x] 1.2 实现 Worker 锁机制：`locked_by`/`locked_until`/`heartbeat_at` 抢占与心跳刷新。
- [x] 1.3 实现任务重试（指数退避）、失败记录和阶段耗时记录。
- [x] 1.4 实现死信队列：超过 `max_retry` 进入 DEAD_LETTER，保留原始错误和最后 stage。
- [x] 1.5 实现上传任务到索引任务的消费入口。

## 2. 文档解析与 OCR

- [x] 2.1 实现 PDF、Word、文本文件解析适配。
- [x] 2.2 实现内容清洗、章节结构提取和页码定位，写入 `kb_section_manifest` 表。
- [x] 2.3 实现扫描 PDF OCR，包含 PyMuPDF 渲染、PaddleOCR 识别和 OCR 报告。
- [x] 2.4 实现 OCR 四级风险分级（OCR_LOW/MEDIUM/HIGH/BLOCKED）和金融敏感字段检测。
- [x] 2.5 实现 `kb_ocr_report` 表写入，OCR_BLOCKED 时阻断后续索引阶段。

## 3. Chunk、Embedding 与 Milvus

- [x] 3.1 实现 Parent-Child Chunk 切分策略和元数据构建。
- [x] 3.2 实现 Section Diff + Chunk Diff 增量更新：`section_hash`/`chunk_hash` 比较，差异状态判定（UNCHANGED/ADDED/MODIFIED/DELETED/MOVED），向量复用与重新 Embedding。
- [x] 3.3 接入本地 `models/bge-m3` Embedding，`embedding_model_version` 变化时禁止复用旧向量。
- [x] 3.4 创建 Milvus collection schema（dense + sparse 双向量字段，中文 analyzer）。
- [x] 3.5 写入 chunk 文本、向量和权限过滤元数据。

## 4. Manifest 与补偿

- [x] 4.1 实现 MySQL `kb_chunk_manifest` 写入和文档版本状态更新。
- [x] 4.2 实现 MySQL-Milvus 一致性补偿：MYSQL_COMMIT_FAILED 检测 → 孤儿 chunk 清理 → 重试。
- [x] 4.3 实现入库质量门禁指标计算：`parse_success_rate`、低质量 chunk 比例、空/重复 chunk 比例、FAQ 空值/重复率和 FAQ/正文冲突检测。
- [x] 4.4 实现质量门禁三级结果（PASS/WARN/BLOCK）和人工复核流转，只有 PASS 或复核通过后才允许进入 `STAGED`。
- [x] 4.5 实现索引验收检查和可激活状态（STAGED）。
- [x] 4.6 添加索引链路日志、质量门禁日志和 Diff 审计记录。

## 5. 验证

- [x] 5.1 添加普通 PDF、扫描 PDF、Word、文本索引测试。
- [x] 5.2 验证索引完成后版本仍不是 `ACTIVE`（必须为 STAGED）。
- [x] 5.3 验证 Milvus 元数据包含租户、版本和权限过滤字段。
- [x] 5.4 验证 Section Diff + Chunk Diff 增量更新：仅变更 chunk 重新 Embedding。
- [x] 5.5 验证 Worker 锁超时后任务被其他 Worker 接管。
- [x] 5.6 验证 OCR_BLOCKED 文档未写入 Milvus。
- [x] 5.7 验证 Milvus 成功但 MySQL 失败时的补偿流程。
- [x] 5.8 验证低质量 chunk 比例超阈值时文档不能进入 `STAGED`。
- [x] 5.9 验证 FAQ 空值/重复率异常时进入 WARN 或 BLOCK。
- [x] 5.10 验证 FAQ/正文冲突命中时触发质量门禁并保留审计记录。
