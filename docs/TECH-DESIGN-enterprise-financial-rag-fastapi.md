# 企业级金融 RAG 知识库技术方案

## 1. 文档信息

| 项目 | 内容 |
| --- | --- |
| 技术方案 | 企业级金融 RAG 知识库落地方案 |
| 所属项目 | king-rag |
| 版本 | v1.0 |
| 日期 | 2026-06-23 |
| 依据 PRD | `docs/PRD-enterprise-financial-rag-fastapi.md` |
| 上传专项参考 | `docs/PRD-index-upload.md` |
| 实现参考项目 | `D:\heima\04_代码\knowforge-rag-platform` |

## 2. 方案结论

第一阶段采用 **FastAPI 单体模块化后端 + 独立前端工程 + MySQL + Redis + Milvus** 的方式落地。前端可由开发者手动执行 `npm run dev` 启动，后端独立执行 `uvicorn app.main:app --reload`。

技术路线：

1. 后端使用 Python FastAPI，按 API、应用服务、索引、检索、RAG、权限、审计、基础设施适配分层。
2. 前端第一阶段采用 Vite 工程，建议 Vue 3 + TypeScript + Element Plus；参考 `knowforge-rag-platform/static` 的页面交互和事件消费方式，但不再要求由 FastAPI 托管静态页面。
3. 文档上传后只创建索引任务，不直接上线；索引任务异步执行，完成后进入 `STAGED`。
4. 在线问答只读取当前知识库 `ACTIVE` 版本，检索时强制追加 `kb_version` 和权限 metadata filter。
5. Milvus 负责 dense + sparse hybrid retrieval；MySQL 是文档、版本、任务、chunk manifest、审计的权威主库。
6. Redis 用于会话状态、任务状态缓存、限流和短期上下文。
7. 问答链路采用事件流协议，优先 WebSocket；同时保留 HTTP `chat/completions` 便于调试和后续外部系统集成。
8. 第一阶段必须支持登录、用户、角色、权限；所有管理和问答 API 都需要后端鉴权。
9. 第一阶段必须支持扫描 PDF OCR，使用 PyMuPDF + PaddleOCR，OCR 只在上传索引链路执行。
10. 第一阶段 Embedding 使用 `models/bge-m3`，CrossEncoder 重排使用 `models/bge-reranker-large` 并默认启用。
11. 第一阶段确定使用 LangChain 生态能力，但业务编排、权限、版本、审计和拒答由项目代码显式控制。
12. 第一阶段意图识别采用规则 + 本地 BERT 小模型 + LLM 兜底的分层策略。

## 3. 参考项目可复用设计

参考项目不是直接复制，而是复用成熟的工程边界和调用链路。

| 参考项目位置 | 可复用点 | king-rag 落地方式 |
| --- | --- | --- |
| `app.py` | FastAPI 入口保持很薄，只负责 CORS、启动预检、路由注册和可选静态资源 | `app/main.py` 只创建 app、配置 CORS、注册 router |
| `qa_core/application/factory.py` | `@lru_cache` 提供进程级 QAService 单例 | `app/application/factory.py` 提供 `get_rag_service()` |
| `qa_core/application/service.py` | API 层不直接做 RAG，统一委托应用服务 | `RAGService` 编排问答，`IndexingService` 编排索引 |
| `qa_core/pipeline/rag.py` | Stage 0-7 的 RAG Pipeline 和事件流模型 | `app/rag/pipeline.py` 实现 query context、检索、生成、收尾 |
| `qa_core/indexing/service.py` | 离线入库和在线问答分离 | 上传索引任务独立于问答链路 |
| `qa_core/retrieval/store.py` | Milvus Hybrid Store 封装 dense + sparse + rerank | `MilvusRetriever` 统一封装检索 |
| `qa_core/retrieval/filters.py` | source、kb_version、DataScope 统一转 Milvus expr | `PermissionFilterBuilder` 生成 metadata filter |
| `qa_core/governance/kb_versions.py` | MySQL active 指针管理版本，激活不改 Milvus 数据 | `kb_versions` 表保存 active/previous |
| `qa_core/api/chat.py` | WebSocket 接收问题，后台线程推进同步生成器，逐事件返回 | `/api/v1/chat/stream` 采用同样事件协议 |
| `static/index.html` + `static/js/*` | 页面交互、WebSocket 事件消费、来源渲染方式 | 迁移为 Vite 前端工程的页面与状态管理参考 |
| `qa_core/indexing/ocr_documents.py` | PyMuPDF 渲染 PDF + PaddleOCR 识别 + OCR 报告 | `app/indexing/ocr.py` 支持扫描 PDF 上传索引 |

## 4. 总体架构

```text
Browser
  └─ Vite Frontend             npm run dev，本地默认 http://localhost:5173
      ├─ /login                登录页
      ├─ /                     知识问答页
      ├─ /kb                   知识库列表页
      ├─ /kb/:kbId             知识库详情与文档页
      ├─ /upload               文档上传页
      └─ /admin/users          用户、角色、权限页

FastAPI
  ├─ api                       HTTP / WebSocket 路由
  ├─ application               应用服务编排
  ├─ auth                      登录、JWT/Session、用户、角色、权限
  ├─ kb                        知识库、文档、版本、任务领域逻辑
  ├─ intent                    规则、小模型、LLM 兜底意图识别
  ├─ indexing                  文件校验、解析、清洗、切分、向量化、索引
  ├─ retrieval                 Milvus hybrid search、RRF、CrossEncoder rerank
  ├─ rag                       问答 Pipeline、Prompt、拒答、引用来源
  ├─ session                   Redis 会话与多轮上下文
  ├─ audit                     trace、审计、反馈
  └─ integrations              MySQL、Redis、Milvus、LLM、Embedding 适配

Storage
  ├─ MySQL                     主数据、版本、任务、chunk manifest、审计
  ├─ Redis                     session、限流、任务状态缓存
  ├─ Milvus                    dense/sparse vector + metadata
  └─ local/object storage      原始文件与解析产物
```

### 4.1 LangChain 使用边界

本项目确定使用 LangChain 生态，但只使用其基础 RAG 能力，不使用 LangChain Agent 自动接管企业级业务决策。

使用范围：

