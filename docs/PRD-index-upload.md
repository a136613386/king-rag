# index-upload PRD

## 1. 文档信息

| 项目 | 内容 |
| --- |  |
| PRD 名称 | index-upload |
| 所属项目 | king-rag（企业级金融 RAG 知识库） |
| 文档版本 | v1.0 |
| 日期 | 2026-06-17 |
| 作者 | 徐伟群 |
| 评审人 | 产品负责人、后端负责人、Agent/RAG 负责人、测试负责人 |
| 参考实现 | `D:\heima\04_代码\knowforge-rag-platform\qa_core\indexing` |
| 主 PRD | `docs/PRD-enterprise-financial-rag-fastapi.md` |

> **注意**：本 PRD 最初为 TS_ERP 项目编写，现已适配为 king-rag 项目。king-rag 采用 **Python FastAPI 单体后端**，不存在 Java 端。文中如残留 Java/TS_ERP_JAVA 旧称，以 king-rag FastAPI 后端为准。

### 1.1 变更记录

| 版本 | 日期 | 变更内容 | 变更人 |
| --- | --- | --- | --- |
| v1.0 | 2026-06-17 | 初版，定义文档上传重写、版本化索引、Harness 门禁和 Active Version 切换流程 | 徐伟群 |

## 2. 背景与目标

### 2.1 背景

传统文档上传链路偏同步、偏直写：文档上传后被解析、切分并写入向量库，线上检索结果可能立即受到新文档影响。该模式在普通知识库场景可以快速交付，但不适合金融、财务、风控、制度类知识库，主要问题包括：

- 新资料质量未验证即进入检索，可能导致错误召回、旧答案被覆盖或引用来源错乱。
- 文档版本不可控，同一文档重复上传可能直接覆盖旧内容，缺少可审计、可回滚能力。
- MySQL、Milvus、文件存储之间缺少统一生命周期状态，失败后难以判断哪一步成功、哪一步需要补偿。
- OCR、PDF 解析、表格语义、章节结构、Parent-Child Chunk 等处理不完整，影响 Recall@K 和答案可溯源性。
- 权限控制与向量检索过滤未形成统一元数据规范，存在越权召回风险。

### 2.2 产品目标

重写文档上传链路，建立”上传不等于上线”的版本化索引系统。文档上传后必须经过文件校验、解析、OCR、清洗、结构化、Parent-Child Chunk、Metadata、Embedding、Milvus 索引、MySQL 主库入库、Harness 回归验证和版本激活，才允许进入线上检索。

### 2.3 成功指标

| 指标 | 目标 |
| --- | --- |
| 上传任务可追踪性 | 100% 上传任务可查询当前阶段、耗时、错误原因和重试记录 |
| 可回滚性 | Active Version 切换后支持 1 分钟内回滚到 Previous Active Version |
| 审计完整性 | 文档、版本、权限、索引任务、激活记录、Harness 报告均可追溯 |
| 检索门禁 | 新版本激活前必须通过 Recall@K、MRR、Source Hit、Answer Correctness 门禁 |
| 权限隔离 | Milvus 检索必须基于版本、租户、部门、用户、角色、知识库范围做 Metadata Filter |
| 线上稳定性 | 新文档索引失败不得影响当前 Active Version 的线上问答 |

## 3. 范围

### 3.1 本期范围

- 重写文档上传与索引流程。
- 支持 PDF、图片 PDF、DOC/DOCX、TXT/Markdown、CSV/XLS/XLSX 的统一入库框架。
- 支持 PDF 文本层解析和扫描件 OCR 识别。
- 支持内容清洗、章节结构化和 Parent-Child Chunk 切分。
- 支持 MySQL 管理文档生命周期、版本、权限、索引任务、激活记录和 Harness 报告。
- 支持 Milvus 存储 child chunk 向量并基于 metadata filter 检索。
- 支持新版本 STAGED 状态，不自动覆盖旧版本。
- 支持 Harness 回归测试通过后切换 Active Version。
- 支持版本回滚、失败重试、人工复核、任务审计。

### 3.2 非本期范围

- 不重写在线问答 Agent 的整体推理链路。
- 不实现复杂在线 OCR 实时问答，OCR 只属于上传索引链路。
- 不将 Milvus 作为文档生命周期主库。
- 不支持绕过 Harness 直接激活生产版本，管理员紧急激活也必须留审计记录。

## 4. 角色与用户场景

### 4.1 角色

| 角色 | 说明 |
| --- | --- |
| 知识库管理员 | 上传文档、查看索引状态、发起评测、激活版本、回滚版本 |
| 财务/风控业务负责人 | 审核文档解析结果、确认版本是否可上线 |
| 普通业务用户 | 查询已激活版本中的知识，不感知 STAGED 文档 |
| 审计人员 | 查看文档来源、版本切换、权限、评测报告和历史记录 |
| 系统运维 | 监控索引任务、失败重试、队列积压、Milvus/MySQL 状态 |

### 4.2 User Stories

1. 作为知识库管理员，我希望上传文档后先生成索引任务，而不是直接影响线上问答，以便避免未经验证的资料污染知识库。
2. 作为知识库管理员，我希望看到文件校验、解析、OCR、清洗、切分、向量化、入库、评测的每一步状态，以便定位失败原因。
3. 作为财务负责人，我希望新文档版本必须经过 Recall@K、Source Hit、Answer Correctness 回归测试，以便保证金融知识库答案稳定。
4. 作为普通用户，我希望查询时只命中当前 Active Version，以便不会看到未审核文档。
5. 作为审计人员，我希望每个答案来源都能追溯到文档版本、章节、页码和上传人，以便满足审计要求。
6. 作为运维人员，我希望索引失败可以重试且不会影响当前 Active Version，以便保证线上服务连续性。
7. 作为管理员，我希望新版本效果不佳时可以回滚到上一个 Active Version，以便快速恢复稳定检索结果。

## 5. 产品原则

1. MySQL 是主库：文档生命周期、版本状态、权限、任务状态、审计记录以 MySQL 为准。
2. Milvus 是检索库：只负责向量检索和 Metadata Filter，不作为生命周期权威来源。
3. 上传不等于上线：新文档默认进入 STAGED 版本，未通过门禁不得进入 Active Version。
4. 不覆盖旧版本：新文档或新解析策略生成新版本，旧版本保留用于对比、回滚和审计。
5. 可观测优先：每个阶段必须有输入、输出、耗时、错误、重试次数和产物引用。
6. 金融稳定性优先：宁可阻止激活，也不允许低质量版本进入线上检索。

## 6. 总体流程

### 6.1 主流程

```text
用户上传文件
  -> 文件校验
  -> 原始文件落盘/对象存储
  -> 创建 MySQL document + document_version + indexing_job
  -> PDF/Office/Text/Table 解析
  -> OCR 识别或 OCR 风险标记
  -> 内容清洗
  -> 章节结构化
  -> Parent-Child Chunk 切分
  -> Metadata 构建
  -> Embedding 生成
  -> Milvus 索引构建
  -> MySQL 写入 chunk manifest / 索引统计
  -> Harness 回归测试
  -> 人工或自动审批
  -> 切换 Active Version
```

### 6.2 状态机

#### 文档版本状态

最终确认为 6 个核心状态。`document_version.ACTIVE` 是管理便利性的冗余标记——激活时显式设置，方便快速查询"哪些版本是线上的"，但**不作为检索权威**（检索始终用 `kb_version == active_version` 过滤 Milvus）。

| 状态 | 含义 | 可流转到 |
| --- | --- | --- |
| INDEXING | Worker 正在索引（上传后立即进入） | STAGED, INDEX_FAILED, CANCELLED |
| STAGED | 索引完成，可被 `kb_version` 快照引用（Harness 状态由 `kb_harness_run` 表独立管理） | ACTIVE, INDEXING, ARCHIVED, CANCELLED |
| ACTIVE | 当前被某个活跃 `kb_version` 快照引用，参与线上检索（冗余标记，检索权威在 `kb_version` filter） | ARCHIVED |
| INDEX_FAILED | 索引 pipeline 失败，可重试 | INDEXING, ARCHIVED, CANCELLED |
| ARCHIVED | 不再被任何活跃 `kb_version` 快照引用 | STAGED（回滚恢复时） |
| CANCELLED | 人工取消 | 无 |

