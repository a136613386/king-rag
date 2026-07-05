# 企业级金融 RAG 知识库 PRD

## 1. 文档信息

| 项目 | 内容 |
| --- | --- |
| PRD 名称 | 企业级金融 RAG 知识库 |
| 所属项目 | king-rag |
| 文档版本 | v1.0 |
| 日期 | 2026-06-23 |
| Owner | 徐伟群 |
| 技术方向 | Python FastAPI + RAG + 知识库前端 + 金融业务后端基础 |
| 状态 | Draft |
| 参考文档 | `docs/PRD-index-upload.md` |

## 2. 背景

金融业务系统中存在大量制度、合规、风控、产品说明、投顾材料、运营手册和客户服务知识。这些知识通常分散在 PDF、Word、Excel、Markdown、系统配置和业务数据库中，存在以下问题：

- 文档来源分散，版本混乱，业务人员难以确认答案依据。
- 普通关键词搜索无法处理复杂语义问题，制度类、风控类问题命中率低。
- 金融知识具有权限边界，客户、账户、产品、部门、角色之间存在严格隔离要求。
- 大模型直接回答容易产生幻觉，不适合金融合规、风控、投顾支持等高风险场景。
- 当前项目尚未建设 Java 业务端，第一阶段需要由 Python FastAPI 承担知识库后端能力，并直接为前端页面提供 API。

本项目需要建设一个企业级 RAG 知识库服务，以 Python FastAPI 为核心实现，支撑金融知识问答、业务支持、合规检索、制度解释和后续金融数据智能分析能力。

## 3. 问题陈述

系统需要在金融业务权限约束下，将非结构化文档和业务知识转化为可检索、可追溯、可审计的知识服务，并通过 RAG 链路向业务系统提供稳定的问答能力。

核心问题不是简单上传文档并向量化，而是要解决：

1. 文档如何解析、切分、向量化、版本化和审计。
2. 查询如何进行意图识别、权限过滤、混合检索、重排和回答生成。
3. 答案如何返回来源、置信度、拒答原因和审计记录。
4. Python FastAPI 如何先自建知识库、文档、会话、权限和审计等基础能力，并为未来金融业务后端集成预留扩展点。

## 4. 目标

1. 建设一个可独立部署的 Python FastAPI RAG 服务。
2. 支持金融知识文档上传、解析、切分、向量化、检索和问答。
3. 支持基于租户、部门、角色、用户、知识库、文档级别的权限过滤。
4. 支持 BM25 + 向量混合检索、RRF 融合、CrossEncoder 重排和来源溯源。
5. 支持低置信度拒答、敏感问题兜底、回答质量控制和审计日志。
6. 实现知识库相关前端页面，包括知识库管理、文档上传、索引状态查看和知识问答。
7. 为后续 NL2SQL、金融数据智能分析、SQL + RAG 混合问答、Java/外部业务系统集成预留扩展接口。

## 5. 非目标

1. 本期不实现完整金融交易系统、CRM 系统或账户管理系统。
2. 本期不直接修改核心交易、清算、估值或财务入账数据。
3. 本期不让大模型直接执行写操作、审批操作或资金相关操作。
4. 本期不承诺完全替代人工合规审核，系统只提供可追溯的辅助问答。
5. 本期不实现复杂企业门户、组织架构管理、审批流和完整低代码管理后台，只实现知识库核心页面。

## 6. 目标用户

| 用户 | 说明 |
| --- | --- |
| 金融业务人员 | 查询制度、产品、客户服务、操作流程、风控规则等知识 |
| 合规/风控人员 | 查询合规条款、风险控制规则、审计依据和制度来源 |
| 客户经理/投顾人员 | 查询产品说明、客户服务话术、投后支持知识 |
| 知识库管理员 | 管理知识库、文档、权限、版本和索引任务 |
| 系统管理员 | 配置模型、Embedding、Milvus、权限同步和服务监控 |
| 前端用户 | 通过 Web 页面上传文档、查看任务状态、发起知识问答和查看来源 |
| 未来业务系统 | 后续作为调用方接入知识库问答、权限上下文和业务上下文 |

## 7. 假设