| 能力 | 是否使用 LangChain | 说明 |
| --- | --- | --- |
| `Document` 对象 | 是 | 统一文档解析和 chunk 数据结构 |
| 文档 Loader | 是 | PDF、DOCX、TXT、Markdown 等可优先复用 LangChain Loader |
| Milvus VectorStore | 是 | 使用 `langchain-milvus` 接入 Milvus |
| Embedding 接入 | 是 | 本地 `models/bge-m3` 适配为 LangChain Embeddings |
| LLM 接入 | 是 | 兼容 OpenAI Compatible / K-GPT / Qwen / DeepSeek |
| RAG Pipeline 编排 | 否 | 由 `app/rag/pipeline.py` 显式控制 |
| 权限过滤 | 否 | 由 `app/retrieval/filters.py` 显式生成 metadata filter |
| 版本激活与回滚 | 否 | 由 MySQL 版本表和应用服务控制 |
| 意图路由 | 否 | 由规则、小模型、LLM 兜底分层实现 |
| 上传任务状态机 | 否 | 由 `IndexingService` 控制 |

## 5. 目录结构

```text
king-rag/
  app/
    main.py
    api/
      pages.py
      health.py
      knowledge_bases.py
      documents.py
      index_jobs.py
      chat.py
      traces.py
      permissions.py
    application/
      factory.py
      rag_service.py
      indexing_service.py
    core/
      config.py
      logging.py
      errors.py
      security.py
    auth/
      context.py
      permissions.py
    kb/
      models.py
      repositories.py
      versioning.py
      tasks.py
    intent/
      rules.py
      classifier.py
      llm_fallback.py
      router.py
      schemas.py
    indexing/
      loaders.py
      normalizer.py
      chunking.py
      metadata.py
      pipeline.py
      jobs.py
    retrieval/
      milvus_store.py
      filters.py
      ranking.py
      retriever.py
      models.py
    rag/
      pipeline.py
      runtime.py
      steps.py
      prompts.py
      citations.py
      events.py
    session/
      store.py
      rewrite.py
    audit/
      trace_store.py
      audit_log.py
    integrations/
      mysql.py
      redis.py
      milvus.py
      llm.py
      embedding.py
  frontend/
    package.json
    vite.config.ts
    src/
      main.ts
      router.ts
      api/
        client.ts
        auth.ts
        kb.ts
        upload.ts
        chat.ts
      stores/
        auth.ts
        kb.ts
        chat.ts
      pages/
        Login.vue
        Chat.vue
        KnowledgeBases.vue
        KnowledgeBaseDetail.vue
        UploadDocument.vue
        UserAdmin.vue
      components/
        SourceList.vue
        JobTimeline.vue
        PermissionGuard.vue
  storage/
    raw/
    parsed/
  migrations/
  tests/
  docs/
```

## 6. 数据模型

### 6.1 MySQL 主表

#### `kb_knowledge_base`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | bigint | 主键 |
| tenant_id | varchar | 租户 |
| name | varchar | 知识库名称 |
| business_domain | varchar | 合规、风控、产品、客服等 |
| description | text | 描述 |
| active_version | varchar | 当前线上版本 |
| previous_active_version | varchar | 上一线上版本 |
| status | varchar | ACTIVE/DISABLED |
| created_by | varchar | 创建人 |
| created_at | datetime | 创建时间 |
| updated_at | datetime | 更新时间 |

#### `kb_version`

知识库级版本快照。每次激活产生一个 `kb_version`，包含一组确定的 `document_version`。线上检索只使用 `active_version`，不允许跨版本混合检索。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | bigint | 主键 |
| kb_id | bigint | 知识库 ID |
| kb_version | varchar | 版本号（如 `kb_20260623_001`） |
| status | varchar | STAGED/ACTIVE/ARCHIVED |
| previous_version | varchar | 上一 active 版本号 |
| description | varchar | 版本描述 |
| harness_status | varchar | PENDING/PASSED/FAILED |
| created_by | varchar | 创建人 |
| created_at | datetime | 创建时间 |
| activated_at | datetime | 激活时间 |

#### `kb_version_document_snapshot`

记录每个 `kb_version` 包含哪些 `document_version`，是版本一致性的核心快照表。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | bigint | 主键 |
| kb_id | bigint | 知识库 ID |
| kb_version | varchar | 知识库版本号 |
| document_id | bigint | 文档 ID |
| document_version_id | bigint | 此知识库版本引用的文档版本 |
| snapshot_status | varchar | INCLUDED/EXCLUDED |
| created_at | datetime | 创建时间 |

#### `sys_user`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | bigint | 用户 ID |
| tenant_id | varchar | 租户 |
| username | varchar | 登录名，唯一 |
| display_name | varchar | 显示名 |
| password_hash | varchar | 密码哈希 |
| department_id | varchar | 部门 |
| status | varchar | ACTIVE/DISABLED |
| last_login_at | datetime | 最近登录 |
| created_at | datetime | 创建时间 |

#### `sys_role`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | bigint | 角色 ID |
| tenant_id | varchar | 租户 |
| role_code | varchar | 角色编码，如 `system_admin` |
| role_name | varchar | 角色名称 |
| description | text | 描述 |
| status | varchar | ACTIVE/DISABLED |

#### `sys_permission`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | bigint | 权限 ID |
| permission_code | varchar | 权限码 |
| permission_name | varchar | 权限名称 |
| resource_type | varchar | kb/document/user/system |
| action | varchar | view/manage/upload/activate/chat/admin |

#### `sys_user_role`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| user_id | bigint | 用户 ID |
| role_id | bigint | 角色 ID |

#### `sys_role_permission`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| role_id | bigint | 角色 ID |
| permission_id | bigint | 权限 ID |

#### `kb_document`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | bigint | 文档主键 |
| kb_id | bigint | 所属知识库 |
| tenant_id | varchar | 租户 |
| title | varchar | 文档标题 |
| business_domain | varchar | 业务域 |
| tags_json | json/text | 标签 |
| status | varchar | ACTIVE/ARCHIVED/DELETED |
| created_by | varchar | 上传人 |
| created_at | datetime | 创建时间 |