**设计说明**：
- 去掉 `DRAFT`：上传后立即由 Worker 消费进入 `INDEXING`，不需要中间状态。
- 去掉 `EVALUATING` / `PASSED` / `FAILED`：Harness 结果由 `kb_harness_run.status` 独立管理，不耦合进版本状态机。
- **保留 `ACTIVE`**：不是作为检索过滤条件（检索始终用 `kb_version == active_version`），而是作为管理便利——激活时对 `kb_version_document_snapshot` 中引用的 `document_version` 显式标记 ACTIVE，旧 `kb_version` 中不再被新快照引用的标记为 ARCHIVED。
- 激活操作：生成新 `kb_version` + 快照 → 切换 `active_version` 指针 → 新快照中的 `document_version` 标 ACTIVE → 旧快照中独有的标 ARCHIVED → 写审计日志。

#### 索引任务阶段

| 阶段 | 说明 | 失败处理 |
| --- | --- | --- |
| FILE_VALIDATE | 后缀、大小、MIME、病毒扫描、重复文件校验 | 阻断任务，返回失败原因 |
| STORE_RAW_FILE | 保存原始文件，生成 sha256 和存储 URI | 可重试 |
| PARSE_DOCUMENT | PDF/Office/Text/Table 解析 | 可重试；失败进入人工处理 |
| OCR_RECOGNIZE | 扫描件或图片 PDF OCR | 低置信度进入 REVIEW_REQUIRED |
| CONTENT_CLEAN | 去页眉页脚、断行修复、乱码修复、表格标准化 | 可重试 |
| SECTION_STRUCT | 提取标题层级、页码、章节路径 | 失败可降级为普通文本结构 |
| CHUNK_SPLIT | Parent-Child Chunk 切分 | 失败阻断 |
| METADATA_BUILD | 构建权限、版本、来源、章节、页码等 metadata | 失败阻断 |
| EMBEDDING | 生成 child chunk 向量 | 可批量重试 |
| MILVUS_INDEX | 写入 Milvus Collection | 可补偿删除后重试 |
| MYSQL_COMMIT | 写入 chunk manifest、统计、索引结果 | 失败触发 Milvus 补偿标记 |
| HARNESS_EVAL | 执行回归测试 | 不通过则保持 STAGED/FAILED |
| ACTIVATE | 切换 Active Version | 原子事务，失败回滚 |

### 6.3 Version 治理模型与一致性约束

`index-upload` 一期采用“知识库级 Active Version + 文档级 Version 快照”的治理模型。该模型必须作为实现边界，避免出现同一知识库内不同文档版本混用的问题。

#### 6.3.1 核心实体关系

```text
KnowledgeBase
  └── kb_version N
        ├── document_version A
        ├── document_version B
        ├── document_version C
        └── ...

Document
  ├── document_version 1
  ├── document_version 2
  └── document_version 3
```

关系定义：

- `KnowledgeBase` 维护唯一的 `active_version`。
- `kb_version` 是知识库级发布快照，包含一组确定的 `document_version`。
- `Document` 是业务文档主档，只表示文档身份，不直接参与线上检索版本过滤。
- `document_version` 是单个文档的内容版本，记录文件、解析、OCR、Chunk、Embedding 和权限快照。
- 一期线上检索只使用 `KnowledgeBase.active_version` 过滤 Milvus metadata，不允许按单个文档独立 active 版本混合检索。

#### 6.3.2 一致性约束

- 每次激活版本时，必须生成或确认一份 `kb_version -> document_version` 快照关系。
- 同一个 `kb_version` 下，每个 document 最多只能有一个参与检索的 `document_version`。
- 新上传或替换单个文档时，也必须生成新的 `kb_version` 候选快照，而不是只更新该文档的 active version。
- 检索条件必须包含 `kb_version == current_active_version`。
- Milvus 中允许多个 `kb_version` 并存，但线上默认只查当前 active version。
- 回滚只切换 `KnowledgeBase.active_version`，不重新写 Milvus。
- 文档级 active 字段只作为未来扩展预留，一期不得用于线上检索决策。

验收标准：

- 任意线上答案都能回溯到唯一 `kb_version` 和唯一 `document_version`。
- 同一知识库一次查询中不得召回多个 `kb_version` 的 chunk。
- 激活新版本后，旧版本进入 `ARCHIVED`，但旧版本快照和 chunk manifest 仍可审计。

## 7. 功能需求

### 7.1 文件上传与校验 (P0)

**描述**

系统提供统一上传入口，支持管理员上传一个或多个文档。上传后只创建索引任务，不直接写入线上检索版本。

**规则**

- 支持文件类型：`.pdf`、`.docx`、`.doc`、`.txt`、`.md`、`.csv`、`.xlsx`、`.xls`、`.png`、`.jpg`、`.jpeg`。
- 第一期单文件大小上限定为 100MB，可通过配置调整但不得绕过审计。
- 文件名必须清洗，禁止路径穿越、控制字符和危险后缀。
- 必须计算 sha256、文件大小、MIME、上传人、上传时间。
- 同一知识库、同一 sha256 文件重复上传时，提示已存在版本；允许创建新版本但必须记录重复来源。
- 文件校验失败不得创建 Milvus 数据。

**验收标准**

- 上传非法后缀文件返回明确错误码 `UNSUPPORTED_FILE_TYPE`。
- 上传空文件返回 `EMPTY_FILE`。
- 上传超限文件返回 `FILE_TOO_LARGE`。
- 同一文件重复上传可在 MySQL 查到重复关系。
- 上传成功后 MySQL 中存在 document、version、job 记录，version 初始状态为 `INDEXING`。

### 7.2 原始文件存储与审计 (P0)

**描述**

原始文件必须持久化到本地存储或对象存储，并由 MySQL 保存存储 URI 与摘要。前端和 API 不暴露服务器绝对路径。

**验收标准**

- MySQL 记录 `storage_uri`、`sha256`、`file_size`、`original_file_name`、`safe_file_name`。
- 文件下载、预览、删除必须经过权限校验。
- 所有上传、下载、删除、版本激活动作写入审计日志。

### 7.3 文档解析 (P0)

**描述**

解析层按文件类型调用不同 loader，将文件转换成统一 Document 对象。

**规则**

- PDF 优先读取文本层。
- 扫描 PDF 或图片文件进入 OCR 阶段。
- Word 文档提取段落文本和标题信息。
- Markdown 保留标题结构。
- CSV/Excel 按表格行转换为结构化文本，保留 sheet、表头、行号、单元格键值。
- 解析结果为空时任务进入 `INDEX_FAILED`，错误码 `PARSE_EMPTY`。

**验收标准**

- PDF 文本层可提取页码与文本。
- Excel 每一行生成可追溯的结构化 Document。
- 解析失败可查看异常栈摘要、文件名、任务阶段和重试次数。

### 7.4 OCR 识别与人工复核 (P0)

**描述**

扫描件、图片 PDF 和图片文件需进行 OCR。OCR 结果不直接视为可信内容，必须记录置信度和复核状态。

**规则**

- OCR 输出按页保存文本、行数、平均置信度。
- 第一期 OCR 引擎采用 PaddleOCR，默认语言 `ch`，启用角度分类 `use_angle_cls=True`。
- 第一期关闭 GPU，固定 `use_gpu=False`，保证本地和服务器 CPU 环境一致。
- PDF OCR 前使用 PyMuPDF / `fitz` 将 PDF 页面渲染为 PNG，再交给 PaddleOCR 识别。
- OCR 必须执行风险分级，不允许所有 OCR 结果无差别进入人工复核。
- 涉及金额、账号、日期、合同编号、客户名、供应商名、审批结论等金融关键字段时，需要额外执行敏感字段风险判定。
- 高风险或阻断级 OCR 复核通过后才允许进入内容清洗和 chunk。

#### 7.4.1 OCR 风险分级

| 风险等级 | 判定条件 | 处理策略 |
| --- | --- | --- |
| OCR_LOW | 文档平均置信度 >= 0.90，低置信行比例 < 5%，未命中金融敏感字段风险 | 自动进入内容清洗，记录 OCR 报告 |
| OCR_MEDIUM | 文档平均置信度 0.82-0.90，或少量页面低置信，未命中关键金融字段风险 | 允许进入后续流程，但标记抽检；Harness 失败时优先回查 |
| OCR_HIGH | 文档平均置信度 0.78-0.82，或金融敏感字段附近存在低置信文本 | 进入局部人工复核，复核关键页/关键字段 |
| OCR_BLOCKED | 文档平均置信度 < 0.78，空白页/低质页比例过高，或关键字段无法识别 | 阻断入库，要求重新扫描或人工整理 |