1. 当前项目第一阶段没有 Java 端，Python FastAPI 需要提供知识库后端、用户上下文占位、权限校验和前端 API。
2. 前端页面直接调用 Python FastAPI API，后续再扩展对接 Java 或其他业务系统。
3. 主数据和审计数据优先保存在 MySQL；向量和检索 metadata 保存在 Milvus。
4. Redis 用于会话上下文、任务状态缓存和限流。
5. 第一阶段优先支持中文金融知识问答。

## 8. 用户故事

1. 作为业务人员，我希望输入自然语言问题后获得有来源依据的答案，以便快速理解制度和业务规则。
2. 作为合规人员，我希望答案必须标明文档、章节、页码和命中片段，以便审计和复核。
3. 作为知识库管理员，我希望上传文档后能查看解析、切分、向量化和索引状态，以便定位失败原因。
4. 作为系统管理员，我希望不同部门、角色和用户只能检索授权范围内的知识，以便避免越权访问。
5. 作为前端用户，我希望在知识问答页面连续追问，并能查看每个答案引用了哪些文档片段。
6. 作为产品负责人，我希望系统在低置信度或无依据时拒答，以便降低金融误导风险。

## 9. 功能需求

### 9.1 知识库管理

FR-001: 系统必须支持创建、更新、停用和查询知识库。

FR-002: 每个知识库必须绑定租户、业务域、可见范围和默认权限策略。

FR-003: 知识库必须支持以下业务域分类：合规制度、风控规则、产品资料、客户服务、操作手册、投后支持、财务制度。

FR-004: 系统必须记录知识库创建人、更新人、创建时间、更新时间和状态。

### 9.2 文档管理

文档上传、索引任务、版本激活和回滚链路以 `docs/PRD-index-upload.md` 为专项参考文档。本文档只定义企业级 RAG 知识库对上传能力的集成要求；凡涉及文件校验、原始文件存储、索引任务阶段、文档版本状态、Harness 门禁、Active Version 切换和回滚的细节，优先遵循 `PRD-index-upload.md`。

FR-005: 系统必须支持上传 PDF、DOCX、TXT、Markdown、CSV、XLSX 文件。

FR-006: 系统必须计算文件 sha256、文件大小、文件类型、上传人和上传时间。

FR-007: 系统必须拒绝空文件、非法后缀、超出大小限制和无法识别 MIME 类型的文件。

FR-008: 文档必须保存原始文件 URI，不得只保存解析后的文本。

FR-009: 文档必须支持版本管理，新版本不得直接覆盖旧版本。

FR-UP-001: 系统必须遵循“上传不等于上线”原则，上传成功只代表创建 document、document_version 和 indexing_job，不代表文档已可被线上问答检索。

FR-UP-002: 新上传或替换文件必须先进入 INDEXING 状态，索引完成后进入 STAGED 状态，未通过 Harness 门禁（`kb_harness_run.status = PASSED`）前不得激活为 Active Version。

FR-UP-003: 上传链路必须异步执行解析、OCR、清洗、结构化、Parent-Child Chunk、Metadata 构建、Embedding、Milvus 写入和 MySQL manifest 入库。

FR-UP-004: 上传接口不得在 HTTP 请求生命周期内等待 OCR、Embedding 或 Milvus 写入完成。

FR-UP-005: 线上检索必须只查询当前知识库 Active Version，不得命中 STAGED、INDEX_FAILED、ARCHIVED 或 CANCELLED 版本的 chunk。

FR-UP-006: 文档替换、OCR 人工修订、清洗规则升级、Chunk 策略升级、Embedding 模型升级和权限 metadata 变更必须创建新版本或专门的 metadata patch job，不能直接覆盖当前 Active Version。

FR-UP-007: MySQL 必须作为文档生命周期、版本状态、索引任务、chunk manifest、Harness 报告、激活记录和审计日志的权威数据源。

FR-UP-008: Milvus 只作为向量检索和 metadata filter 存储，不得作为文档生命周期状态的权威来源。

FR-UP-009: 每个索引任务必须记录阶段状态、输入产物、输出产物、耗时、错误码、错误摘要、重试次数和补偿状态。

FR-UP-010: Active Version 激活和回滚必须通过 MySQL 事务完成，并记录 previous_active_version、操作人、操作时间和原因。

### 9.3 文档解析与切分

FR-010: 系统必须按文件类型调用对应解析器，将文档转换为统一 Document 对象。

FR-011: PDF 文档必须尽可能保留页码信息。

FR-012: Word 和 Markdown 文档必须尽可能保留标题层级。