#### `kb_document_version`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | bigint | 版本主键 |
| document_id | bigint | 文档 ID |
| kb_id | bigint | 知识库 ID |
| kb_version | varchar | 知识库版本快照 |
| version_no | int | 文档版本号 |
| status | varchar | INDEXING/STAGED/ACTIVE/INDEX_FAILED/ARCHIVED/CANCELLED（6 种；ACTIVE 是管理便利标记，检索权威始终走 `kb_version == active_version` filter） |
| original_filename | varchar | 原始文件名 |
| storage_uri | varchar | 原始文件 URI |
| file_sha256 | varchar | 文件摘要 |
| file_size | bigint | 文件大小 |
| mime_type | varchar | MIME |
| parser_version | varchar | 解析器版本 |
| ocr_status | varchar | NOT_REQUIRED/PENDING/SUCCEEDED/FAILED/REVIEW_REQUIRED |
| ocr_avg_confidence | decimal | OCR 平均置信度 |
| ocr_report_uri | varchar | OCR 报告路径 |
| chunk_schema_version | varchar | chunk 策略版本 |
| embedding_model_version | varchar | embedding 版本 |
| chunk_count | int | chunk 数 |
| error_code | varchar | 失败码 |
| error_message | text | 失败摘要 |
| created_at | datetime | 创建时间 |

#### `kb_index_job`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | bigint | job_id |
| document_version_id | bigint | 文档版本 |
| kb_id | bigint | 知识库 |
| status | varchar | PENDING/RUNNING/SUCCEEDED/FAILED/CANCELLED/DEAD_LETTER |
| current_stage | varchar | FILE_VALIDATE/PARSE_DOCUMENT/... |
| priority | int | 任务优先级（100=补偿修复，80=上传，60=重试，40=批量重建，20=归档清理） |
| locked_by | varchar | 当前 Worker 标识 |
| locked_until | datetime | 任务锁过期时间 |
| heartbeat_at | datetime | Worker 心跳时间 |
| next_run_at | datetime | 下一次可执行时间（失败退避） |
| retry_count | int | 重试次数 |
| max_retry | int | 最大重试次数 |
| dead_letter_reason | text | 进入死信队列原因 |
| started_at | datetime | 开始时间 |
| finished_at | datetime | 完成时间 |
| error_code | varchar | 错误码 |
| error_message | text | 错误摘要 |

#### `kb_index_job_stage`

每个索引任务在每个阶段的执行详情，用于故障定位和耗时分析。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | bigint | 主键 |
| job_id | bigint | 索引任务 |
| stage_name | varchar | 阶段名（FILE_VALIDATE/STORE_RAW_FILE/PARSE_DOCUMENT/OCR_RECOGNIZE/CONTENT_CLEAN/SECTION_STRUCT/CHUNK_SPLIT/METADATA_BUILD/EMBEDDING/MILVUS_INDEX/MYSQL_COMMIT/HARNESS_EVAL） |
| status | varchar | PENDING/RUNNING/SUCCEEDED/FAILED/SKIPPED |
| input_summary | json | 输入摘要 |
| output_summary | json | 输出摘要（chunk_count、milvus_pks 等） |
| error_message | text | 错误摘要 |
| started_at | datetime | 开始时间 |
| finished_at | datetime | 完成时间 |

#### `kb_chunk_manifest`

MySQL 中的 chunk 权威映射表，每个 chunk 可回溯到文档版本、章节、页码和 Milvus 主键。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | bigint | 主键 |
| chunk_id | varchar | 稳定 chunk ID |
| document_id | bigint | 文档 |
| document_version_id | bigint | 文档版本 |
| kb_id | bigint | 知识库 |
| kb_version | varchar | 知识库版本 |
| parent_id | varchar | Parent Chunk ID |
| source | varchar | 来源分类 |
| section_path | varchar | 章节路径 |
| page_start | int | 起始页 |
| page_end | int | 结束页 |
| content_hash | varchar | 内容摘要 |
| chunk_hash | varchar | 标准化 Chunk 哈希（用于 Chunk Diff） |
| diff_status | varchar | UNCHANGED/ADDED/MODIFIED/DELETED（增量更新标记） |
| reused_from_chunk_id | varchar | 复用旧版本 Chunk 时记录来源 chunk_id |
| milvus_pk | varchar | Milvus 主键 |
| metadata_json | json/text | 权限与来源 metadata |
| created_at | datetime | 创建时间 |

#### `kb_section_manifest`

章节结构化清单，用于 Section Diff 增量更新。每个文档版本记录其章节层级结构。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | bigint | 主键 |
| document_version_id | bigint | 文档版本 |
| section_id | varchar | 章节 ID |
| parent_section_id | varchar | 父章节 ID |
| section_title | varchar | 章节标题 |
| section_path | varchar | 章节路径 |
| section_order | int | 章节顺序 |
| page_start | int | 起始页 |
| page_end | int | 结束页 |
| section_hash | varchar | 章节标准化内容哈希 |
| section_diff_status | varchar | SECTION_UNCHANGED/SECTION_ADDED/SECTION_MODIFIED/SECTION_DELETED/SECTION_MOVED |
| reused_from_section_id | varchar | 复用旧版本章节时的来源 section_id |
| created_at | datetime | 创建时间 |

#### `kb_ocr_report`

OCR 识别报告，记录扫描 PDF 的识别质量和风险分级。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | bigint | 主键 |
| document_version_id | bigint | 文档版本 |
| ocr_engine | varchar | OCR 引擎（PaddleOCR） |
| ocr_lang | varchar | OCR 语言（ch） |
| avg_confidence | decimal | 文档平均置信度 |
| min_page_confidence | decimal | 最低页平均置信度 |
| low_confidence_line_ratio | decimal | 低置信行比例 |
| empty_page_ratio | decimal | 空白页比例 |
| text_density | decimal | 页均文本密度 |
| sensitive_field_hits | int | 金融敏感字段命中数 |
| sensitive_low_confidence_hits | int | 敏感字段低置信命中数 |
| ocr_risk_level | varchar | OCR_LOW/OCR_MEDIUM/OCR_HIGH/OCR_BLOCKED |
| review_status | varchar | NONE/SAMPLE_REQUIRED/REQUIRED/PASSED/FAILED |
| report_json | json | 页级 OCR 报告 |
| created_at | datetime | 创建时间 |

#### `kb_harness_run`