风险特征：

- `avg_confidence`：文档平均置信度。
- `min_page_confidence`：最低页平均置信度。
- `low_confidence_line_ratio`：低置信行比例。
- `sensitive_field_hits`：金融敏感字段命中数量。
- `sensitive_low_confidence_hits`：敏感字段附近低置信命中数量。
- `empty_page_ratio`：空白页比例。
- `text_density`：页均文本密度，避免扫描失败但置信度虚高。

验收标准：

- OCR 报告必须输出 `ocr_risk_level` 和判定依据。
- `OCR_LOW` 不需要人工复核即可继续入库。
- `OCR_MEDIUM` 必须进入抽检列表，但不阻断入库。
- `OCR_HIGH` 必须复核命中的关键页或关键字段。
- `OCR_BLOCKED` 不得写入 Milvus。

**验收标准**

- 扫描 PDF 可生成 OCR 文本和页级置信度。
- `OCR_BLOCKED` 不能进入 Milvus。
- 人工复核记录包含复核人、复核时间、复核结论和备注。

### 7.5 内容清洗 (P0)

**描述**

对解析文本进行标准化清洗，减少噪声对切分和检索的影响。

**清洗项**

- 去除重复页眉页脚。
- 修复 PDF 断行。
- 清理不可见字符、乱码、连续空白。
- 保留标题、列表、表格、页码和来源引用。
- 对金额、日期、编号进行格式归一但不改变原文语义。

**验收标准**

- 清洗前后保留原始文本引用，可回查。
- 清洗不得删除正文关键字段。
- 清洗结果为空时阻断索引。

### 7.6 章节结构化 (P0)

**描述**

系统需要识别文档章节层级，为 chunk 构建可解释的路径。

**输出字段**

- `section_title`
- `section_path`
- `heading_level`
- `page_start`
- `page_end`
- `paragraph_index`
- `source_locator`

**验收标准**

- Markdown、Word、带目录 PDF 能生成章节路径。
- 无标题文档可降级为页码/段落结构。
- 前端可展示 chunk 来源：文档名 > 章节 > 页码。

### 7.7 Parent-Child Chunk 切分 (P0)

**描述**

采用 Parent-Child Chunk 策略。Child Chunk 用于向量召回，Parent Chunk 用于提供完整上下文和答案引用。

**规则**

- Parent Chunk 默认 1200-2000 字，可配置。
- Child Chunk 默认 300-600 字，可配置。
- Chunk overlap 默认 Parent 100-200 字、Child 50-100 字。
- 表格资料按行或逻辑块保留完整行列关系，不强制字符切分。
- `parent_id`、`chunk_id` 必须稳定生成，并纳入 document_version、embedding_model_version、chunk_schema_version。

**验收标准**

- 同一文件、同一版本、同一 chunk schema 重复索引生成稳定 chunk_id。
- 不同版本或不同 chunk schema 生成不同 chunk_id。
- Child 命中后可回溯 parent_content。

### 7.8 Metadata 构建 (P0)

**描述**

每个 chunk 必须带完整 metadata，用于权限过滤、版本过滤、来源展示和审计。

**必要字段**

| 字段 | 说明 |
| --- | --- |
| `tenant_id` | 租户 ID |
| `kb_id` | 知识库 ID |
| `document_id` | 文档 ID |
| `document_version_id` | 文档版本 ID |
| `kb_version` | 知识库版本号 |
| `parent_id` | Parent Chunk ID |
| `chunk_id` | Child Chunk ID |
| `source_type` | upload/manual/import/api |
| `module` | ERP 模块，如 finance/inventory/purchase |
| `permission_scope` | public/dept/user/role |
| `department_ids` | 可访问部门 |
| `user_ids` | 可访问用户 |
| `role_codes` | 可访问角色 |
| `file_name` | 文件名 |
| `file_type` | 文件类型 |
| `page_start` | 起始页 |
| `page_end` | 结束页 |
| `section_path` | 章节路径 |
| `created_by` | 上传人 |
| `embedding_model_version` | Embedding 模型版本 |
| `chunk_schema_version` | Chunk 策略版本 |

**验收标准**

- Milvus 每条向量记录都具备版本和权限过滤字段。
- MySQL 每条 chunk manifest 可对应 Milvus chunk_id。
- 缺少 P0 metadata 字段时阻断索引。

### 7.9 Embedding 生成 (P0)

**描述**

系统对 Child Chunk 生成 Embedding，写入 Milvus。Embedding 模型版本必须进入版本快照。

**规则**

- 支持本地 embedding 模型，优先使用项目 `models/` 目录中准备的模型资源。
- 第一期 Embedding 模型明确使用本地 `models/bge-m3`，不依赖在线模型下载。
- 支持批量 embedding 和失败重试。
- 向量维度必须与 Milvus Collection schema 一致。
- Embedding 失败不得写入不完整 Milvus 记录。

**验收标准**

- 模型版本、向量维度、生成耗时写入任务日志。
- 单 chunk embedding 失败可定位到 chunk_id。
- 批量失败可重试，不重复写入成功 chunk。

### 7.10 Milvus 索引构建 (P0)

**描述**

Milvus 负责 Hybrid Retrieval、向量检索和 Metadata Filter。新版本写入 Milvus 后不自动成为线上检索版本，线上检索只按 Active Version 过滤。

**规则**

- 第一期 Milvus 版本采用 2.5。
- 第一期直接使用 Milvus Hybrid Retrieval，不再依赖 ES BM25 作为主链路。
- Collection 使用双向量字段：
  - `dense`：由本地 `bge-m3` 生成的稠密向量，用于语义相似度检索。
  - `sparse`：由 Milvus 2.5 内置 BM25 Function 生成的稀疏向量，用于关键词匹配。
- BM25 sparse 字段必须配置中文 analyzer。中文文本没有天然空格，如果不配置中文 analyzer，BM25 会严重失效。
- Hybrid Retrieval 异常兜底：当 sparse 生成失败、hybrid 查询异常或 sparse 空向量不可用时，系统必须退回 dense-only 检索，并记录降级原因。
- Collection 支持 chunk_id 主键、document_version_id、kb_version、权限字段、source 字段。
- 写入前校验 collection schema 与 embedding 维度一致。
- 支持按 `document_version_id` 删除 STAGED 版本索引。
- 支持按 `kb_version` 做 Metadata Filter。
- Milvus 写入成功后 MySQL 再提交索引结果；MySQL 失败时必须记录补偿状态。

**验收标准**

- 查询 active version 时不会命中 STAGED version chunk。
- 权限过滤条件生效，非授权用户无法召回受限 chunk。
- 同一文档不同版本可以在 Milvus 并存。
- Hybrid Retrieval 可同时返回 dense 与 sparse 召回结果，并可在日志中区分召回来源。
- sparse 失败时 dense-only 兜底可用，且不会阻断线上检索。

### 7.11 MySQL 主库入库 (P0)

**描述**

MySQL 保存文档、版本、chunk manifest、任务、权限、评测、激活和审计，是系统权威状态来源。

**核心职责**

- 文档生命周期管理。
- 文档版本管理。
- 权限控制。
- 索引任务状态。
- Chunk 与 Milvus 主键映射。
- Harness 报告与门禁结论。
- Active Version 与 Previous Version。
- 回滚和审计日志。

**验收标准**

- 不依赖 Milvus 查询生命周期状态。
- 任意 chunk 可从 MySQL 回溯到文档、版本、文件、上传人、权限和 Harness 结果。
- MySQL 事务保证版本激活原子性。

### 7.12 Harness 回归测试 (P0)

**描述**

新版本进入 STAGED 后必须运行 Harness 回归测试。测试通过后才允许切换 Active Version。

**指标**

| 指标 | 定义 | 默认门禁 |
| --- | --- | --- |
| Recall@K | 标准问题期望来源是否出现在 Top K 召回中 | Recall@5 >= 0.90 |
| MRR | 期望来源首次命中的倒数排名均值 | MRR@5 >= 0.80 |
| Source Hit | 答案引用来源是否命中预期文档/章节 | Source Hit@5 >= 0.95 |
| Answer Correctness | 答案是否与标准答案或人工规则一致 | >= 0.85 |
| Critical Regression | 核心金融问答是否出现严重退化 | 0 个 |
| Permission Leakage | 是否召回无权限文档 | 0 个 |