FR-013: Excel 和 CSV 文档必须按 sheet、表头、行号、单元格键值构造结构化文本。

FR-014: 系统必须支持 Parent-Child Chunk 策略，父块用于上下文完整性，子块用于向量检索。

FR-015: 每个 chunk 必须包含 chunk_id、document_id、document_version_id、knowledge_base_id、section_path、page_no、source_hash 和权限 metadata。

FR-OCR-001: 系统第一阶段必须支持扫描 PDF 的 OCR 处理，参考 `D:\heima\04_代码\knowforge-rag-platform` 中 `qa_core/indexing/ocr_documents.py` 和 `scripts/ocr/run_offline_ocr.py` 的实现。

FR-OCR-002: OCR 必须发生在文档上传索引链路中，不得进入在线问答实时链路。

FR-OCR-003: 扫描 PDF 必须使用 PyMuPDF 渲染页面，再交给 PaddleOCR 识别，并记录页级文本、行数、平均置信度和 OCR 报告。

FR-OCR-004: OCR 平均置信度低于阈值的文档不得自动进入可激活版本，必须进入失败或人工复核状态。

### 9.4 向量化与索引

FR-016: 系统必须支持可配置 Embedding 模型，第一阶段使用当前项目本地模型 `models/bge-m3`。

FR-017: 系统必须将 child chunk 写入 Milvus，并保存 dense vector 和检索 metadata。

FR-018: 系统必须将 chunk manifest 写入 MySQL，用于审计和来源追溯。

FR-019: 索引任务必须支持状态查询，并与 `PRD-index-upload.md` 的任务阶段对齐，至少覆盖 FILE_VALIDATE、STORE_RAW_FILE、PARSE_DOCUMENT、OCR_RECOGNIZE、CONTENT_CLEAN、SECTION_STRUCT、CHUNK_SPLIT、METADATA_BUILD、EMBEDDING、MILVUS_INDEX、MYSQL_COMMIT、HARNESS_EVAL、ACTIVATE。

FR-020: 索引失败必须记录失败阶段、错误码、错误摘要、重试次数和最后失败时间。

FR-021: 系统第一阶段必须启用 CrossEncoder 重排，默认使用当前项目本地模型 `models/bge-reranker-large`。

### 9.5 权限控制

FR-022: 系统必须支持租户级、知识库级、文档级、部门级、角色级和用户级权限过滤。

FR-023: 查询请求必须携带 permission_context，包括 tenant_id、user_id、department_ids、role_codes 和可访问知识库范围。

FR-024: Milvus 检索必须使用 metadata filter 过滤无权限 chunk。

FR-025: MySQL 来源详情查询必须再次校验权限，不能只依赖向量库过滤。

FR-026: 缺少权限上下文的查询请求必须被拒绝。

### 9.6 问答链路

QA-001: 系统必须提供统一问答 API，接收 query、session_id、knowledge_base_ids、permission_context 和业务上下文。

QA-002: 系统必须支持查询预处理，包括敏感词检测、问题改写、会话上下文补全和业务域识别。

QA-003: 系统必须支持 BM25 + 向量混合检索。

QA-004: 系统必须支持 RRF 融合排序。

QA-005: 系统第一阶段必须启用 CrossEncoder 重排；仅允许在本地调试或故障降级时通过配置关闭，生产默认开启。

QA-006: 系统必须将进入 LLM 的上下文限制在用户有权限访问的来源范围内。

QA-007: 系统必须要求 LLM 基于检索上下文回答，不得在无依据时编造答案。

QA-008: 系统必须返回 answer、sources、confidence、trace_id、session_id 和 refusal_reason。

QA-009: 当命中文档不足、置信度低或问题超出知识库范围时，系统必须拒答或提示补充信息。

### 9.7 会话与上下文

SESSION-001: 系统必须支持多轮会话，保存用户最近问题、系统回答、命中来源和必要上下文。

SESSION-002: 会话上下文必须设置过期时间，第一阶段默认 24 小时。

SESSION-003: 多轮追问必须基于上一轮问题进行 query rewrite，但不得绕过权限过滤。

### 9.8 审计与可观测性

AUDIT-001: 每次问答请求必须记录 trace_id、用户、租户、问题、命中的知识库、来源文档、耗时、模型、token 用量和是否拒答。