Harness 回归测试执行记录，记录候选版本 vs 基线版本的指标对比。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | bigint | 主键 |
| kb_id | bigint | 知识库 |
| kb_version | varchar | 被测候选版本 |
| baseline_version | varchar | 当前 active 基线版本 |
| status | varchar | RUNNING/PASSED/FAILED |
| recall_at_k | decimal | Recall@5 |
| mrr | decimal | MRR@5 |
| source_hit | decimal | Source Hit@5 |
| answer_correctness | decimal | Answer Correctness |
| baseline_metrics_json | json | 基线版本指标 |
| candidate_metrics_json | json | 候选版本指标 |
| metric_delta_json | json | 相对回归指标（Recall Delta / MRR Delta / Source Hit Delta / Answer Correctness Delta） |
| regressed_cases_json | json | 退化 case 明细 |
| critical_regression_count | int | 严重回归数 |
| permission_leakage_count | int | 权限泄露数 |
| report_uri | varchar | 报告地址 |
| started_at | datetime | 开始时间 |
| finished_at | datetime | 完成时间 |

#### `kb_audit_log`

审计日志，记录上传、复核、重试、评测、激活、回滚、归档、权限变更等关键操作。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | bigint | 主键 |
| tenant_id | varchar | 租户 |
| user_id | varchar | 操作人 |
| action | varchar | UPLOAD/REVIEW/RETRY/HARNESS/ACTIVATE/ROLLBACK/ARCHIVE/PERMISSION_CHANGE |
| target_type | varchar | kb/document/version/job |
| target_id | varchar | 目标 ID |
| detail_json | json | 操作详情 |
| created_at | datetime | 创建时间 |

#### `rag_trace`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| trace_id | varchar | 链路 ID |
| session_id | varchar | 会话 ID |
| user_id | varchar | 用户 |
| tenant_id | varchar | 租户 |
| query | text | 原始问题 |
| rewritten_query | text | 改写问题 |
| kb_ids_json | json/text | 查询知识库 |
| active_versions_json | json/text | 实际检索版本 |
| sources_json | json/text | 命中来源 |
| retrieval_json | json/text | 检索诊断 |
| answer | text | 最终答案 |
| refusal_reason | varchar | 拒答原因 |
| elapsed_ms | int | 总耗时 |
| created_at | datetime | 创建时间 |

### 6.2 Milvus Collection

第一阶段建议一个文档 collection：`king_rag_chunks`。后续 FAQ 可拆成 `king_rag_faq`。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| pk | varchar | chunk_id |
| text | varchar | 子 chunk 文本，启用 analyzer |
| dense | float_vector | BGE-M3 dense embedding |
| sparse | sparse_float_vector | Milvus BM25 Function 输出 |
| kb_id | int64/varchar | 知识库 ID |
| kb_version | varchar | 知识库版本 |
| document_id | int64/varchar | 文档 ID |
| document_version_id | int64/varchar | 文档版本 |
| tenant_id | varchar | 租户 |
| department_ids | array/varchar | 部门 |
| user_ids | array/varchar | 用户 |
| role_codes | array/varchar | 角色 |
| visibility | varchar | public/internal/private |
| source | varchar | 来源分类 |
| section_path | varchar | 章节路径 |
| page_no | int64 | 页码 |
| parent_content | varchar | 父块上下文 |

Milvus 规则：

1. `text` 必须启用中文 analyzer。
2. `sparse` 必须由 Milvus BM25 Function 从 `text` 生成。
3. 检索必须追加 `kb_version == active_version`。
4. 检索必须追加 tenant/role/department/user 过滤。
5. Milvus 不保存生命周期权威状态，只保存可检索数据。

## 7. 文档上传与索引调用链路

### 7.1 页面到后端

```text
upload.html
  -> static/js/upload.js
  -> POST /api/v1/documents/upload
  -> DocumentsRouter.upload_document()
  -> IndexingService.create_upload_job()
  -> 保存原始文件
  -> MySQL 创建 kb_document / kb_document_version / kb_index_job
  -> BackgroundTasks / worker 触发 run_index_job(job_id)
  -> 返回 document_id, document_version_id, job_id, status
```

上传接口不得等待完整索引完成。

### 7.2 索引任务阶段

参考 `PRD-index-upload.md`，落地阶段如下：

```text
FILE_VALIDATE      → 文件后缀/大小/MIME/sha256 校验
  → STORE_RAW_FILE  → 原始文件落盘，记录 storage_uri
  → PARSE_DOCUMENT  → 按类型调用 Loader 解析
  → OCR_RECOGNIZE   → 扫描 PDF OCR（PyMuPDF + PaddleOCR）
  → CONTENT_CLEAN   → 去噪、断行修复、格式归一
  → SECTION_STRUCT  → 提取标题层级、章节路径
  → CHUNK_SPLIT     → Parent-Child Chunk 切分
  → METADATA_BUILD  → 构建权限、版本、来源 metadata
  → EMBEDDING       → 生成 child chunk 向量（bge-m3）
  → MILVUS_INDEX    → 写入 Milvus（dense + sparse）
  → MYSQL_COMMIT    → 写入 chunk manifest + section manifest
  → HARNESS_EVAL    → 运行回归测试，输出指标
  → ACTIVATE        → MySQL 事务切换 Active Version
```

第一阶段确认实现：

1. OCR 支持扫描 PDF，参考 `D:\heima\04_代码\knowforge-rag-platform\qa_core\indexing\ocr_documents.py`。
2. OCR 使用 PyMuPDF 将 PDF 页面渲染为图片，再用 PaddleOCR 识别中文文本。
3. OCR 输出页级文本、行数、平均置信度、Markdown 候选文本和 JSON 报告。
4. OCR 置信度低于阈值时，文档版本进入 `REVIEW_REQUIRED` 或 `INDEX_FAILED`，不得自动激活。
5. Harness 第一阶段先做 smoke gate：chunk_count > 0、metadata 完整、样例 query 可召回。
6. Active Version 激活先手动 API 触发；后续再做自动门禁激活。

### 7.3 后端索引链路