**规则**

- Harness Case 必须支持按知识库、模块、权限、版本分组。
- 每次评测保存 case 级结果、总体指标、失败样例和报告路径。
- 未通过门禁的版本保持 `FAILED` 或 `STAGED`，不得激活。
- 管理员可以重新运行 Harness。
- 第一期 `Answer Correctness` 采用混合评估：规则打分 + LLM Judge + 人工抽检。
- 规则打分用于确定性事实点、关键词、数值、来源字段校验。
- LLM Judge 用于语义等价、答案完整性和表达一致性评估。
- 人工抽检用于金融核心 case、低置信 case 和模型争议 case。
- 人工豁免必须填写原因，并保留审计；金融核心知识默认不允许豁免 Critical Regression 和 Permission Leakage。

**验收标准**

- 版本激活 API 会校验最近一次 Harness 是否通过。
- Harness 结果可在前端查看。
- 失败 case 可定位到 query、expected_source、actual_sources、answer、score、失败原因。

### 7.13 Active Version 切换与回滚 (P0)

**描述**

通过 Harness 的版本可被激活。激活只更新 MySQL 中当前知识库的 active version，不删除旧版本 Milvus 数据。

**规则**

- 第一期采用知识库级 Active Version 管理，保证同一知识库内所有文档版本一致，避免金融规则出现跨版本引用问题。
- 底层仍保留文档级 Version 信息，便于后续扩展到文档级发布。
- 激活必须在 MySQL 事务中完成。
- 激活前校验目标版本状态为 `PASSED`。
- 激活时记录 previous_active_version。
- 原 Active Version 降为 ARCHIVED，默认不删除 MySQL 版本记录和 Milvus 向量数据。
- 回滚时将 previous_active_version 重新设为 active。

**验收标准**

- 激活后检索过滤条件使用新 active version。
- 回滚后检索过滤条件恢复旧 active version。
- 激活和回滚都有审计记录。

### 7.14 前端管理页面 (P1)

**描述**

提供文档上传、任务查看、版本查看、Harness 报告、激活和回滚页面。

**页面**

- 文档上传页。
- 索引任务详情页。
- 文档版本列表页。
- Harness 报告页。
- Active Version 管理页。

**验收标准**

- 用户能看到每个任务阶段状态和失败原因。
- 用户能查看新旧版本对比。
- 激活/回滚需要二次确认。

### 7.15 失败重试与补偿 (P0)

**描述**

索引链路每阶段都可能失败，系统必须支持幂等重试和补偿。

**规则**

- 每个阶段写入 `stage_status`、`retry_count`、`started_at`、`finished_at`。
- Milvus 写入失败可重试。
- Milvus 成功但 MySQL 提交失败时，任务进入 `MYSQL_COMMIT_FAILED`，后台补偿器按 document_version_id 检查并修复。
- 重试不得生成重复 active 版本或重复 chunk manifest。

**验收标准**

- 同一 job 重试后不会产生重复 chunk_id。
- 补偿任务有审计日志。
- 超过最大重试次数后进入人工处理。

### 7.15.1 任务调度与队列设计 (P0)

**描述**

上传接口只负责创建索引任务，不直接执行解析、OCR、Embedding 或 Milvus 写入。索引任务由 king-rag 的 Index Worker 异步消费。第一期优先采用 MySQL 队列表实现任务调度，后续可扩展到 Redis Stream、RabbitMQ 或 Kafka。

#### 队列模型

第一期使用 `kb_index_job` 作为任务主表，同时补充锁字段实现可恢复调度：

- `status`：PENDING/RUNNING/SUCCEEDED/FAILED/CANCELLED/DEAD_LETTER。
- `priority`：任务优先级，数值越大越优先。
- `locked_by`：当前 Worker 标识。
- `locked_until`：任务锁过期时间。
- `heartbeat_at`：Worker 心跳时间。
- `next_run_at`：下一次可执行时间，用于失败退避。
- `retry_count`：已重试次数。
- `max_retry`：最大重试次数。
- `dead_letter_reason`：进入死信的原因。

#### Worker 领取规则

```text
Index Worker 定时扫描可执行任务
  -> 查询 status=PENDING 且 next_run_at <= now 的 job
  -> 使用数据库行锁或 CAS 更新 locked_by / locked_until / status=RUNNING
  -> 执行 job stage
  -> 定期刷新 heartbeat_at 和 locked_until
  -> 成功后更新 SUCCEEDED
  -> 失败后按策略重试或进入 DEAD_LETTER
```

强约束：

- 同一 `document_id` 同一时间只能有一个 `INDEXING` 或 `RUNNING` 任务。
- 同一 `document_version_id` 的同一 stage 必须幂等。
- Worker 崩溃后，`locked_until` 过期的任务必须可被其他 Worker 接管。
- 长任务必须定期刷新 heartbeat，避免被误接管。
- 任务取消后，Worker 必须在 stage 边界检查取消状态。

#### 重试与死信

- 可重试错误：临时网络异常、Milvus 短暂不可用、Embedding 批处理失败、MySQL 死锁。
- 不可重试错误：文件类型不支持、文件损坏、权限配置非法、OCR_BLOCKED、metadata 缺失。
- 重试采用指数退避：例如 1 分钟、5 分钟、15 分钟、1 小时。
- 超过 `max_retry` 后进入 `DEAD_LETTER`，等待人工处理。
- DEAD_LETTER 任务必须保留原始错误和最后 stage。

#### 任务优先级

| 任务类型 | 优先级 | 说明 |
| --- | --- | --- |
| 激活补偿/一致性修复 | 100 | 防止线上状态不一致 |
| 单文档上传索引 | 80 | 用户主动上传 |
| 失败重试 | 60 | 按 next_run_at 执行 |
| 批量重建 | 40 | 低峰期执行 |
| 归档物理清理 | 20 | 后台维护任务 |

验收标准：

- FastAPI 上传接口创建 job 后立即返回，不等待 Worker 完成。
- 两个 Worker 不能同时处理同一个 job。
- Worker 崩溃后，任务可在锁超时后恢复执行。
- 同一文档并发上传时，系统能拒绝或排队处理后续任务。
- 失败任务可查看 retry_count、next_run_at 和 dead_letter_reason。

### 7.16 文档更新与维护 (P0)

**描述**

系统必须明确区分“文档内容更新”“文档元数据维护”“权限维护”“索引重建”“归档删除”。不同维护动作对线上检索的影响不同，不能统一按覆盖旧文档处理。

**更新策略总原则**

文档更新采用版本化更新策略，而不是直接覆盖旧文档。新文档上传或替换后必须生成新的文档版本，版本状态进入 `INDEXING`。系统完成解析、Chunk、Embedding 和 Milvus 入库后，通过 Harness 自动评估 `Recall@K`、`MRR`、`Source Hit` 和 `Answer Correctness`。评估通过后，FastAPI 后端在 MySQL 中切换 `active_version`，旧版本进入 `ARCHIVED` 状态。检索时始终通过 `active_version` 过滤 Milvus metadata，保证线上问答只命中当前已激活版本。

更新实现优先采用 Chunk Diff 增量更新，而不是无差别全量重建。系统应通过 `chunk_hash` 比较新旧版本，仅对新增、变更和删除的 Chunk 执行必要的 Embedding 与 Milvus 入库/归档动作，以降低计算成本、减少向量漂移风险，并保留完整审计和回滚能力。

实际执行时必须采用“Section Diff + Chunk Diff”两层差异策略：先比较章节结构，再在变更章节内部比较 Chunk。禁止只做全局 chunk_hash 比较，因为文档前部新增段落可能导致后续 chunk 边界漂移，从而误判为全量变更。

#### 7.16.1 维护动作分类

