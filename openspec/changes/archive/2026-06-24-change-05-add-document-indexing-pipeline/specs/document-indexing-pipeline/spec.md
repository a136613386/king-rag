## ADDED Requirements

### Requirement: Async Indexing Pipeline
系统 SHALL 从上传任务中异步执行索引状态机，并记录每个阶段的状态、耗时和错误信息。

#### Scenario: 执行索引任务
- **WHEN** 上传任务进入待索引状态
- **THEN** 系统 SHALL 按索引阶段顺序处理文件并更新任务状态

#### Scenario: 索引阶段失败
- **WHEN** 任一索引阶段发生不可恢复错误
- **THEN** 系统 SHALL 将任务标记为失败并记录失败阶段和错误原因

### Requirement: OCR For Scanned PDF
系统 SHALL 在入库链路中支持扫描 PDF OCR，并记录 OCR 置信度和报告。

#### Scenario: 识别扫描 PDF
- **WHEN** 索引任务检测到 PDF 需要 OCR
- **THEN** 系统 SHALL 渲染页面、执行 OCR、生成页级文本并保存 OCR 报告

#### Scenario: OCR 置信度过低
- **WHEN** OCR 平均置信度低于配置阈值
- **THEN** 系统 SHALL 阻止该文档版本自动进入可激活状态

### Requirement: Embedding And Milvus Index
系统 SHALL 使用本地 `models/bge-m3` 生成 chunk 向量，并将 chunk 文本、向量和权限元数据写入 Milvus。

#### Scenario: 写入 Milvus
- **WHEN** 文档切分和元数据构建完成
- **THEN** 系统 SHALL 为每个 chunk 写入向量、文本、版本信息、租户信息和权限过滤字段

### Requirement: OCR Risk Grading
系统 SHALL 对 OCR 结果执行四级风险分级，涉及金融敏感字段时进行额外判定。

#### Scenario: OCR 低风险自动通过
- **WHEN** OCR 平均置信度 >= 0.90，低置信行比例 < 5%，未命中金融敏感字段
- **THEN** 系统 SHALL 标记 OCR_LOW，自动进入后续清洗和切分

#### Scenario: OCR 高风险人工复核
- **WHEN** OCR 平均置信度 0.78-0.82，或金融敏感字段附近存在低置信文本
- **THEN** 系统 SHALL 标记 OCR_HIGH，进入局部人工复核，复核通过后才允许继续入库

#### Scenario: OCR 阻断级拒绝
- **WHEN** OCR 平均置信度 < 0.78，或关键字段无法识别
- **THEN** 系统 SHALL 标记 OCR_BLOCKED，拒绝写入 Milvus，要求重新扫描

### Requirement: Section Diff And Chunk Diff
系统 SHALL 在文档更新时执行 Section Diff + Chunk Diff 增量更新，优先复用未变更内容的向量。

#### Scenario: 章节未变更复用
- **WHEN** 新旧版本 `section_hash` 一致
- **THEN** 系统 SHALL 标记 SECTION_UNCHANGED，复用该章节下所有 chunk 的向量引用

#### Scenario: 章节变更触发 Chunk Diff
- **WHEN** 章节 `section_hash` 不一致
- **THEN** 系统 SHALL 执行 Chunk Diff，仅对 ADDED/MODIFIED chunk 重新 Embedding

#### Scenario: 模型升级禁止复用
- **WHEN** `embedding_model_version` 或 `chunk_schema_version` 发生变化
- **THEN** 系统 SHALL 禁止复用旧向量，执行全量重新 Embedding

### Requirement: Worker Lock And Task Scheduling
系统 SHALL 通过 MySQL 行锁实现 Worker 任务抢占、心跳保持和崩溃恢复。

#### Scenario: Worker 正常抢占任务
- **WHEN** Worker 扫描到 PENDING 任务
- **THEN** 系统 SHALL 使用 CAS 更新 `locked_by`/`locked_until`/`status=RUNNING`

#### Scenario: Worker 崩溃后任务恢复
- **WHEN** 任务 `locked_until` 过期且原 Worker 未刷新心跳
- **THEN** 系统 SHALL 允许其他 Worker 接管该任务

#### Scenario: 死信队列
- **WHEN** 任务重试次数超过 `max_retry`
- **THEN** 系统 SHALL 将任务标记为 DEAD_LETTER，保留原始错误和最后 stage

### Requirement: MySQL Milvus Consistency Compensation
系统 SHALL 在 MySQL 提交失败时进入补偿状态，后台补偿器定期修复不一致。

#### Scenario: Milvus 成功但 MySQL 失败
- **WHEN** Milvus 写入成功但 MySQL `kb_chunk_manifest` 提交失败
- **THEN** 系统 SHALL 标记 MYSQL_COMMIT_FAILED，后台补偿器按 `document_version_id` 清理孤儿 chunk 后重试

### Requirement: Index Quality Gate
系统 SHALL 在 `HARNESS_EVAL` 阶段执行入库质量门禁，只有通过质量检查的文档版本才允许进入 `STAGED`。

#### Scenario: 解析成功率不足时阻断入库
- **WHEN** 文档 `parse_success_rate` 低于 0.95
- **THEN** 系统 SHALL 标记质量门禁结果为 `BLOCK`，阻止文档版本进入 `STAGED`

#### Scenario: 低质量 chunk 比例超阈值
- **WHEN** `low_quality_chunk_ratio` 大于 0.10，或 `empty_chunk_ratio` 大于 0
- **THEN** 系统 SHALL 标记质量门禁结果为 `WARN` 或 `BLOCK`，并记录触发指标与样本 chunk

#### Scenario: FAQ 空值或重复率异常
- **WHEN** 解析器产出 FAQ 对，且 `faq_empty_ratio` 大于 0 或 `faq_duplicate_ratio` 大于 0.05
- **THEN** 系统 SHALL 阻止该 FAQ 数据直接进入可发布清单，并要求人工复核或回退到结构化修复

#### Scenario: FAQ 与正文冲突
- **WHEN** FAQ 答案与同文档正文中的金额、日期、等级或禁止/允许类结论发生冲突
- **THEN** 系统 SHALL 记录 `faq_body_conflict_count`，并将质量门禁结果至少标记为 `WARN`

#### Scenario: 无 FAQ 文档跳过 FAQ 指标
- **WHEN** 文档解析未产出 FAQ 结构
- **THEN** 系统 SHALL 将 `faq_empty_ratio`、`faq_duplicate_ratio` 和 `faq_body_conflict_count` 标记为 `N/A`，不得因此阻断普通正文文档入库

### Requirement: Index Manifest
系统 SHALL 在 MySQL 中记录索引 manifest 和章节 manifest，并将索引完成的文档版本置为待激活状态。

#### Scenario: 索引验收通过
- **WHEN** chunk 写入 Milvus 且 manifest 提交成功
- **THEN** 系统 SHALL 将文档版本标记为 `STAGED` 或可激活状态，而不是 `ACTIVE`

#### Scenario: 章节 manifest 记录
- **WHEN** 章节结构化完成
- **THEN** 系统 SHALL 写入 `kb_section_manifest` 表，记录章节层级、`section_hash` 和 `section_diff_status`