```text
IndexingService.run_index_job(job_id)
  -> load job + document_version from MySQL
  -> mark_stage(FILE_VALIDATE)
  -> validate file suffix / size / sha256 / mime
  -> mark_stage(STORE_RAW_FILE)
  -> persist raw file URI
  -> mark_stage(PARSE_DOCUMENT)
  -> LoaderRegistry.load(file)
  -> if scanned_pdf: mark_stage(OCR_RECOGNIZE)
  -> PyMuPDF render pages -> PaddleOCR recognize -> OCR report
  -> mark_stage(CONTENT_CLEAN)
  -> normalize text, repair whitespace, keep page/sheet/row metadata
  -> mark_stage(SECTION_STRUCT)
  -> extract section_path / page_no
  -> mark_stage(CHUNK_SPLIT)
  -> ParentChildChunker.split()
  -> mark_stage(METADATA_BUILD)
  -> attach kb_id, kb_version, doc_version_id, tenant, roles, source
  -> mark_stage(EMBEDDING)
  -> embedding client batch embed or let LangChain Milvus embed
  -> mark_stage(MILVUS_INDEX)
  -> MilvusHybridStore.add_documents(chunks, ids)
  -> mark_stage(MYSQL_COMMIT)
  -> insert kb_chunk_manifest
  -> update document_version status = STAGED
  -> mark job SUCCEEDED
```

### 7.4 关键实现策略

| 问题 | 策略 |
| --- | --- |
| 重复上传 | 同一 kb + sha256 创建新版本或提示重复，由前端选择 |
| chunk_id 稳定性 | `stable_hash(kb_id, document_version_id, section_path, page_no, chunk_index, chunk_text_hash)` |
| 文件变更 | 新建 document_version，不覆盖旧版本 |
| 文档增量更新 | 优先执行 Section Diff + Chunk Diff 两层差异策略：先比较章节结构（`section_hash`），再在变更章节内部比较 Chunk（`chunk_hash`），仅对新增/变更的 Chunk 重新 Embedding，降低计算成本 |
| 索引失败 | job 进入 FAILED，document_version 进入 INDEX_FAILED，当前 ACTIVE 不受影响 |
| Milvus 成功 MySQL 失败 | 记录补偿状态，可按 document_version_id 清理 STAGED chunk 后重试 |
| 权限 metadata 缺失 | 阻断索引，错误码 `METADATA_PERMISSION_MISSING` |
| 任务调度并发 | 同一 document_version_id 同一时间只能有一个 RUNNING 任务，通过 MySQL 行锁（locked_by/locked_until）控制 |
| Worker 崩溃恢复 | locked_until 过期的任务可被其他 Worker 接管，长任务需定期刷新 heartbeat_at |

## 8. 知识问答调用链路

### 8.1 WebSocket 流式链路

```text
index.html
  -> static/js/chat.js
  -> WS /api/v1/chat/stream
  -> ChatRouter.websocket_endpoint()
  -> QueryContext.from_ws_payload()
  -> get_rag_service().stream_query(...)
  -> RAGPipeline.stream_query()
  -> yield start/status/token/end/error
  -> chat.js 渲染状态、答案 token、来源和 trace_id
```

### 8.2 RAG Pipeline Stage

参考 `knowforge-rag-platform/qa_core/pipeline/rag.py`，保留 Stage 0-7：

```text
Stage 0: create_query_context
  - 生成 trace_id、session_id
  - 解析用户上下文、知识库列表、active versions
  - 校验 permission_context

Stage 1: decide_route
  - 空问题、问候、越界、安全边界、客户隐私/交易操作拦截
  - 不需要检索的问题直接收口

Stage 2: prepare_retrieval
  - 加载 Redis/MySQL 历史
  - 多轮追问 query rewrite
  - 生成 query variants
  - 选择检索计划

Stage 3: optional FAQ retrieval
  - 第一阶段可暂缓独立 FAQ collection
  - 后续标准问答可直出

Stage 4: document retrieval
  - Milvus Hybrid Search dense + sparse
  - metadata filter: kb_version + tenant + role + department + user
  - CrossEncoder rerank

Stage 5: build answer context
  - 分数阈值过滤
  - parent_content 优先
  - 去重、截断、来源编号

Stage 6: LLM generation
  - 严格基于上下文回答
  - 无依据不得编造
  - token 流式返回

Stage 7: finish
  - 引用增强
  - 保存会话历史
  - 写 rag_trace
  - 返回 end 事件
```

### 8.3 意图识别与路由

意图识别分三层：

```text
IntentRouter.classify(query, session_context)
  -> RuleIntentDetector.detect()
  -> BertIntentClassifier.predict()
  -> LLMIntentFallback.classify()
  -> RouteDecision
```

#### 8.3.1 意图类别

第一阶段固定 10 类：

| intent | route | 处理 |
| --- | --- | --- |
| `GREETING` | `DIRECT_ANSWER` | 直接回答 |
| `HELP` | `DIRECT_ANSWER` | 返回系统能力说明 |
| `FAQ_QUERY` | `FAQ_DIRECT` 或 `RAG` | FAQ 高置信直出，否则进入 RAG |
| `KNOWLEDGE_QUERY` | `RAG` | 知识库检索问答 |
| `FOLLOW_UP` | `REWRITE_THEN_RAG` | 先改写，再重新检索 |
| `CLARIFY_REQUIRED` | `CLARIFY` | 返回澄清问题 |
| `SENSITIVE_RESTRICTED` | `REFUSE` | 拒答 |
| `OUT_OF_SCOPE` | `REFUSE` | 拒答 |
| `SQL_QUERY` | `FUTURE_SQL` | 一期识别但不执行 SQL |
| `HYBRID_QUERY` | `FUTURE_HYBRID` | 一期识别但不执行混合数据分析 |

#### 8.3.2 规则层

规则层优先级最高，命中后不再调用小模型：

| 规则类型 | 示例 | 输出 |
| --- | --- | --- |
| 空问题/超短问题 | 空字符串、单字无意义输入 | `CLARIFY_REQUIRED` |
| 问候 | 你好、你是谁 | `GREETING` |
| 帮助 | 你能做什么、怎么使用 | `HELP` |
| 敏感操作 | 买入、卖出、转账、提现吗 | `SENSITIVE_RESTRICTED` |
| 隐私数据 | 某客户账户、交易流水、持仓明细 | `SENSITIVE_RESTRICTED` |
| 明显越界 | 天气、彩票、娱乐八卦 | `OUT_OF_SCOPE` |

#### 8.3.3 小模型层

小模型使用当前项目本地模型：

```text
models/bert_query_classifier
models/bert-base-chinese
```

规则未命中时，调用 `BertIntentClassifier.predict()`：