| 动作 | 是否创建新文档版本 | 是否需要重新索引 | 是否需要 Harness | 是否可直接影响 Active Version |
| --- | --- | --- | --- | --- |
| 修改标题、简介、业务模块等展示字段 | 否 | 否 | 否 | 可直接更新 MySQL 展示字段 |
| 修改权限范围 | 默认创建新版本 | 视权限字段是否进入 Milvus metadata 而定；P0 要求重新索引或重写 metadata | 是 | 否，必须通过激活流程 |
| 替换原始文件 | 是 | 是 | 是 | 否，新版本先进入 STAGED |
| 上传同一文件内容但修改说明 | 否或创建轻量版本，由产品配置 | 否 | 否 | 不影响向量检索 |
| OCR 人工修订文本 | 是 | 是 | 是 | 否 |
| 内容清洗规则升级后重建 | 是 | 是 | 是 | 否 |
| Chunk 策略或 Embedding 模型升级 | 是 | 是 | 是 | 否 |
| 归档文档 | 否 | 否；只更新 MySQL 状态和 active filter | 否 | 可直接使文档不再被默认检索 |
| 逻辑删除文档 | 否 | 可异步清理 Milvus；删除前保留审计和回滚窗口 | 否 | 删除后不参与检索 |
| 恢复归档文档 | 视是否恢复旧版本 | 否或重新评测 | 关键知识需 Harness | 通过激活流程恢复 |

#### 7.16.2 内容更新规则

- 用户选择“替换文件”时，系统必须创建新的 `kb_document_version`，不得覆盖旧版本文件、旧 chunk 或旧 Milvus 向量。
- 新版本初始状态为 `INDEXING`，索引完成后进入 `STAGED`。
- 新版本通过 Harness 前，线上检索仍使用旧 Active Version。
- 新版本激活后，旧 Active Version 进入 `ARCHIVED`，默认不删除 Milvus 数据。
- 若新版本 Harness 失败，旧 Active Version 不受影响。
- 文档内容更新必须优先执行 Section Diff + Chunk Diff。
- Section Diff 根据新旧版本的 `section_hash` 判断章节状态：
  - `SECTION_UNCHANGED`：章节标题、路径、正文规范化内容未变化，可复用该章节下的 chunk manifest 和向量引用。
  - `SECTION_ADDED`：新增章节，该章节下所有 chunk 需要新建。
  - `SECTION_MODIFIED`：章节内容变化，只对该章节内部执行 Chunk Diff。
  - `SECTION_DELETED`：新版本不再引用该章节；旧版本数据保留到归档清理任务处理。
  - `SECTION_MOVED`：章节内容未变但顺序或路径变化，可复用 embedding，但必须更新新版本的 section metadata。
- Chunk Diff 在 `SECTION_MODIFIED` 内执行。系统根据新旧版本的 `chunk_hash` 判断 Chunk 状态：
  - `UNCHANGED`：复用旧版本解析结果和向量引用，不重新 Embedding。
  - `ADDED`：生成 Embedding 并写入 Milvus。
  - `MODIFIED`：重新生成 Embedding 并写入新版本 Milvus 记录。
  - `DELETED`：不在新版本 manifest 中引用；旧版本 Milvus 数据保留到归档清理任务处理。
- Chunk Diff 只减少计算和写入成本，不改变版本隔离原则。即使复用未变更 Chunk，新版本也必须有独立的 `document_version_id`、`kb_version` 和 chunk manifest 记录。
- Section Diff 和 Chunk Diff 都必须写入 MySQL 审计结果，用于解释为什么某些 chunk 被复用或重新 embedding。

验收标准：

- 同一文档替换文件后，MySQL 至少存在两个 document version。
- 旧版本 chunk 仍可按版本追溯。
- 替换文件完成索引但未激活时，线上查询仍命中旧版本。
- 对仅修改少量段落的文档，系统只对变更 Chunk 重新 Embedding。
- Section Diff 结果可审计，至少包含 section unchanged/added/modified/deleted/moved 数量和对应 section_id。
- Chunk Diff 结果可审计，至少包含 chunk unchanged/added/modified/deleted 数量和对应 chunk_id。

#### 7.16.3 元数据维护规则

元数据分为两类：

| 类型 | 示例 | 处理方式 |
| --- | --- | --- |
| 展示型元数据 | 标题、简介、标签、业务模块展示名 | 可直接更新 MySQL，不重新索引，但必须写审计 |
| 检索/权限型元数据 | 权限范围、部门、角色、租户、知识库、source、module filter | 必须创建新版本或执行受控 metadata 重建，不允许静默改线上向量过滤条件 |

验收标准：

- 修改展示型元数据后，chunk_id 和 Milvus 数据不变。
- 修改权限型元数据后，旧版本权限不被覆盖，新权限通过新版本生效。
- 每次元数据维护都有 `kb_audit_log`。

#### 7.16.4 权限维护规则

- 权限维护必须由 FastAPI 完成鉴权和 MySQL 记录。
- 如果权限字段已写入 Milvus metadata，权限变更必须生成新版本并重建索引，或执行专门的 metadata patch job。
- 金融核心知识默认采用“新版本重建”策略，不允许直接 patch Active Version metadata。
- 权限变更后必须运行至少权限泄露回归测试，确认无越权召回。

验收标准：

- 权限变更前后的权限记录都可审计。
- 普通用户不能在权限收紧后继续召回旧权限 chunk。
- 权限放开必须经过审批记录。

#### 7.16.5 重新索引规则

重新索引用于处理解析器升级、OCR 修订、清洗规则升级、Chunk 策略升级、Embedding 模型升级和 Milvus schema 变更。

规则：

- 重新索引必须创建新的 `kb_version` 或 `document_version_id`。
- 重新索引不得删除当前 Active Version。
- 重新索引必须快照 `parser_version`、`ocr_version`、`cleaning_version`、`chunk_schema_version`、`embedding_model_version`。
- 重新索引完成后必须运行 Harness。
- 重新索引失败不得影响当前线上检索。
- 如果 `chunk_schema_version` 或 `embedding_model_version` 发生变化，Chunk Diff 不得直接复用旧向量，必须重新 Embedding。
- 如果 `section_schema_version`、`chunk_schema_version` 或 `embedding_model_version` 发生变化，不得直接复用旧向量，必须重新 Embedding。
- 如果仅文档内容局部变化且解析、清洗、section、chunk 和 embedding 配置不变，必须优先使用 Section Diff + Chunk Diff 增量更新。

验收标准：

- 同一文件因 embedding 模型升级重建后，新旧版本可并存。
- Harness 可对比新旧版本指标。
- 回滚时不需要重新索引，只切换 active version。
- Section Diff + Chunk Diff 策略不会跨 embedding 模型版本复用旧向量。

#### 7.16.6 归档与删除规则

- 归档是业务下线，不物理删除原始文件、MySQL 版本记录和 Milvus 数据。
- 逻辑删除必须保留审计，并设置回收期，默认 30 天。
- 回收期内允许恢复。
- 回收期后允许后台清理 Milvus 中已无任何 active/staged 引用的 chunk。
- 物理删除必须只由后台清理任务执行，不能由用户上传接口同步执行。

验收标准：

- 归档文档不参与默认线上检索。
- 归档后可查看历史版本和审计。
- 物理清理任务有 dry-run 报告和执行报告。

#### 7.16.7 前端交互要求

前端文档管理必须区分以下操作：

- 上传新文档。
- 替换文件生成新版本。
- 修改展示信息。
- 修改权限并生成新版本。
- 查看版本历史。
- 查看索引任务。
- 查看 Harness 报告。
- 激活版本。
- 回滚版本。
- 归档文档。
- 恢复归档文档。

验收标准：

- “替换文件”和“修改标题”不能使用同一个确认文案。
- 用户执行会影响检索结果的操作时，必须二次确认。
- 前端必须明确提示：新版本未激活前不会影响线上问答。

## 8. 数据模型

### 8.1 MySQL 表建议

#### `kb_document`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | bigint | 主键 |
| kb_id | bigint | 知识库 ID |
| title | varchar | 文档标题 |
| latest_version_id | bigint | 最新版本 |
| active_version_id | bigint | 当前文档级 active 版本，可选 |
| status | varchar | ENABLED/DISABLED/DELETED |
| created_by | bigint | 创建人 |
| created_at | datetime | 创建时间 |
| updated_at | datetime | 更新时间 |

#### `kb_document_version`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | bigint | 主键 |
| document_id | bigint | 文档 ID |
| kb_version | varchar | 知识库版本号 |
| version_no | int | 文档版本序号 |
| status | varchar | INDEXING/STAGED/ACTIVE/INDEX_FAILED/ARCHIVED/CANCELLED（6 种；Harness 结果由 `kb_harness_run` 表独立管理） |
| file_sha256 | varchar | 文件摘要 |
| storage_uri | varchar | 原始文件存储地址 |
| parser_version | varchar | 解析器版本 |
| embedding_model_version | varchar | Embedding 版本 |
| chunk_schema_version | varchar | Chunk 策略版本 |
| chunk_count | int | chunk 数 |
| parent_count | int | parent 数 |
| chunk_diff_summary | json | Chunk Diff 统计，包含 unchanged/added/modified/deleted |
| milvus_collection | varchar | Milvus Collection |
| milvus_schema_version | varchar | Milvus schema 版本，第一期对应 Milvus 2.5 hybrid schema |
| created_by | bigint | 创建人 |
| created_at | datetime | 创建时间 |
| activated_at | datetime | 激活时间 |