AUDIT-002: 系统必须记录检索阶段结果，包括 vector_top_k、bm25_top_k、rerank_top_k 和最终上下文。

AUDIT-003: 系统必须支持按 trace_id 查询完整链路日志。

AUDIT-004: 系统不得在普通日志中明文输出敏感客户信息、证件号、手机号、账户号等字段。

### 9.9 Python 知识库业务后端基础

FR-042: 系统必须在 Python FastAPI 中提供第一阶段可用的用户上下文和权限上下文能力，至少支持 tenant、user、department、role 的占位建模和请求级校验。

FR-043: 系统必须支持业务上下文透传，包括客户号、账户号、产品代码、机构号、业务线等字段，但第一阶段默认不得直接查询外部业务库。

FR-044: 系统必须为后续金融数据智能分析预留 tool/intent 扩展点，支持将问题路由到 FAQ、RAG、SQL、Hybrid 或 Clarify。

FR-045: 第一阶段 RAG 回答不得生成可直接执行的投资建议、交易建议或资金操作指令。

FR-046: 涉及客户隐私、账户数据、交易数据的问题，若未接入受控业务数据查询工具，系统必须拒答或提示需要授权数据接口。

FR-047: 系统必须预留外部业务系统集成接口，后续可由 Java 或其他业务后端传入可信用户身份、权限上下文和业务上下文。

### 9.10 前端页面需求

FE-001: 系统必须提供知识库列表页面，展示知识库名称、业务域、文档数、当前 Active Version、最近更新时间和状态。

FE-002: 系统必须提供知识库详情页面，展示文档列表、文档版本、索引状态、上传人、上传时间和可用操作。

FE-003: 系统必须提供文档上传页面，支持选择知识库、选择文件、填写文档标题、业务域、标签和权限范围。

FE-004: 文档上传成功后，前端必须展示 document_id、document_version_id、job_id 和当前任务状态，不得提示“已上线”或“已可检索”。

FE-005: 系统必须提供索引任务状态页面或任务状态区域，展示文件校验、解析、清洗、切分、Embedding、Milvus 写入、MySQL 入库、Harness、激活等阶段状态。

FE-006: 系统必须提供知识问答页面，支持选择知识库、输入问题、发送查询、查看回答、查看来源、继续追问和清空会话。

FE-007: 问答结果必须展示来源文档、章节路径、页码、片段摘要、置信度和 trace_id。

FE-008: 当系统拒答时，前端必须展示拒答原因，例如无相关上下文、无权限、低置信度或问题超出范围。

FE-009: 前端必须区分 INDEXING、STAGED、INDEX_FAILED、ARCHIVED 等版本状态，关联展示 Harness 运行结果，并明确标识当前 `active_version` 对应的快照（高亮"线上"标记由 `kb_knowledge_base.active_version` 决定，而非 `document_version.status`）。

FE-010: 前端必须提供基础错误态、加载态和空态，包括上传失败、索引失败、无知识库、无文档、无问答结果和依赖不可用。

FE-011: 第一阶段前端采用独立前端工程，由开发者手动执行 `npm run dev` 启动；前端框架由实现阶段自行选择，但必须支持配置化 API Base URL。

### 9.11 登录、用户、角色与权限

AUTH-001: 系统第一阶段必须实现登录能力，未登录用户不得访问知识库管理、文档上传和知识问答页面。

AUTH-002: 系统必须提供用户表、角色表、权限表、用户角色关联表和角色权限关联表。

AUTH-003: 系统必须支持至少三类内置角色：系统管理员、知识库管理员、普通业务用户。

AUTH-004: 系统必须支持权限码控制，第一阶段至少包括知识库查看、知识库管理、文档上传、文档激活、知识问答、用户管理、角色管理。

AUTH-005: 用户登录成功后，后端必须签发访问令牌或安全会话，并在每次 API 请求中解析出 user_id、tenant_id、department_ids、role_codes 和 permission_codes。

AUTH-006: 密码必须使用不可逆哈希存储，不得明文保存或写入日志。

AUTH-007: 前端必须根据用户权限隐藏或禁用无权限操作；后端必须进行最终权限校验，不能只依赖前端控制。

### 9.12 意图识别、路由与多轮追问

INTENT-001: 系统必须明确区分 `intent` 和 `route`。`intent` 表示用户问题类型，`route` 表示系统处理路径。