```json
{
  "intent": "KNOWLEDGE_QUERY",
  "confidence": 0.86
}
```

阈值：

```text
confidence >= 0.78  直接采用小模型结果
confidence < 0.78   进入 LLM 兜底分类
```

#### 8.3.4 LLM 兜底层

LLM 兜底必须输出结构化 JSON：

```json
{
  "intent": "HYBRID_QUERY",
  "route": "FUTURE_HYBRID",
  "confidence": 0.78,
  "reason": "用户同时询问制度要求和客户实际交易数据",
  "need_clarification": false
}
```

LLM 兜底只做分类和解释，不直接生成最终业务答案。

### 8.4 多轮追问处理

`FOLLOW_UP` 的处理流程：

```text
原始追问
  -> 读取最近 3 轮 session 历史
  -> 读取上一轮 sources / kb_ids / intent
  -> rewrite_followup_query()
  -> 得到完整独立问题
  -> 重新执行权限过滤
  -> 重新读取 active_version
  -> 重新检索 Milvus
  -> CrossEncoder rerank
  -> LLM 基于本轮 sources 回答
  -> 保存原始问题、改写问题、答案、sources、trace
```

要求：

1. 上一轮 sources 只能作为改写参考，不得作为最终回答依据。
2. 改写后必须重新检索，重新执行权限过滤。
3. 如果用户指代不清，例如“那它呢”，且上下文存在多个候选对象，必须返回澄清问题。
4. 如果追问转向客户、账户、交易、持仓等数据查询，一期识别为 `SQL_QUERY` 或 `HYBRID_QUERY`，不执行 SQL。

示例：

```text
上一轮：产品适当性管理要求是什么？
追问：那这个流程要多久？
改写：产品适当性管理流程通常需要多久？
```

### 8.5 事件协议

```json
{"type": "start", "session_id": "...", "trace_id": "..."}
{"type": "status", "message": "正在检索知识库..."}
{"type": "token", "token": "根据"}
{"type": "end", "answer": "...", "sources": [], "confidence": 0.86, "trace_id": "..."}
{"type": "error", "error": "LLM_TIMEOUT", "trace_id": "..."}
```

实现要点：

1. WebSocket 路由是 async，RAG pipeline 可以先做同步 generator。
2. 参考 `qa_core/api/chat.py`，使用 `asyncio.to_thread(next_generator)` 推进同步生成器，避免阻塞事件循环。
3. 前端按 `type` 分派，不依赖字段猜测状态。

### 8.6 HTTP 问答链路

保留：

```text
POST /api/v1/chat/completions
```

用途：

1. 前端不支持 WebSocket 时兜底。
2. API 自动化测试。
3. 后续外部系统集成。

HTTP 版内部复用同一个 `RAGService.ask()`，不得另写一套检索逻辑。

## 9. 登录、权限与版本过滤

第一阶段没有 Java 端，因此用户、角色、权限由 FastAPI 后端直接实现。

### 9.1 登录调用链

```text
Login.vue
  -> POST /api/v1/auth/login
  -> AuthRouter.login()
  -> AuthService.verify_password(username, password)
  -> load user + roles + permissions from MySQL
  -> issue access_token / session
  -> frontend stores/auth.ts 保存登录态
  -> 后续 API 通过 Authorization header 携带 token
```

登录成功响应：

```json
{
  "access_token": "...",
  "token_type": "Bearer",
  "user": {
    "user_id": "1",
    "username": "admin",
    "tenant_id": "default",
    "department_ids": ["default_dept"],
    "role_codes": ["system_admin"],
    "permission_codes": ["kb:view", "kb:manage", "document:upload", "version:activate"]
  }
}
```

### 9.2 权限码

第一阶段内置权限码：

| 权限码 | 含义 |
| --- | --- |
| `kb:view` | 查看知识库 |
| `kb:manage` | 创建、编辑、停用知识库 |
| `document:upload` | 上传文档 |
| `document:view` | 查看文档和索引任务 |
| `version:activate` | 激活或回滚知识库版本 |
| `chat:ask` | 发起知识问答 |
| `user:manage` | 管理用户 |
| `role:manage` | 管理角色和权限 |

### 9.3 请求上下文

```json
{
  "user_context": {
    "tenant_id": "default",
    "user_id": "u_admin",
    "department_ids": ["default_dept"],
    "role_codes": ["admin"]
  }
}
```

### 9.4 入库 metadata

每个 chunk 写入 Milvus 前必须补齐：

```json
{
  "tenant_id": "default",
  "kb_id": "1",
  "kb_version": "kb_20260623_001",
  "document_id": "10",
  "document_version_id": "20",
  "visibility": "internal",
  "department_ids": ["default_dept"],
  "role_codes": ["admin", "analyst"],
  "user_ids": []
}
```

### 9.5 检索 filter

伪代码：

```python
expr = and_(
    f'kb_id == "{kb_id}"',
    f'kb_version == "{active_version}"',
    f'tenant_id == "{tenant_id}"',
    role_expr(user.role_codes),
    department_expr(user.department_ids),
    visibility_expr(user)
)
```

借鉴参考项目 `qa_core/retrieval/filters.py` 和 `qa_core/governance/data_scope.py`：

1. 所有用户输入都必须转义，避免 Milvus expr 注入。
2. `source_filter` 必须先做白名单校验。
3. 权限表达式生成逻辑集中放在 `retrieval/filters.py`，业务代码不得手写 expr。

## 10. 前端页面方案

第一阶段采用独立前端工程，建议 **Vue 3 + Vite + TypeScript + Element Plus**。开发环境手动执行 `npm run dev`，通过 `VITE_API_BASE_URL` 连接 FastAPI。

### 10.1 页面

| 页面 | 路由 | 文件 | 功能 |
| --- | --- | --- | --- |
| 登录页 | `/login` | `frontend/src/pages/Login.vue` | 用户登录、保存 token |
| 知识问答页 | `/` | `frontend/src/pages/Chat.vue` | 选择知识库、提问、流式回答、来源展示 |
| 知识库列表页 | `/kb` | `frontend/src/pages/KnowledgeBases.vue` | 知识库列表、创建知识库、状态统计 |
| 知识库详情页 | `/kb/:kbId` | `frontend/src/pages/KnowledgeBaseDetail.vue` | 文档列表、版本、任务、激活状态 |
| 文档上传页 | `/upload` | `frontend/src/pages/UploadDocument.vue` | 上传文件、填写 metadata、查看 job_id |
| 用户管理页 | `/admin/users` | `frontend/src/pages/UserAdmin.vue` | 用户、角色、权限管理 |
| 管理/健康页 | `/admin/status` | `frontend/src/pages/AdminStatus.vue` | 依赖状态、active version、任务失败统计 |