#### `kb_index_job`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | bigint | 主键 |
| job_id | varchar | 任务 ID |
| document_version_id | bigint | 文档版本 |
| status | varchar | PENDING/RUNNING/SUCCEEDED/FAILED/CANCELLED |
| current_stage | varchar | 当前阶段 |
| priority | int | 任务优先级 |
| locked_by | varchar | 当前 Worker 标识 |
| locked_until | datetime | 任务锁过期时间 |
| heartbeat_at | datetime | Worker 心跳时间 |
| next_run_at | datetime | 下一次可执行时间 |
| retry_count | int | 重试次数 |
| max_retry | int | 最大重试次数 |
| error_code | varchar | 错误码 |
| error_message | text | 错误摘要 |
| dead_letter_reason | text | 进入死信队列原因 |
| started_at | datetime | 开始时间 |
| finished_at | datetime | 完成时间 |

#### `kb_index_job_stage`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | bigint | 主键 |
| job_id | varchar | 任务 ID |
| stage_name | varchar | 阶段名 |
| status | varchar | PENDING/RUNNING/SUCCEEDED/FAILED/SKIPPED |
| input_summary | json | 输入摘要 |
| output_summary | json | 输出摘要 |
| error_message | text | 错误 |
| started_at | datetime | 开始时间 |
| finished_at | datetime | 完成时间 |

#### `kb_chunk_manifest`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | bigint | 主键 |
| document_version_id | bigint | 文档版本 |
| parent_id | varchar | Parent ID |
| chunk_id | varchar | Child ID |
| milvus_pk | varchar | Milvus 主键 |
| section_path | varchar | 章节路径 |
| page_start | int | 起始页 |
| page_end | int | 结束页 |
| content_hash | varchar | 内容摘要 |
| chunk_hash | varchar | 用于 Chunk Diff 的标准化 Chunk 哈希 |
| diff_status | varchar | UNCHANGED/ADDED/MODIFIED/DELETED |
| reused_from_chunk_id | varchar | 复用旧版本 Chunk 时记录来源 chunk_id |
| metadata_json | json | 完整 metadata |
| created_at | datetime | 创建时间 |

#### `kb_section_manifest`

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

#### `kb_version`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | bigint | 主键 |
| kb_id | bigint | 知识库 ID |
| kb_version | varchar | 版本号 |
| status | varchar | STAGED/ACTIVE/ARCHIVED |
| previous_version | varchar | 上一 active 版本 |
| description | varchar | 描述 |
| harness_status | varchar | PENDING/PASSED/FAILED |
| created_by | bigint | 创建人 |
| created_at | datetime | 创建时间 |
| activated_at | datetime | 激活时间 |

#### `kb_version_document_snapshot`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | bigint | 主键 |
| kb_id | bigint | 知识库 ID |
| kb_version | varchar | 知识库版本 |
| document_id | bigint | 文档 ID |
| document_version_id | bigint | 此知识库版本引用的文档版本 |
| snapshot_status | varchar | INCLUDED/EXCLUDED |
| created_at | datetime | 创建时间 |

#### `kb_harness_run`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | bigint | 主键 |
| kb_version | varchar | 被测版本 |
| status | varchar | RUNNING/PASSED/FAILED |
| baseline_version | varchar | 当前 active 基线版本 |
| candidate_version | varchar | 候选版本 |
| recall_at_k | decimal | Recall@K |
| mrr | decimal | MRR@K |
| source_hit | decimal | Source Hit |
| answer_correctness | decimal | Answer Correctness |
| baseline_metrics_json | json | 基线版本指标 |
| candidate_metrics_json | json | 候选版本指标 |
| metric_delta_json | json | 相对回归指标 |
| regressed_cases_json | json | 退化 case 明细 |
| critical_regression_count | int | 严重回归数 |
| permission_leakage_count | int | 权限泄露数 |
| report_uri | varchar | 报告地址 |
| started_at | datetime | 开始时间 |
| finished_at | datetime | 完成时间 |

#### `kb_ocr_report`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | bigint | 主键 |
| document_version_id | bigint | 文档版本 |
| ocr_engine | varchar | OCR 引擎 |
| ocr_lang | varchar | OCR 语言 |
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

#### `kb_audit_log`

记录上传、复核、重试、评测、激活、回滚、归档、权限变更。

### 8.2 Milvus Collection 字段建议

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| chunk_id | VarChar Primary Key | Child Chunk ID |
| dense | FloatVector | BGE-M3 稠密向量 |
| sparse | SparseFloatVector | Milvus BM25 Function 稀疏向量 |
| parent_id | VarChar | Parent ID |
| document_id | VarChar | 文档 ID |
| document_version_id | VarChar | 文档版本 |
| kb_id | VarChar | 知识库 |
| kb_version | VarChar | 知识库版本 |
| tenant_id | VarChar | 租户 |
| module | VarChar | 业务模块 |
| permission_scope | VarChar | 权限范围 |
| department_ids_json | VarChar | 部门过滤 |
| user_ids_json | VarChar | 用户过滤 |
| role_codes_json | VarChar | 角色过滤 |
| source_type | VarChar | 来源类型 |
| section_path | VarChar | 章节 |
| page_start | Int64 | 起始页 |
| page_end | Int64 | 结束页 |
| content_preview | VarChar | 文本摘要 |

## 9. 接口定义

### 9.1 上传文档

`POST /api/v1/documents/upload`

请求：`multipart/form-data`

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| file | 是 | 上传文件 |
| kb_id | 是 | 知识库 ID |
| module | 否 | ERP 模块 |
| permission_scope | 是 | public/dept/user/role |
| department_ids | 否 | 部门权限 |
| user_ids | 否 | 用户权限 |
| role_codes | 否 | 角色权限 |
| description | 否 | 版本说明 |

响应：

```json
{
  "document_id": 1001,
  "document_version_id": 2001,
  "job_id": "idx_20260617_001",
  "status": "INDEXING"
}
```

### 9.2 查询索引任务

`GET /api/v1/index-jobs/{job_id}`

响应包含任务状态、当前阶段、每阶段耗时、错误、重试次数、chunk 统计。

### 9.3 重试索引任务

`POST /api/v1/index-jobs/{job_id}/retry`

规则：仅 `FAILED`、`INDEX_FAILED`、`MYSQL_COMMIT_FAILED` 可重试。

### 9.4 运行 Harness

`POST /api/v1/knowledge-bases/{kb_id}/harness-runs`

请求：

```json
{
  "eval_set_id": "finance_core_regression",
  "top_k": 5,
  "gate_profile": "financial_strict"
}
```

### 9.5 激活版本

`POST /api/v1/knowledge-bases/{kb_id}/versions/{version}/activate`

规则：

- 版本必须存在。
- 版本状态必须是 `PASSED`。
- 最近一次 Harness 必须通过。
- 当前用户必须具备知识库管理员权限。

### 9.6 回滚版本

`POST /api/v1/knowledge-bases/{kb_id}/versions/rollback`

规则：目标版本必须是 previous active 或管理员指定的已通过版本。

## 10. 权限与安全

### 10.1 上传权限

- 只有知识库管理员、模块管理员或具备上传权限的角色可上传。
- 上传时必须绑定知识库、模块和权限范围。
- 修改权限会生成新版本或权限变更记录，不静默修改历史审计。

### 10.2 检索权限

在线检索必须组合以下过滤条件：

```text
kb_version == active_version
AND kb_id == request.kb_id
AND tenant_id == current_user.tenant_id
AND (
  permission_scope == "public"
  OR department_ids contains current_user.department_id
  OR user_ids contains current_user.id
  OR role_codes intersects current_user.roles
)
```

### 10.3 审计要求

必须记录：

- 谁上传了什么文件。
- 文件 sha256 和版本号。
- 谁复核了 OCR。
- 谁运行了 Harness。
- 谁激活或回滚版本。
- 激活前后的 active version。
- 每次失败和重试原因。

## 11. 非功能需求

### 11.1 性能