INTENT-002: 第一阶段必须定义 10 类意图，其中 8 类上线处理，2 类作为后续金融数据分析预留。

| intent | 是否一期处理 | 说明 |
| --- | --- | --- |
| `GREETING` | 是 | 你好、你是谁、寒暄 |
| `HELP` | 是 | 用户询问系统能力、使用方式 |
| `FAQ_QUERY` | 是 | 标准高频问题 |
| `KNOWLEDGE_QUERY` | 是 | 制度、合规、产品、风控等知识问答 |
| `FOLLOW_UP` | 是 | 多轮追问、省略主语、依赖上下文的问题 |
| `CLARIFY_REQUIRED` | 是 | 问题缺少必要条件，需要反问 |
| `SENSITIVE_RESTRICTED` | 是 | 客户隐私、账户、交易、投资建议、资金操作等受限问题 |
| `OUT_OF_SCOPE` | 是 | 超出知识库和系统能力范围 |
| `SQL_QUERY` | 预留 | 自然语言查询客户、账户、交易、持仓等业务数据 |
| `HYBRID_QUERY` | 预留 | 同时需要制度解释和业务数据分析 |

INTENT-003: 系统必须定义以下 route：`DIRECT_ANSWER`、`FAQ_DIRECT`、`RAG`、`REWRITE_THEN_RAG`、`CLARIFY`、`REFUSE`、`FUTURE_SQL`、`FUTURE_HYBRID`。

INTENT-004: 意图识别必须采用分层策略：规则层优先，本地小模型主判，LLM 低置信兜底。

INTENT-005: 规则层必须优先处理问候、帮助、空问题、超短问题、明显越界、敏感操作、客户隐私、账户交易和资金操作类问题。

INTENT-006: 小模型层第一阶段使用当前项目本地 `models/bert_query_classifier`；如需要基础模型能力，使用 `models/bert-base-chinese`。

INTENT-007: 小模型输出置信度大于等于 0.78 时，系统可以直接采用该 intent；置信度低于 0.78 时必须进入 LLM 兜底或澄清策略。

INTENT-008: LLM 兜底分类必须输出结构化 JSON，至少包含 `intent`、`route`、`confidence`、`reason`、`need_clarification`。

INTENT-009: `SQL_QUERY` 和 `HYBRID_QUERY` 在第一阶段只做识别和安全响应，不执行 SQL，不调用业务数据库。

INTENT-010: `FOLLOW_UP` 必须先结合 session 历史改写为完整独立问题，再重新执行权限过滤、active version 过滤、检索、重排和回答生成。

INTENT-011: 多轮追问改写最多使用最近 3 轮会话、上一轮命中来源、上一轮知识库 ID 和上一轮 intent 作为语义参考；这些信息不得作为权限豁免依据。

INTENT-012: 多轮追问如果无法唯一还原指代对象，系统必须返回澄清问题，不得强行猜测。

INTENT-013: 多轮追问不得直接复用上一轮 chunk 作为最终回答依据，最终答案必须基于本轮重新检索得到的来源。

### 9.13 LangChain 使用边界

LC-001: 系统第一阶段确定使用 LangChain 生态能力，包括 `Document` 对象、文档 Loader、Embedding 接入、LLM 接入和 `langchain-milvus`。

LC-002: 业务编排不得完全交给 LangChain Agent 自动决策；上传任务、版本状态、权限过滤、Active Version、审计、拒答和前端调用链必须由本项目自有服务控制。

LC-003: 在线问答链路可以使用 LangChain 的 LLM/Embedding/VectorStore 能力，但 RAG Pipeline 的 Stage、route、权限校验、低置信度拒答和引用增强必须由项目代码显式实现。

## 10. 非功能需求

NFR-001: FastAPI 服务必须提供 OpenAPI 文档，方便前端页面联调和未来外部业务系统接入。

NFR-002: 核心问答接口 P95 响应时间目标为 8 秒以内；不包含超长文档索引任务。

NFR-003: 普通文档索引任务必须异步执行，上传接口不得等待完整索引完成。

NFR-004: 系统必须支持 Docker Compose 本地部署，包含 FastAPI、MySQL、Redis、Milvus 依赖说明。

NFR-005: 所有外部模型调用必须支持超时、重试、降级和错误码。

NFR-006: 系统必须支持配置化模型供应商，包括本地模型、OpenAI Compatible API、DeepSeek、Qwen 或 K-GPT。

