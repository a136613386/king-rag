# faq-ingestion-retrieval Specification

## Purpose

定义 FAQ/问答对知识从知识库配置、文档上传、解析抽取、质量门禁、索引入库到检索问答的完整能力规范，确保 FAQ 数据可控入库、可追溯召回，并在高置信场景支持标准答案直出。

## Requirements

### Requirement: FAQ Knowledge Base Type
系统 SHALL 支持在创建或编辑知识库时显式设置知识库内容类型，用于指导后续上传、索引和检索策略。

#### Scenario: 创建 FAQ 知识库
- **WHEN** 用户创建知识库并选择 `FAQ`
- **THEN** 系统 SHALL 将知识库标记为 FAQ 优先检索，并在上传文档时默认使用 FAQ 解析策略

#### Scenario: 创建混合知识库
- **WHEN** 用户创建知识库并选择 `MIXED`
- **THEN** 系统 SHALL 同时允许普通正文文档和 FAQ 文档入库，并在检索时执行 FAQ 与正文联合策略

### Requirement: FAQ Document Upload Type
系统 SHALL 支持在上传文档时显式设置文档内容类型和解析策略，且允许选择自动识别。

#### Scenario: 上传 FAQ 文档
- **WHEN** 用户上传文档并选择 `FAQ_DOCUMENT`
- **THEN** 系统 SHALL 优先抽取结构化 question/answer pair，并将有效问答对写入 FAQ chunk

#### Scenario: 上传表格型问答对
- **WHEN** 用户上传 Excel 或 CSV 并选择 `TABLE_QA`
- **THEN** 系统 SHALL 按列表头映射抽取 question、answer、category、tags、source 字段，并按行生成 FAQ chunk

#### Scenario: 自动识别文档类型
- **WHEN** 用户上传文档并选择 `AUTO`
- **THEN** 系统 SHALL 根据文件结构、章节标题、表头和内容模式推断解析策略，并在任务结果中记录最终采用的策略和原因

### Requirement: FAQ Pair Extraction
系统 SHALL 从 FAQ 文档中抽取标准问答对，并保留可追溯的来源定位。

#### Scenario: 从文档 FAQ 章节抽取
- **WHEN** 文档包含 `FAQ`、`常见问题`、`Q&A`、`问答` 等章节
- **THEN** 系统 SHALL 识别问题行和答案段落，生成结构化问答对，并记录文档名、章节路径、页码和原始片段

#### Scenario: 问答对无法完整抽取
- **WHEN** 系统无法同时识别有效问题和有效答案
- **THEN** 系统 SHALL 将该条记录标记为低质量或拒绝入库，不得生成可直出的 FAQ chunk

### Requirement: FAQ Quality Gate
系统 SHALL 对 FAQ 问答对执行专用质量检查，并将结果写入质量门禁记录。

#### Scenario: FAQ 空值和重复检查
- **WHEN** FAQ 抽取完成
- **THEN** 系统 SHALL 统计空问题率、空答案率、答案过短率、重复问题率和相似重复率，并写入 `kb_quality_gate_result`

#### Scenario: FAQ 与正文冲突检查
- **WHEN** FAQ 答案与同文档正文存在金额、日期、风险等级、允许/禁止类结论冲突
- **THEN** 系统 SHALL 记录冲突数量和样例；关键冲突 SHALL 阻断该文档版本进入 `STAGED`

### Requirement: FAQ Index Metadata
系统 SHALL 在 MySQL manifest 和 Milvus 实体中保存 FAQ 专用元数据，以支持精确检索、语义检索和 trace 排查。

#### Scenario: 写入 FAQ chunk 元数据
- **WHEN** FAQ chunk 写入 `kb_chunk_manifest` 和 Milvus
- **THEN** 系统 SHALL 保存 `chunk_type=FAQ`、`faq_question`、`faq_answer`、`faq_category`、`faq_tags`、`faq_confidence`、`source_locator` 和 `permission_scope`

#### Scenario: FAQ 元数据参与 trace
- **WHEN** FAQ chunk 被召回、重排或选入上下文
- **THEN** 系统 SHALL 在 `retrieval_json` 和返回来源中记录 FAQ 元数据、命中方式和分数

### Requirement: FAQ Retrieval Strategy
系统 SHALL 根据知识库类型、文档类型和意图结果选择 FAQ 优先或 FAQ+正文混合检索策略。

#### Scenario: FAQ 知识库高置信直出
- **WHEN** 用户问题命中 FAQ 知识库中的单条高置信 FAQ 且答案可直接覆盖问题
- **THEN** 系统 SHALL 直接返回 FAQ 标准答案，不调用 LLM 生成

#### Scenario: 混合知识库中置信 FAQ
- **WHEN** 用户问题命中中置信 FAQ 且仍需要正文依据
- **THEN** 系统 SHALL 将 Top 1-2 条 FAQ 作为标准口径上下文，并继续检索正文 chunk 后统一重排

#### Scenario: 低置信 FAQ
- **WHEN** FAQ 命中分数低或问题需要综合正文条款解释
- **THEN** 系统 SHALL 不得让 FAQ 结果压过正文依据，不得仅凭低置信 FAQ 生成最终结论

### Requirement: FAQ Frontend Workflow
前端 SHALL 在知识库创建、文档上传和索引结果页面展示 FAQ 相关配置和结果。

#### Scenario: 创建知识库选择类型
- **WHEN** 用户打开知识库创建或编辑页面
- **THEN** 前端 SHALL 提供 `DOCUMENT`、`FAQ`、`MIXED` 类型选择，并展示当前类型

#### Scenario: 上传文档选择解析策略
- **WHEN** 用户上传文档
- **THEN** 前端 SHALL 提供文档内容类型选择，并在索引完成后展示 FAQ 抽取数量、有效数量和质量门禁结果