| 场景 | 指标 |
| --- | --- |
| 100 页文本 PDF | 10 分钟内完成解析、切分、embedding、Milvus 写入 |
| 10MB Word 文档 | 5 分钟内完成索引 |
| 单任务阶段状态查询 | P95 < 300ms |
| Active Version 切换 | P95 < 1s |
| 回滚 | P95 < 1s |

### 11.2 可用性

- 当前 Active Version 不受新版本索引失败影响。
- Milvus 临时不可用时，任务进入失败或等待重试，不影响线上检索。
- MySQL 是强依赖，MySQL 不可用时上传入口返回服务不可用。

### 11.3 幂等性

- 重试同一 job 不重复创建文档版本。
- 相同 document_version_id 重建索引时先清理该版本 STAGED chunk 或使用稳定 chunk_id 覆盖。
- 激活同一版本重复调用返回成功，不重复写审计主记录，可写幂等访问日志。

### 11.4 可观测性

指标：

- `index_upload_jobs_total`
- `index_upload_job_duration_seconds`
- `index_upload_stage_duration_seconds`
- `index_upload_failures_total`
- `index_upload_harness_pass_rate`
- `index_upload_active_switch_total`
- `index_upload_rollback_total`
- `index_upload_queue_pending_total`
- `index_upload_queue_dead_letter_total`
- `index_upload_worker_heartbeat_lag_seconds`
- `index_upload_section_diff_total`
- `index_upload_chunk_diff_total`

日志必须包含 `job_id`、`document_version_id`、`kb_version`、`stage_name`。

### 11.5 代码注释与可维护性

为了降低后续维护成本，`index-upload` 涉及的重要方法、关键算法和复杂业务流程必须提供详细中文注释。注释不是简单复述代码，而是说明业务意图、设计原因、输入输出、边界条件和失败处理策略。

必须添加详细中文注释的范围：

- 文件上传入口和任务创建流程。
- 文档版本状态机和 Active Version 切换逻辑。
- 文件校验、sha256/fingerprint 生成和重复文件判断。
- PDF 解析、OCR 渲染、OCR 置信度判定和人工复核流程。
- 内容清洗、章节结构化和表格结构化逻辑。
- Parent-Child Chunk 切分算法。
- Section Diff + Chunk Diff 增量更新算法，包括 `section_hash`、`chunk_hash` 生成，章节/Chunk 差异状态判定和向量复用规则。
- Embedding 批处理、失败重试和幂等处理。
- Milvus 2.5 Hybrid Retrieval 双向量写入与查询逻辑，包括 dense/sparse 字段、中文 analyzer、BM25 Function 和 dense-only 兜底。
- MySQL 与 Milvus 一致性补偿逻辑。
- Harness 指标计算，包括 Recall@K、MRR、Source Hit、Answer Correctness。
- 权限 metadata 构建和检索时 Metadata Filter 生成逻辑。
- 回滚、归档、物理清理和审计日志写入逻辑。

验收标准：

- P0 核心类和核心方法必须有中文 docstring 或方法级注释。
- 关键算法必须说明为什么这样做，而不仅说明做了什么。
- 涉及金融稳定性、权限、安全、版本切换、回滚的代码必须说明风险边界。
- 测试用例中复杂断言应有中文注释说明业务含义。
- 代码评审时发现关键方法缺少中文注释，视为未满足 PRD 可维护性要求。

## 12. Harness 详细要求

### 12.1 Eval Set 格式

```json
{
  "case_id": "finance_001",
  "query": "逾期应收账款的处理流程是什么？",
  "expected_sources": [
    {
      "document_id": "doc_finance_policy",
      "section_path": "财务制度/应收账款/逾期处理"
    }
  ],
  "expected_answer_points": [
    "识别逾期账款",
    "通知责任销售",
    "发起催收流程",
    "必要时提交法务"
  ],
  "permission_context": {
    "user_id": 1,
    "department_id": 1,
    "roles": ["finance_manager"]
  },
  "severity": "critical"
}
```

### 12.2 门禁策略

| Profile | 使用场景 | Recall@5 | MRR@5 | Source Hit@5 | Answer Correctness | Critical Regression |
| --- | --- | --- | --- | --- | --- | --- |
| financial_strict | 金融/财务/风控核心知识 | >= 0.90 | >= 0.80 | >= 0.95 | >= 0.85 | 0 |
| standard | 普通知识库 | >= 0.85 | >= 0.75 | >= 0.90 | >= 0.80 | 0 |
| smoke | 开发自测 | >= 0.70 | >= 0.60 | >= 0.75 | >= 0.70 | 允许非 critical |

### 12.3 失败处理

- Critical case 失败：阻断激活。
- 权限泄露：阻断激活。
- Source Hit 低于门禁：阻断激活。
- Answer Correctness 低于门禁：阻断激活。
- 非核心 case 失败：允许人工复核，但需记录豁免原因。

### 12.4 Harness 相对回归门禁

**描述**

Harness 不仅要判断候选版本是否达到绝对指标，还必须判断候选版本相对当前 Active Version 是否发生退化。金融场景下，候选版本即使绝对分数达标，也不能明显低于当前线上版本。

#### 12.4.1 对比对象

每次候选版本评估必须同时运行或读取两组结果：

- `baseline_version`：当前线上 Active Version。
- `candidate_version`：待激活的 STAGED/PASSED 候选版本。

同一批 eval case、同一权限上下文、同一检索参数下分别评估 baseline 与 candidate，然后计算相对回归指标。

#### 12.4.2 相对指标

| 指标 | 定义 | 默认门禁 |
| --- | --- | --- |
| Recall@5 Delta | `candidate_recall_at_5 - baseline_recall_at_5` | >= -0.02 |
| MRR@5 Delta | `candidate_mrr_at_5 - baseline_mrr_at_5` | >= -0.03 |
| Source Hit Delta | `candidate_source_hit - baseline_source_hit` | >= -0.01 |
| Answer Correctness Delta | `candidate_answer_correctness - baseline_answer_correctness` | >= -0.03 |
| Critical Regression Count | critical case 从通过变为失败的数量 | 0 |
| Lost Source Count | baseline 命中来源但 candidate 丢失来源的 case 数 | 0 for critical |
| New Wrong Answer Count | baseline 答对但 candidate 答错的 case 数 | 0 for critical |
| Permission Regression Count | candidate 出现新增越权召回数量 | 0 |

#### 12.4.3 激活规则

候选版本必须同时满足：

- 绝对门禁通过。
- 相对回归门禁通过。
- critical case 无退化。
- 权限泄露为 0。
- 评估报告已写入 MySQL，并可追溯 baseline/candidate 版本。

如果绝对指标通过但相对指标失败，版本不得自动激活，必须进入人工评审。金融核心知识默认不允许人工豁免 critical regression。

#### 12.4.4 报告要求

Harness 报告必须包含：

- `baseline_version`
- `candidate_version`
- `baseline_metrics`
- `candidate_metrics`
- `metric_delta`
- `regressed_cases`
- `lost_source_cases`
- `new_wrong_answer_cases`
- `permission_regression_cases`
- `activation_recommendation`

验收标准：

- 新版本激活前可以看到相对当前 active version 的指标变化。
- 任意 critical case 退化都会阻断激活。
- 报告能定位每个退化 case 的 query、baseline result、candidate result 和失败原因。

## 13. king-rag 项目架构定位

### 13.1 项目背景

king-rag 是一个全新的企业级金融 RAG 知识库项目，采用 **Python FastAPI 单体后端 + 独立前端工程** 架构。本 PRD 的索引上传规范在 king-rag 中的落地方式是：FastAPI 后端负责文档上传、索引任务调度、Active Version 激活和回滚的全链路。不存在独立的 Java 后端。

### 13.2 架构职责

| 模块 | 职责 |
| --- | --- |
| king-rag Frontend | Vite + Vue 3 前端，负责上传、任务状态、版本历史、Harness 报告、激活/回滚操作入口 |
| king-rag FastAPI | Python 后端全链路：鉴权、上传 API、MySQL 主库管理、权限、版本激活、审计、文件解析、OCR、清洗、结构化、chunk、embedding、Milvus 写入、Harness 执行 |
| MySQL | 生命周期、版本、权限、任务、manifest、报告、审计 |
| Redis | 会话、任务状态缓存、限流 |
| Milvus | 向量检索、Metadata Filter |
| Local Storage | 原始文件与解析产物 |

### 13.3 king-rag 新流程强制要求