NFR-007: 系统必须具备基础单元测试和集成测试，覆盖解析、切分、权限过滤、检索和拒答。

NFR-008: 系统必须支持健康检查接口 `/health` 和依赖检查接口 `/health/dependencies`。

NFR-009: 前端页面必须能通过配置化 API Base URL 连接 FastAPI 服务，本地开发和部署环境不得硬编码后端地址。

## 11. 技术实现要求

### 11.1 服务架构

第一阶段采用 Python FastAPI 单服务模块化架构：

```text
Web 前端页面
  -> FastAPI RAG Service
      -> Auth / Permission Context
      -> Document Loader
      -> Chunking Pipeline
      -> Embedding Service
      -> Milvus Retriever
      -> BM25 Retriever
      -> Reranker
      -> LLM Answer Generator
      -> Audit / Trace
  -> MySQL / Redis / Milvus / Object Storage
```

### 11.2 建议模块

| 模块 | 职责 |
| --- | --- |
| `app.api` | FastAPI 路由、请求响应模型 |
| `app.core` | 配置、日志、错误码、依赖注入 |
| `app.auth` | 权限上下文校验、调用方鉴权 |
| `app.kb` | 知识库、文档、版本、任务管理 |
| `app.indexing` | 文档解析、清洗、切分、向量化、索引任务 |
| `app.retrieval` | BM25、向量检索、RRF、rerank |
| `app.rag` | Prompt、上下文组装、LLM 调用、拒答策略 |
| `app.session` | Redis 会话、多轮上下文 |
| `app.audit` | 审计日志、trace、指标 |
| `app.integrations` | Milvus、MySQL、Redis、模型供应商适配 |

### 11.3 核心 API

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/api/v1/knowledge-bases` | 创建知识库 |
| `GET` | `/api/v1/knowledge-bases` | 查询知识库列表 |
| `POST` | `/api/v1/documents/upload` | 上传文档并创建索引任务 |
| `GET` | `/api/v1/index-jobs/{job_id}` | 查询索引任务状态 |
| `POST` | `/api/v1/index-jobs/{job_id}/retry` | 重试失败索引任务 |
| `POST` | `/api/v1/knowledge-bases/{kb_id}/harness-runs` | 对候选版本运行 Harness |
| `POST` | `/api/v1/knowledge-bases/{kb_id}/versions/{version}/activate` | 激活通过门禁的版本 |
| `POST` | `/api/v1/knowledge-bases/{kb_id}/versions/rollback` | 回滚到上一 Active Version |
| `POST` | `/api/v1/chat/completions` | RAG 问答 |
| `GET` | `/api/v1/traces/{trace_id}` | 查询问答链路 |
| `POST` | `/api/v1/permissions/context` | 创建或更新第一阶段用户权限上下文 |
| `GET` | `/health` | 服务健康检查 |

### 11.4 问答响应结构

```json
{
  "trace_id": "trace_001",
  "session_id": "session_001",
  "answer": "根据《产品适当性管理办法》...",
  "confidence": 0.86,
  "refusal_reason": null,
  "sources": [
    {
      "document_id": "doc_001",
      "document_name": "产品适当性管理办法.pdf",
      "document_version_id": "ver_001",
      "section_path": "第二章/客户风险等级",
      "page_no": 12,
      "score": 0.91,
      "snippet": "客户风险等级应结合..."
    }
  ]
}
```

### 11.5 配置与环境变量

系统不得在代码、PRD、提交记录或日志中硬编码 Redis、Milvus、MySQL、模型供应商等连接账号和密码。所有连接信息必须通过 `.env`、部署环境变量或配置中心注入。

第一阶段必须支持以下配置项：

```env
# Redis
REDIS_HOST=
REDIS_PORT=6379
REDIS_DB=0
REDIS_USERNAME=
REDIS_PASSWORD=
REDIS_SSL=false

# Milvus
MILVUS_HOST=
MILVUS_PORT=19530
MILVUS_USER=
MILVUS_PASSWORD=
MILVUS_DB_NAME=
MILVUS_COLLECTION=
MILVUS_SECURE=false

# MySQL
MYSQL_HOST=
MYSQL_PORT=3306
MYSQL_DATABASE=
MYSQL_USERNAME=
MYSQL_PASSWORD=

