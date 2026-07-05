## Why

当前 FAQ/问答对只依赖索引阶段从普通文档中自动识别，创建知识库和上传文档时无法显式声明内容类型，导致 FAQ 文档、普通制度文档、简历资料、表格型问答对在入库、质量检查和检索策略上边界不清。为提升问答对知识库的可控性和召回准确率，需要从知识库配置、文档上传、解析入库、质量门禁到检索直出建立完整 FAQ 链路。

## What Changes

- 新增知识库级内容类型配置，用于区分 `DOCUMENT`、`FAQ`、`MIXED`。
- 新增文档级内容类型和解析策略，用于区分 `NORMAL_DOCUMENT`、`FAQ_DOCUMENT`、`TABLE_QA`、`RESUME_DOCUMENT`、`AUTO`。
- 新增结构化 FAQ 问答对入库能力，支持从 Markdown/Word/PDF 的 FAQ 章节和 Excel/CSV 表格中抽取 question/answer pair。
- 新增 FAQ 专用质量检查，包括空问题/空答案、重复问题、相似重复、正文冲突和答案过短等。
- 优化 Milvus 元数据和 MySQL manifest，使 FAQ chunk 可按 `chunk_type=FAQ`、`faq_question`、`faq_answer`、`faq_category`、`faq_confidence` 参与检索和 trace。
- 优化问答检索策略：FAQ 知识库优先 FAQ 精确/语义匹配，混合知识库支持 FAQ 与正文联合检索，高置信 FAQ 可直出，中置信 FAQ 作为标准口径上下文，低置信 FAQ 不压过正文依据。
- 新增前端创建知识库和上传文档页面的类型选择，上传后展示 FAQ 抽取数量和质量检查结果。

## Capabilities

### New Capabilities
- `faq-ingestion-retrieval`: 覆盖 FAQ/问答对从知识库配置、文档上传、解析抽取、质量检查、索引入库到检索问答的完整能力。

### Modified Capabilities

## Impact

- 影响后端知识库模型、上传接口、索引 worker、解析/切分/质量门禁、Milvus payload、RAG 检索和上下文治理模块。
- 影响前端知识库创建页、文档上传页、文档详情/任务状态展示和问答来源展示。
- 需要新增或变更 MySQL 字段/表结构，并保持对已有 `DOCUMENT` 类型知识库的兼容。
- 不新增 Java 端；继续使用 Python FastAPI、MySQL、Redis、Milvus、本地 BGE-M3 和 CrossEncoder。