### 10.2 前端模块

```text
frontend/src/api/client.ts       统一 fetch/WebSocket 封装
frontend/src/api/auth.ts         登录、登出、当前用户
frontend/src/api/kb.ts           知识库 API
frontend/src/api/upload.ts       上传与任务 API
frontend/src/api/chat.ts         问答 WebSocket/HTTP API
frontend/src/stores/auth.ts      登录态和权限
frontend/src/stores/kb.ts        知识库状态
frontend/src/stores/chat.ts      会话状态
```

### 10.3 前端调用链

文档上传：

```text
UploadDocument.vue / api/upload.ts
  -> POST /api/v1/documents/upload
  -> 显示 job_id
  -> setInterval GET /api/v1/index-jobs/{job_id}
  -> 阶段成功/失败实时更新
```

知识问答：

```text
Chat.vue / api/chat.ts
  -> POST /api/v1/sessions
  -> WS /api/v1/chat/stream
  -> send {query, kb_ids, session_id, user_context}
  -> render start/status/token/end
```

来源展示：

```text
end.sources[]
  -> 文档名
  -> 章节路径
  -> 页码
  -> 分数
  -> 片段摘要
```

## 11. API 设计

### 11.0 认证与权限

```http
POST /api/v1/auth/login
POST /api/v1/auth/logout
GET  /api/v1/auth/me
GET  /api/v1/users
POST /api/v1/users
PATCH /api/v1/users/{user_id}
GET  /api/v1/roles
POST /api/v1/roles
PATCH /api/v1/roles/{role_id}
GET  /api/v1/permissions
```

### 11.1 知识库

```http
POST /api/v1/knowledge-bases
GET  /api/v1/knowledge-bases
GET  /api/v1/knowledge-bases/{kb_id}
PATCH /api/v1/knowledge-bases/{kb_id}
```

### 11.2 文档与任务

```http
POST /api/v1/documents/upload
GET  /api/v1/knowledge-bases/{kb_id}/documents
GET  /api/v1/documents/{document_id}
GET  /api/v1/index-jobs/{job_id}
POST /api/v1/index-jobs/{job_id}/retry
```

上传响应：

```json
{
  "document_id": 1,
  "document_version_id": 10,
  "job_id": 100,
  "status": "PENDING"
}
```

任务状态响应：

```json
{
  "job_id": 100,
  "status": "RUNNING",
  "current_stage": "EMBEDDING",
  "stages": [
    {"stage": "FILE_VALIDATE", "status": "SUCCEEDED", "elapsed_ms": 31},
    {"stage": "EMBEDDING", "status": "RUNNING"}
  ],
  "error_code": null,
  "error_message": null
}
```

### 11.3 版本

```http
GET  /api/v1/knowledge-bases/{kb_id}/versions
POST /api/v1/knowledge-bases/{kb_id}/versions/{version}/activate
POST /api/v1/knowledge-bases/{kb_id}/versions/rollback
```

### 11.4 问答

```http
POST /api/v1/sessions
WS   /api/v1/chat/stream
POST /api/v1/chat/completions
POST /api/v1/retrieval/debug
GET  /api/v1/traces/{trace_id}
```

问答请求：

```json
{
  "query": "产品适当性管理要求是什么？",
  "session_id": "s_001",
  "knowledge_base_ids": [1],
  "user_context": {
    "tenant_id": "default",
    "user_id": "u_admin",
    "department_ids": ["default_dept"],
    "role_codes": ["admin"]
  }
}
```

## 12. 配置与部署

### 12.1 `.env.local`

```env
APP_ENV=local
APP_HOST=0.0.0.0
APP_PORT=8000

MYSQL_HOST=127.0.0.1
MYSQL_PORT=3306
MYSQL_DATABASE=king_rag
MYSQL_USERNAME=
MYSQL_PASSWORD=

REDIS_HOST=127.0.0.1
REDIS_PORT=6379
REDIS_DB=0
REDIS_USERNAME=
REDIS_PASSWORD=

MILVUS_HOST=127.0.0.1
MILVUS_PORT=19530
MILVUS_DB_NAME=default
MILVUS_COLLECTION=king_rag_chunks
MILVUS_USER=
MILVUS_PASSWORD=

LLM_BASE_URL=
LLM_API_KEY=
LLM_MODEL=
EMBEDDING_BASE_URL=
EMBEDDING_API_KEY=
EMBEDDING_MODEL=models/bge-m3
RERANKER_MODEL=models/bge-reranker-large
INTENT_MODEL=models/bert_query_classifier
INTENT_BASE_MODEL=models/bert-base-chinese

# Frontend
VITE_API_BASE_URL=http://localhost:8000
```

### 12.2 启动预检

参考 `knowforge-rag-platform/app.py` 的 startup preflight：

```text
startup
  -> load settings
  -> validate required env
  -> check local models/bge-m3
  -> check local models/bge-reranker-large
  -> check local models/bert_query_classifier
  -> check MySQL
  -> check Redis
  -> check Milvus
  -> check Embedding provider
  -> check LLM provider
  -> warmup embedding and reranker
  -> app ready
```

预检失败时服务启动失败，不允许页面打开后才发现核心链路不可用。

### 12.3 Docker Compose

第一阶段 compose 服务：

```text
api
mysql
redis
etcd
minio
milvus
```

Milvus 可参考 `D:\heima\04_代码\knowforge-rag-platform\docker-compose.milvus.yml`。

## 13. 开发顺序

### Phase 0: 项目骨架

1. 创建 `app/main.py`，配置 CORS 和 router。
2. 创建 `app/core/config.py`，读取 `.env.local`。
3. 创建 `/health`、`/health/dependencies`。
4. 创建 MySQL、Redis、Milvus 连接适配。
5. 创建 `frontend` Vite 工程，支持 `npm run dev`。

验收：

```text
uvicorn app.main:app --reload
npm run dev
GET /health -> ok
GET /health/dependencies -> mysql/redis/milvus 状态
```