# Model Provider
LLM_BASE_URL=
LLM_API_KEY=
LLM_MODEL=
EMBEDDING_BASE_URL=
EMBEDDING_API_KEY=
EMBEDDING_MODEL=models/bge-m3
RERANKER_MODEL=models/bge-reranker-large
```

配置要求：

1. 启动时必须校验 Redis、Milvus、MySQL 必填配置，缺失时服务启动失败并输出明确错误码。
2. `/health/dependencies` 必须检查 Redis、Milvus、MySQL 和模型供应商的连通性。
3. 日志不得输出 password、api_key、token、secret 等敏感字段原文。
4. 本地开发可使用 `.env.local`，生产环境必须使用环境变量或配置中心注入。
5. Docker Compose 示例必须只提供占位值，不提交真实账号密码。

## 12. 数据与成功指标

| 指标 | 目标 |
| --- | --- |
| 权限过滤准确性 | 无越权召回，P0 验收必须为 0 起 |
| 来源可追溯率 | 生产回答 100% 返回来源或拒答原因 |
| 问答拒答能力 | 无来源、低置信度、越权问题必须拒答 |
| 索引任务可观测性 | 100% 可查询阶段状态和失败原因 |
| 上传上线隔离 | 新上传 STAGED 文档在激活前 0 次被线上问答召回 |
| 版本回滚能力 | Active Version 切换后支持 1 分钟内回滚到 previous_active_version |
| 检索质量 | 核心金融知识 Recall@5 >= 0.85 |
| 响应时间 | 普通问答 P95 <= 8 秒 |
| 审计完整性 | 100% 问答请求可按 trace_id 追踪 |

## 13. 边界情况与错误状态

1. 上传空文件时返回 `EMPTY_FILE`。
2. 上传不支持类型时返回 `UNSUPPORTED_FILE_TYPE`。
3. 文档解析为空时返回 `PARSE_EMPTY`，索引任务进入 `FAILED`。
4. Embedding 模型不可用时返回 `EMBEDDING_PROVIDER_UNAVAILABLE`，任务允许重试。
5. Milvus 写入失败时返回 `VECTOR_STORE_WRITE_FAILED`，必须记录补偿状态。
6. 查询缺少权限上下文时返回 `PERMISSION_CONTEXT_REQUIRED`。
7. 查询无可访问知识库时返回 `NO_ACCESSIBLE_KNOWLEDGE_BASE`。
8. 检索无命中时返回拒答，`refusal_reason=NO_RELEVANT_CONTEXT`。
9. LLM 调用超时时返回 `LLM_TIMEOUT`，不得返回未完成答案。
10. 问题涉及客户隐私或交易操作但无受控数据工具时返回拒答。

## 14. 依赖与约束

1. 依赖 MySQL 保存主数据、索引任务、chunk manifest 和审计日志。
2. 依赖 Milvus 保存向量和检索 metadata。
3. 依赖 Redis 保存会话上下文、任务缓存和限流数据。
4. 依赖 Embedding 模型服务生成向量。
5. 依赖 LLM 服务生成最终回答。
6. 第一阶段由 FastAPI 提供基础用户上下文、权限上下文和知识库管理 API。
7. 后续若接入 Java 或其他业务系统，外部系统必须提供可信用户身份和权限上下文。
8. 金融业务问题必须优先保证准确性、权限隔离和可追溯性，不能为了回答完整性牺牲合规边界。

## 15. 发布计划

### Phase 1: 基础 RAG 服务

- FastAPI 项目骨架。
- MySQL、Redis、Milvus 连接配置。
- 知识库和文档上传 API。
- 文档解析、切分、Embedding、Milvus 写入。
- 基础向量检索和来源返回。

### Phase 2: 企业级检索链路

- BM25 + 向量混合检索。
- RRF 融合。
- CrossEncoder 重排。
- 低置信度拒答。
- trace 和审计日志。

### Phase 3: 前端页面与权限闭环

- 权限上下文接入。
- metadata filter 检索。
- MySQL 来源二次鉴权。
- 知识库列表、文档上传、索引状态和知识问答页面联调。
- 多租户、部门、角色、用户权限验收。

### Phase 4: 质量评估与扩展

- 构建金融问答 eval set。
- Recall@K、MRR、Source Hit 指标。
- 多轮会话和 query rewrite。
- 预留 SQL / Hybrid 查询路由。

## 16. 风险

| 风险 | 影响 | 缓解 |
| --- | --- | --- |
| 金融文档解析质量不稳定 | 错误召回或漏召回 | 保留页码、章节、解析报告和人工复核入口 |
| 权限 metadata 缺失 | 越权召回 | 缺少 P0 权限字段时阻断索引 |
| LLM 幻觉 | 误导业务人员 | 强制基于来源回答，低置信度拒答 |
| Embedding 模型不适配金融语义 | 检索质量差 | 建立 eval set，支持模型替换 |
| 第一阶段权限模型过于简化 | 后续接入真实业务系统时需要调整 | 先定义 permission_context 契约，FastAPI 内部实现占位模型 |
| 索引任务失败难排查 | 运维成本高 | 阶段状态、错误码、trace、重试记录必须落库 |

## 17. 已确认决策

1. 第一阶段支持 OCR 扫描 PDF，参考 `D:\heima\04_代码\knowforge-rag-platform` 的 OCR 实现。
2. 单文件上传大小上限定为 100MB。
3. 第一阶段 Embedding 模型使用当前项目本地 `models/bge-m3`。
4. CrossEncoder 重排第一阶段上线，使用当前项目本地 `models/bge-reranker-large`。
5. 前端技术由实现阶段自行判断，但必须支持手动执行 `npm run dev` 启动。
6. 第一阶段需要登录，并且需要实现用户、角色、权限。
7. 第一阶段确定使用 LangChain 生态，但企业级治理和业务编排由项目代码控制。
8. 第一阶段意图识别采用规则 + 本地 BERT 小模型 + LLM 兜底的分层设计。
9. 第一阶段意图分类固定为 10 类，其中 8 类上线处理，`SQL_QUERY` 和 `HYBRID_QUERY` 只识别不执行。

## 18. 验收标准

1. 给定管理员上传一份 PDF 制度文档，当索引任务创建成功后，接口只返回 document_id、document_version_id、job_id 和 status，不等待完整索引完成。
2. 给定新文档索引完成但仍处于 STAGED，当普通用户发起线上问答时，系统不得召回该文档 chunk。
3. 给定 STAGED 版本通过 Harness 并被激活，当普通用户发起线上问答时，系统可以基于该文档回答相关问题并返回来源。
4. 给定新版本激活后执行回滚，当普通用户再次查询时，系统必须恢复使用 previous_active_version 的检索结果。
5. 给定用户没有某知识库权限，当用户查询相关问题时，系统不得召回该知识库任何 chunk。
6. 给定问题超出知识库范围，当系统无法找到可靠来源时，系统必须拒答并返回明确原因。
7. 给定一次问答请求，当返回答案时，响应中必须包含 trace_id、answer、sources 和 confidence。
8. 给定 trace_id，管理员可以查询该次请求的检索、重排、模型调用和审计记录。
9. 给定索引任务失败，管理员可以看到失败阶段、错误码和错误摘要。
10. 给定前端请求携带当前用户上下文，FastAPI 服务必须基于该上下文完成检索过滤。
11. 给定多轮追问，系统可以结合 session 上下文改写问题，但不得扩大用户权限范围。
12. 给定客户隐私、账户交易或资金操作类问题，在未接入受控数据查询工具前，系统必须拒答。
13. 给定 Docker Compose 环境，开发人员可以启动 FastAPI、MySQL、Redis、Milvus 并完成一次端到端问答。
14. 给定 Redis、Milvus、MySQL 配置通过环境变量注入，当调用 `/health/dependencies` 时，系统可以返回各依赖的连通状态且不泄露账号密码。
15. 给定前端页面已启动，用户可以完成创建知识库、上传文档、查看索引状态、发起知识问答和查看来源的核心流程。
16. 给定扫描 PDF 上传，当 OCR 置信度达标时，系统可以生成可索引文本和 OCR 报告；当置信度不达标时，系统不得自动激活该文档版本。
17. 给定未登录用户访问前端页面或 API，系统必须拒绝访问；给定无权限用户执行文档上传或版本激活，系统必须返回权限错误。
18. 给定小模型高置信度分类结果，系统可以直接路由；给定低置信度分类结果，系统必须进入 LLM 兜底或澄清。
19. 给定多轮追问，系统必须先改写成完整独立问题，再重新执行权限过滤和检索，不得直接复用上一轮来源作为最终依据。