king-rag 不存在 Java 后端，所有业务逻辑由 Python FastAPI 负责。新链路必须按以下流程实现：

```text
前端上传文件
  -> FastAPI 鉴权（JWT/Session）
  -> FastAPI 文件校验（后缀/大小/MIME/sha256）
  -> FastAPI 保存原始文件到 local storage
  -> FastAPI 创建 kb_document / kb_document_version / kb_index_job（MySQL）
  -> FastAPI 返回 job_id，不等待索引完成
  -> Index Worker（FastAPI 后台任务）异步领取 job
  -> Index Worker 基于 storage_uri 读取原始文件
  -> Index Worker 执行解析 / OCR / 清洗 / 章节结构化 / Parent-Child Chunk / Metadata / Embedding / Milvus
  -> Index Worker 回写 MySQL chunk manifest、阶段状态和索引统计
  -> Harness 执行版本回归测试
  -> 通过后由 FastAPI 在 MySQL 事务中激活 Active Version
```

强约束：

- FastAPI 上传接口返回值必须是 `document_id`、`document_version_id`、`job_id`、`status`。
- 前端上传成功只代表任务创建成功，不代表文档已可检索。
- Index Worker 不得信任前端传入的纯文本作为最终索引内容，必须从原始文件重新构建。
- Milvus 写入必须包含 `kb_version`、`document_version_id`、`tenant_id`、`permission_scope`、`department_ids`、`user_ids`、`role_codes` 等 metadata。
- 线上检索必须读取 MySQL 当前 active version，并将 active version 写入 Milvus filter。
- Active Version 切换必须由 FastAPI 在 MySQL 事务中完成。
- Harness 未通过时，激活接口必须拒绝。
- 任何跳过 Harness、直接修改 active version 的操作都必须被视为高风险人工操作，并写入审计日志；金融核心知识默认不允许跳过。

#### 13.3.4 king-rag 新项目策略

king-rag 是新项目，不存在旧表兼容负担。所有表从零创建，直接采用版本化模型：

- 文档表使用 `kb_document` + `kb_document_version`。
- chunk 表使用 `kb_chunk_manifest` + `kb_section_manifest`。
- 任务表使用 `kb_index_job` + `kb_index_job_stage`。
- 版本快照使用 `kb_version` + `kb_version_document_snapshot`。
- 所有上传链路从 day 1 就走异步 job + STAGED → Harness → ACTIVATE 流程。

#### 13.3.5 实施验收口径

以下任一情况出现，视为实现偏离 PRD：

- 上传接口等待 OCR、Embedding 或 Milvus 完成后才返回。
- 上传流程在请求内同步解析文档文本作为最终索引输入。
- 新文档写入 Milvus 后立即被线上问答召回（未经 STAGED → Harness → ACTIVATE）。
- 同一个 `document_id` 上传新文件时删除旧版本 chunk。
- Milvus metadata 中缺少 `kb_version` 或权限过滤字段。
- 激活版本时不检查 Harness 结果。
- MySQL 无法查询某个 chunk 对应的 document version、source、权限和激活记录。

## 14. 里程碑

### Phase 1：基础上传与任务状态

| 交付物 | 负责人 | 验收 |
| --- | --- | --- |
| MySQL 表结构 | FastAPI 后端 | 表可迁移，字段覆盖 PRD P0 |
| 上传 API | FastAPI 后端 | 文件校验、落盘、创建 version/job |
| 任务状态 API | FastAPI 后端 | 可查询阶段、错误和重试次数 |
| Index Worker 框架 | FastAPI 后端 | 可消费 job 并更新阶段状态 |

### Phase 2：解析、OCR、清洗、Chunk

| 交付物 | 负责人 | 验收 |
| --- | --- | --- |
| Loader 注册表 | Agent/RAG | 支持 PDF/Word/Text/Table |
| OCR 流程 | Agent/RAG | 输出置信度和复核状态 |
| 内容清洗 | Agent/RAG | 输出清洗文本和差异摘要 |
| Parent-Child Chunk | Agent/RAG | chunk_id 稳定，metadata 完整 |

### Phase 3：Embedding、Milvus、MySQL Manifest

| 交付物 | 负责人 | 验收 |
| --- | --- | --- |
| Embedding 批处理 | FastAPI 后端 | 支持失败定位和重试 |
| Milvus Collection Schema | FastAPI 后端 | 支持版本和权限 filter |
| Chunk Manifest 入库 | FastAPI 后端 | MySQL 可回溯每个 chunk |
| 幂等重试与补偿 | FastAPI 后端 | 重试不重复，失败可恢复 |

### Phase 4：Harness 与版本激活

| 交付物 | 负责人 | 验收 |
| --- | --- | --- |
| Harness Case 管理 | 测试 + Agent/RAG | 支持 eval set |
| Harness 执行与报告 | Agent/RAG | 输出指标和 case 级结果 |
| 激活/回滚 API | 后端 | 事务切换 active version |
| 前端管理页 | 前端 | 可上传、查看、评测、激活、回滚 |

## 15. 验收清单

### 15.1 P0 验收

- 上传文件不会直接进入线上 Active Version。
- 每个上传任务可查看完整阶段状态。
- PDF 文本层解析可用。
- 扫描 PDF 可进入 OCR 并产生置信度。
- OCR 低置信度文档不能自动入库。
- Parent-Child Chunk 可稳定生成。
- MySQL 保存 document/version/job/chunk/harness/audit。
- Milvus 保存 child dense/sparse 向量和 metadata filter 字段。
- 新版本默认 STAGED。
- Harness 不通过不能激活。
- 激活只切换 active version，不删除旧版本。
- 回滚可恢复 previous active version。
- 权限过滤不会召回无权限 chunk。

### 15.2 端到端验收用例

1. 上传普通 PDF，任务完成后版本为 STAGED，线上查询不命中新文档。
2. 对 STAGED 版本运行 Harness，通过后激活，线上查询命中新版本来源。
3. 上传扫描 PDF，OCR 置信度低于阈值，进入人工复核，不能进入 Milvus。
4. 上传 Excel 表格，按行保留表头和单元格键值，查询金额/状态类问题可命中对应行。
5. 新版本 Harness Critical case 失败，激活接口返回拒绝。
6. 激活新版本后执行回滚，线上查询恢复旧版本来源。
7. 无权限用户查询受限文档，Milvus filter 不返回对应 chunk。

## 16. 风险与依赖

| 风险 | 影响 | 缓解 |
| --- | --- | --- |
| OCR 金融字段识别错误 | 错误答案、审计风险 | 低置信度阻断、敏感字段人工复核 |
| Embedding 模型变更导致召回波动 | Recall 下降 | 模型版本进入 kb_version，Harness 对比后激活 |
| Milvus 与 MySQL 状态不一致 | 检索异常或脏数据 | chunk manifest、补偿任务、按版本过滤 |
| 文档过大导致索引耗时长 | 用户等待 | 异步任务、阶段状态、后台队列 |
| 权限 metadata 缺失 | 越权召回 | 缺少 P0 metadata 阻断索引 |
| Harness Case 覆盖不足 | 低质量版本通过 | 金融核心问题集必须持续扩充 |

## 17. 已确认决策

| 编号 | 决策项 | 已确认方案 |
| --- | --- | --- |
| 1 | 单文件最大上传大小 | 第一期定为 100MB |
| 2 | OCR 引擎 | PaddleOCR，默认语言 `ch`，`use_angle_cls=True`，`use_gpu=False` |
| 3 | PDF OCR 渲染 | 使用 PyMuPDF / `fitz` 将 PDF 页面转成 PNG 后交给 PaddleOCR |
| 4 | Embedding 模型 | 使用本地 `models/bge-m3` |
| 5 | Active Version 粒度 | 第一期采用知识库级 Active Version，底层保留文档级 Version 信息 |
| 6 | Answer Correctness | 采用混合评估：规则打分 + LLM Judge + 人工抽检 |
| 7 | Milvus 版本 | Milvus 2.5 |
| 8 | 检索策略 | 第一期直接使用 Milvus Hybrid Retrieval |
| 9 | Milvus 向量字段 | 双向量字段：`dense` 使用 BGE embedding，`sparse` 使用 Milvus BM25 内置函数 |
| 10 | 中文 BM25 | sparse/BM25 必须配置中文 analyzer |
| 11 | 检索兜底 | Hybrid 空向量或异常时退回 dense-only |