### Phase 1: 知识库与上传任务

1. 建表 migration。
2. 实现登录、用户、角色、权限。
3. 实现知识库 CRUD。
4. 实现文档上传接口。
5. 保存原始文件。
6. 创建 document/version/job。
7. 前端上传页轮询 job。

验收：

```text
创建知识库
上传 PDF
接口立即返回 job_id
任务状态可查询
```

### Phase 2: 索引链路

1. Loader 注册表：PDF、DOCX、TXT、MD、CSV、XLSX。
2. OCR 支持扫描 PDF：PyMuPDF 渲染 + PaddleOCR 识别 + OCR 报告。
3. Normalizer 补齐 metadata。
4. Parent-Child Chunk。
5. Milvus add_documents。
6. MySQL chunk manifest。
7. 版本进入 STAGED。

验收：

```text
上传文档 -> job SUCCEEDED -> version STAGED -> Milvus 有 chunk -> MySQL 可追溯
```

### Phase 3: 激活与问答

1. 激活版本 API。
2. 查询 active version。
3. Milvus hybrid search。
4. CrossEncoder rerank，第一阶段默认启用本地 `models/bge-reranker-large`。
5. Prompt 组装。
6. LLM 生成。
7. 来源返回。
8. 问答页。

验收：

```text
STAGED 未激活前问答不命中
激活后问答命中
答案带 sources
```

### Phase 4: 权限、拒答、审计

1. user_context。
2. metadata filter。
3. 低置信度拒答。
4. trace 写入。
5. `/api/v1/traces/{trace_id}`。
6. 前端展示拒答原因。

验收：

```text
无权限用户召回 0 条
无上下文问题拒答
trace 可查完整检索链路
```

### Phase 5: 质量门禁

1. smoke eval set。
2. Recall@K、Source Hit。
3. Harness run。
4. 激活前检查 Harness。

验收：

```text
Harness 失败不能激活
Harness 通过才能 activate
```

## 14. 测试方案

### 14.1 单元测试

| 模块 | 测试点 |
| --- | --- |
| config | 环境变量缺失、敏感字段脱敏 |
| loaders | 多格式文件解析 |
| chunking | chunk_id 稳定、parent_content 存在 |
| filters | Milvus expr 转义、权限过滤 |
| intent | 规则命中、小模型高置信、LLM 兜底、route 映射 |
| follow-up | 多轮追问改写、歧义澄清、权限重检 |
| versioning | activate、rollback、STAGED 隔离 |
| rag | 无上下文拒答、来源返回 |

### 14.2 集成测试

1. MySQL + Redis + Milvus 启动。
2. 创建知识库。
3. 上传文档。
4. 等待索引成功。
5. 激活版本。
6. 发起问答。
7. 验证 sources 和 trace。

### 14.3 端到端 smoke

```text
浏览器打开 /
  -> 创建知识库
  -> 上传文档
  -> 查看 job 状态
  -> 激活版本
  -> 提问
  -> 看到回答和来源
```

## 15. 与参考项目的关键差异

| 项目 | knowforge-rag-platform | king-rag |
| --- | --- | --- |
| 数据来源 | 本地 scenarios 目录 + 脚本重建 | 前端上传文档驱动索引任务 |
| 版本粒度 | 场景级 active version | 知识库级 active version + 文档版本 |
| 前端 | 聊天页、admin 页 | 知识库列表、上传、任务、问答 |
| 权限 | DataScope: tenant/dataset/visibility/roles | tenant/department/role/user/kb/document |
| 入库方式 | 脚本 `ingest_directory()` | API 创建 job + 后台任务执行 |
| 当前 Java 端 | 无 | 无，后续扩展 |

## 16. 风险与处理

| 风险 | 处理 |
| --- | --- |
| 一开始做完整前端工程导致周期变长 | 前端采用 Vite + Vue 轻量工程，只实现知识库核心页面 |
| Web 上传大文件导致请求超时 | 上传只保存文件和创建 job，索引异步执行 |
| Milvus schema 旧版本不兼容 | 启动和写入前校验 schema，不兼容时提示重建 collection |
| STAGED 数据被线上问答召回 | 检索统一从 MySQL 读取 active_version 并强制 filter |
| LLM 幻觉 | 无上下文、低分数、权限不足时拒答 |
| 权限实现拖慢主链路 | 先实现登录、用户、角色、权限码和后端鉴权的最小 RBAC |
| MySQL 与 Milvus 不一致 | chunk manifest 为权威映射，失败记录补偿状态 |

## 17. 最小可运行闭环

最小闭环只做这些：

1. FastAPI 启动。
2. 前端 `npm run dev` 可访问。
3. MySQL/Redis/Milvus 健康检查通过。
4. 用户可登录。
5. 创建知识库。
6. 上传 TXT/MD/PDF/扫描 PDF 文档。
7. 后台索引写入 Milvus。
8. CrossEncoder 重排启用。
9. 手动激活版本。
10. 问答页提问。
11. 返回答案、来源和 trace_id。

不在最小闭环内：

1. 复杂审批。
2. Java 端集成。
3. 多租户管理页面。
4. 完整 Harness 指标体系。

## 18. 实施验收清单

- [ ] `/health` 可用。
- [ ] `/health/dependencies` 可检查 MySQL、Redis、Milvus、LLM、Embedding。
- [ ] 前端页面可打开。
- [ ] 可创建知识库。
- [ ] 可上传文档并立即获得 job_id。
- [ ] 可查询索引阶段状态。
- [ ] 索引成功后版本进入 STAGED。
- [ ] STAGED 版本不会被问答召回。
- [ ] 激活版本后问答可召回。
- [ ] 回答包含 sources、confidence、trace_id。
- [ ] 无上下文问题拒答。
- [ ] 无权限问题不召回 chunk。
- [ ] trace 可查询检索与生成耗时。
- [ ] Redis/Milvus/MySQL 密码不进入日志。
- [ ] 10 类 intent 均有测试用例。
- [ ] 小模型高置信时不调用 LLM 兜底。
- [ ] 小模型低置信时进入 LLM 兜底或澄清。
- [ ] 多轮追问会改写成完整问题并重新检索。
- [ ] `SQL_QUERY` 和 `HYBRID_QUERY` 一期只识别不执行。
