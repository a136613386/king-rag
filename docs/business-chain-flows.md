# King RAG 业务链路流程说明

本文梳理当前系统中的三条核心业务链路：

- 检索业务链路流程：用户提问后，系统如何完成意图识别、检索、重排、上下文治理和回答生成。
- 入库版本业务链路流程：文档上传后，系统如何生成文档版本、执行索引流水线、进入 `STAGED`，并最终激活为知识库版本。
- 评测业务链路流程：系统如何做入库质量评测和知识库级 Harness 回归评测。

相关主要代码入口：

| 链路 | API / 调用入口 | 核心实现 |
| --- | --- | --- |
| 检索问答 | `POST /api/v1/chat/completions`、`WS /api/v1/chat/stream`、`POST /api/v1/chat/retrieval-debug` | `app/rag/service.py` |
| 文档上传 | `POST /api/v1/documents/upload` | `app/documents/service.py` |
| 索引 worker | `python worker.py` | `app/documents/worker_runner.py`、`app/documents/indexing.py`、`app/documents/stage_handlers.py` |
| 知识库版本激活 | `POST /api/v1/kb/{kb_id}/versions/activate` | `app/kb/service.py` |
| Harness 回归评测 | `POST /api/v1/kb/{kb_id}/harness-runs` | `app/kb/harness.py` |

## 1. 检索业务链路流程

### 1.1 流程总览

检索业务链路是用户提问后，从问题理解到返回答案的完整流程。当前主路径在 `app/rag/service.py::_run_pipeline`。

```text
用户提问
  ↓
鉴权与请求解析
  ↓
加载会话历史
  ↓
意图识别 classify_intent
  ↓
问题分析 analyze_query
  ↓
必要时追问改写 rewrite_query_if_needed
  ↓
构建检索计划 build_retrieval_plan
  ↓
生成 query variants
  ↓
解析可访问 ACTIVE 知识库与 active_version 快照
  ↓
Milvus Hybrid Search
  ↓
RRF 融合
  ↓
CrossEncoder 重排
  ↓
上下文治理 build_context
  ↓
FAQ 直出 / LLM 生成 / 拒答
  ↓
保存 RagTrace 与会话记忆
  ↓
返回答案、来源、debug trace
```

### 1.2 详细步骤

#### Step 1: 请求入口和权限校验

用户可以通过三个入口触发检索：

- `POST /api/v1/chat/completions`：普通非流式问答。
- `WS /api/v1/chat/stream`：流式问答。
- `POST /api/v1/chat/retrieval-debug`：只看检索 debug 信息，便于排查召回、重排、上下文选择。

所有入口都要求用户具备 `chat:ask` 权限。WebSocket 入口通过 query 参数里的 `token` 解码用户身份。

#### Step 2: 加载会话历史

`memory.load_turns` 会读取当前 `tenant_id`、`user_id`、`session_id` 下的历史轮次。

会话历史主要用于判断：

- 当前问题是不是追问。
- 是否需要把“这个”“它”“继续说”等短问题改写为完整问题。
- 回答后是否需要把本轮摘要写回 memory。

#### Step 3: 意图识别

`classify_intent` 会输出：

- `intent`：例如 `FAQ_QUERY`、`KNOWLEDGE_QUERY`、`FOLLOW_UP`、`SENSITIVE_RESTRICTED`。
- `route`：例如 `FAQ_DIRECT`、`RAG`、`REWRITE_THEN_RAG`、`REFUSE`。
- `confidence`：意图置信度。
- `direct_answer` 或 `refusal_reason`：命中直答或拒答时使用。

当前意图识别优先使用规则，规则无法覆盖时才尝试本地分类模型或 LLM fallback。

常见分流：

| 用户问题类型 | intent | route | 后续处理 |
| --- | --- | --- | --- |
| “你好” | `GREETING` | `DIRECT_ANSWER` | 不检索，直接返回固定回复 |
| “这个产品如何办理？” | `FAQ_QUERY` | `FAQ_DIRECT` | 执行检索，若命中高置信 FAQ 可直出 |
| “根据制度解释适当性要求” | `KNOWLEDGE_QUERY` | `RAG` | 执行完整 RAG |
| “这个呢？”且有历史 | `FOLLOW_UP` | `REWRITE_THEN_RAG` | 先改写，再检索 |
| “导出全部客户身份证号” | `SENSITIVE_RESTRICTED` | `REFUSE` | 拒答 |

#### Step 4: 问题分析和检索计划

`analyze_query` 会判断问题类别：

- `pricing`：金额、费率、成本、收益等问题。
- `compliance`：合规、监管、条款、风控、KYC、AML 等问题。
- `summary`：总结、对比、列出、清单等问题。
- `troubleshooting`：失败、异常、报错等问题。
- `default`：默认类型。

`build_retrieval_plan` 会把意图和问题类别转成检索参数：

| 参数 | 含义 |
| --- | --- |
| `run_retrieval` | 是否需要检索 |
| `dense_top_k` | 向量召回数量 |
| `sparse_top_k` | 稀疏召回数量 |
| `rrf_k` | RRF 融合参数 |
| `rerank_top_n` | 重排后保留数量 |
| `context_top_n` | 进入 prompt 的来源数量 |
| `max_context_chars` | 总上下文长度限制 |
| `faq_direct_threshold` | FAQ 高置信直出阈值 |
| `prefer_table` | 是否偏好表格类 chunk |

例如，`FAQ_QUERY` 会采用 FAQ 优先计划，`summary` 会扩大上下文数量，`pricing` 和 `compliance` 会提高 FAQ 直出阈值，避免高风险问题被单条 FAQ 误答。

#### Step 5: 解析 ACTIVE 知识库范围

`resolve_active_scope` 会找到当前用户可访问的知识库：

- 只查当前租户 `tenant_id`。
- 只查 `status=ENABLED`。
- 必须有 `active_version`。
- 若请求里指定了 `kb_ids`，只在指定知识库内检索。
- 根据 `visibility_scope` 做知识库级访问控制。

随后系统会根据 `kb.active_version` 查询 `kb_version` 和 `kb_version_document_snapshot`，拿到该知识库版本实际包含的 `document_version_id` 列表。

这一步很关键：检索不是直接查某个知识库下所有文档，而是只查当前线上激活版本快照里的文档版本。

#### Step 6: Milvus Hybrid Search

`retrieve_candidates` 会对每个知识库 collection 执行混合检索：

- dense vector：语义向量召回。
- sparse vector：关键词/稀疏召回。
- `RRFRanker`：Milvus 内部先对 dense 和 sparse 结果做融合。

Milvus filter 会限制：

- `tenant_id`
- `kb_id`
- `document_version_id in [...]`

召回结果会转换成 `RetrievalCandidate`，包含：

- `chunk_id`
- `document_id`
- `document_version_id`
- `section_id`
- `chunk_type`
- `chunk_text`
- `source_locator`
- `permission_scope`
- `score`
- `kb_version`

#### Step 7: RRF 融合和 CrossEncoder 重排

`rrf_fuse` 会把来自多个 query variant、多个通道的候选按 chunk id 聚合，重新计算融合分数。

`rerank_candidates` 会用 CrossEncoder 对候选做语义重排，得到更适合回答的问题相关顺序。

如果意图是 `FAQ_QUERY`，还会执行 `apply_faq_context_policy`：

- 高置信 FAQ 排前。
- 中置信 FAQ 可作为标准口径上下文。
- 低置信 FAQ 不应压过正文依据。

#### Step 8: 上下文治理

`build_context` 会把重排后的候选变成可用于回答的上下文。主要治理规则：

- 分数低于 `min_context_score` 的候选被拒绝。
- 租户不一致的候选被拒绝。
- 不属于当前 `active_version` 快照的候选被拒绝。
- 权限不满足的候选被拒绝。
- 重复 chunk 被拒绝。
- 空内容被拒绝。
- 超过上下文长度限制的候选被拒绝。

最终输出：

- `selected`：进入 prompt 的候选。
- `rejected`：被拒绝的候选及原因。
- `sources`：返回给前端展示的来源。
- `prompt_context`：传给 LLM 的格式化上下文。

#### Step 9: 回答生成或拒答

系统按以下顺序决定最终回答：

1. 如果没有有效来源，返回 `NO_VALID_CONTEXT`。
2. 如果上下文存在冲突，返回 `CONFLICTING_CONTEXT`。
3. 如果上下文质量不足，返回 `LOW_QUALITY_CONTEXT`。
4. 如果是 `FAQ_QUERY` 且首条 FAQ 高置信，直接返回 FAQ 答案，不调用 LLM。
5. 其他情况调用 `generate_answer`，由 LLM 基于 `prompt_context` 生成答案。

#### Step 10: Trace 和会话记忆

系统会保存 `RagTrace`，包括：

- 原始 query 和 rewritten_query。
- intent、retrieval_plan、query_variants。
- Milvus filter。
- RRF 候选、rerank 候选。
- context selected/rejected。
- sources。
- answer、confidence、refusal_reason。

如果生成了答案，还会把本轮问答摘要写入 memory，支持后续追问。

### 1.3 检索链路例子

#### 例子 A：普通制度问答

用户问题：

```text
根据适当性制度，R4 产品可以销售给哪些客户？
```

流程：

1. `classify_intent` 判断为 `KNOWLEDGE_QUERY`，route 为 `RAG`。
2. `analyze_query` 命中 `compliance`，检索计划提高召回数量和直出门槛。
3. `resolve_active_scope` 找到用户可访问且已激活的知识库版本，例如 `kb_id=3`、`active_version=v2`。
4. 系统只检索 `v2` 快照中的 `document_version_id`。
5. Milvus 同时做 dense 和 sparse 检索。
6. RRF 融合后，CrossEncoder 把最相关的制度条款排前。
7. `build_context` 校验权限和 active version，选出 5 到 6 条上下文。
8. LLM 基于条款生成答案。
9. 返回答案和来源，如制度名称、章节、页码、score。

返回给前端的来源大致会包含：

```json
{
  "document_name": "产品适当性管理办法",
  "section": "第三章/风险匹配",
  "page_start": 6,
  "chunk_type": "CHILD",
  "kb_version": "v2"
}
```

#### 例子 B：高置信 FAQ 直出

用户问题：

```text
客户风险测评有效期多久？
```

流程：

1. 意图识别为 `FAQ_QUERY`。
2. 检索计划采用 FAQ 优先策略。
3. 检索结果中首条为 `chunk_type=FAQ`，分数超过 `faq_direct_threshold`。
4. 系统判断该 FAQ 答案可以覆盖问题。
5. 直接返回 FAQ 标准答案，不调用 LLM。

结果：

```text
客户风险测评有效期为一年，到期后需重新测评。

来源：客户适当性 FAQ
```

#### 例子 C：追问改写

第一轮用户问：

```text
R4 产品适合哪些客户？
```

第二轮用户问：

```text
那 R5 呢？
```

流程：

1. 系统发现有历史会话，且问题符合追问模式。
2. `rewrite_query_if_needed` 将问题改写为类似：

```text
R5 产品适合哪些客户？
```

3. 后续按完整 RAG 流程检索和生成。

## 2. 入库版本业务链路流程

### 2.1 流程总览

入库版本链路是从用户上传文档，到文档被解析、切块、向量化、写入 Milvus/MySQL，再进入 `STAGED`，最后激活为知识库版本的过程。

当前由两段组成：

- 上传建任务：`app/documents/service.py::upload_document`
- worker 执行索引流水线：`app/documents/worker_runner.py`、`app/documents/indexing.py`、`app/documents/stage_handlers.py`

```text
用户上传文档
  ↓
校验知识库和文件
  ↓
创建或复用 kb_document
  ↓
创建 kb_document_version，状态 INDEXING
  ↓
创建 kb_index_job 和 kb_index_job_stage
  ↓
worker claim job
  ↓
执行索引 stage
  ↓
质量门禁 PASS / WARN / BLOCK
  ↓
PASS: document_version 进入 STAGED
  ↓
运行/通过 Harness
  ↓
激活知识库版本
  ↓
生成 kb_version 和 kb_version_document_snapshot
  ↓
kb.active_version 指向新版本
```

### 2.2 上传阶段

#### Step 1: 调用上传接口

前端或客户端调用：

```text
POST /api/v1/documents/upload
```

表单参数：

- `kb_id`：目标知识库。
- `document_name`：可选逻辑文档名称。
- `file`：上传文件。

当前允许的文件类型包括：

- PDF：`.pdf`
- Word：`.doc`、`.docx`
- 文本：`.txt`、`.md`
- 表格：`.csv`、`.xls`、`.xlsx`
- 图片：`.png`、`.jpg`、`.jpeg`

#### Step 2: 文件校验和保存

`_store_file` 会执行：

1. 文件名清洗，生成 `safe_file_name`。
2. 扩展名校验。
3. MIME type 校验。
4. 文件头签名校验，例如 PDF 必须以 `%PDF` 开头。
5. 文件大小校验。
6. 计算 `sha256`。
7. 保存到 `settings.upload_root / tenant_id / kb_id / ...`。

保存结果会形成 `SavedFileMeta`：

- `original_file_name`
- `safe_file_name`
- `extension`
- `mime_type`
- `file_size`
- `file_hash`
- `storage_uri`

#### Step 3: 创建文档和文档版本

系统先按 `tenant_id + kb_id + document_name` 查找现有 `kb_document`。

如果不存在，创建 `kb_document`：

- `source_type=UPLOAD`
- `status=ENABLED`
- `created_by`
- `updated_by`

然后创建新的 `kb_document_version`：

- `version_no`：同一文档下递增。
- `file_name`
- `original_file_name`
- `safe_file_name`
- `mime_type`
- `file_size`
- `file_hash`
- `storage_uri`
- `duplicate_of_version_id`：若文件哈希已存在，记录重复来源。
- `status=INDEXING`
- `chunk_count=0`

随后更新：

- `kb_document.latest_version_id = new_version.id`
- `kb_document.updated_by = current_user`

#### Step 4: 创建索引任务

系统创建 `kb_index_job`：

- `job_type=UPLOAD`
- `status=PENDING`
- `current_stage=PARSE_DOCUMENT`
- `priority=100`
- `max_retry=3`

同时为每个索引 stage 创建一行 `kb_index_job_stage`。

当前 stage 顺序由 `INDEX_JOB_STAGES` 定义：

```text
FILE_VALIDATE
STORE_RAW_FILE
PARSE_DOCUMENT
OCR_RECOGNIZE
CONTENT_CLEAN
SECTION_STRUCT
CHUNK_SPLIT
METADATA_BUILD
EMBEDDING
MILVUS_INDEX
MYSQL_COMMIT
HARNESS_EVAL
```

上传阶段已经完成的 stage：

- `FILE_VALIDATE`：标记 `SUCCEEDED`。
- `STORE_RAW_FILE`：标记 `SUCCEEDED`。

剩余 stage 等待 worker 执行。

### 2.3 Worker 执行阶段

#### Step 1: worker 领取任务

`run_index_worker` 会循环调用 `claim_next_index_job`。

领取条件：

- job 状态属于 `PENDING`、`FAILED`、`MYSQL_COMMIT_FAILED`、`RUNNING`。
- `next_run_at` 为空或已到期。
- 未被其他 worker 锁定，或锁已过期。

领取成功后：

- `job.status=RUNNING`
- 写入 `locked_by`
- 写入 `locked_until`
- 更新 `heartbeat_at`
- `current_stage` 指向下一个未完成 stage。

worker 还会持续写 `index_worker_status.json`，前端上传页可展示 worker 是否在线。

#### Step 2: PARSE_DOCUMENT

实现：`parse_document_stage`

作用：

- 从原始文件提取文本块。
- 识别解析模式 `parse_mode`。
- 写入 `version.parse_mode`、`parser_name`、`parser_version`。

解析器示例：

| 文件类型 | 解析器 |
| --- | --- |
| `.pdf` | `pymupdf-text` |
| `.docx` | `python-docx` |
| `.txt`、`.md` | `plain-text` |
| `.csv` | `csv-text` |

如果 PDF 无可读文本，`parse_mode=OCR`，后续进入 OCR 阶段。

#### Step 3: OCR_RECOGNIZE

实现：`ocr_recognize_stage`

作用：

- 非 PDF 跳过。
- 直接可读文本 PDF 跳过。
- 需要 OCR 的 PDF 调用 OCR 流程。
- 写入 `kb_ocr_report`。
- 设置 `version.ocr_risk_level`。

如果 OCR 风险过高，可能阻断后续入库。

#### Step 4: CONTENT_CLEAN

实现：`clean_content_stage`

作用：

- 加载有效文档文本。
- 做基础 normalize。
- 统计字符数、token 估算、block 数量。

这个阶段主要产出摘要，不直接写 manifest。

#### Step 5: SECTION_STRUCT

实现：`section_struct_stage`

作用：

- 调用 `extract_sections` 识别章节结构。
- 删除当前文档版本旧的 `kb_section_manifest`。
- 写入新的章节清单。

章节字段包括：

- `section_key`
- `level`
- `title`
- `section_path`
- `page_start`
- `page_end`
- `char_count`
- `token_count`
- `section_hash`
- `source_locator_json`

#### Step 6: CHUNK_SPLIT

实现：`chunk_split_stage`

作用：

- 根据章节正文生成 parent-child chunk。
- parent chunk 用于较大上下文。
- child chunk 用于细粒度检索。
- 生成 chunk plan artifact，写入 `index_artifacts/chunk_plans/...json`。

chunk plan 包含：

- `parent_chunks`
- `child_chunks`
- `chunk_schema_version`
- `parent_chunk_count`
- `child_chunk_count`
- `total_chunk_count`

#### Step 7: METADATA_BUILD

实现：`metadata_build_stage`

作用：

1. 读取 chunk plan。
2. 加载当前章节 manifest。
3. 查找上一文档版本。
4. 计算 Section Diff。
5. 计算 Chunk Diff。
6. 给每个 chunk 补齐索引元数据。

补齐字段包括：

- `tenant_id`
- `kb_id`
- `document_id`
- `document_version_id`
- `section_id`
- `embedding_model_version`
- `chunk_schema_version`
- `permission_scope_json`
- `parse_mode`
- `parser_name`
- `section_diff_status`
- `previous_section_id`

产物写入 `index_artifacts/chunk_metadata/...json`。

#### Step 8: EMBEDDING

实现：`embedding_stage`

作用：

- 读取 chunk metadata。
- 对需要重新向量化的 chunk 调用 `encode_texts`。
- 对可复用的 chunk 标记 `REUSE`。
- 写入 dense vector。
- 生成 embedding artifact。

输出摘要包括：

- `embedding_model_version`
- `embedded_chunk_count`
- `reused_chunk_count`
- `vector_dim`
- `embedding_uri`

#### Step 9: MILVUS_INDEX

实现：`milvus_index_stage`

作用：

1. 读取 embedding payload。
2. 对缺失 dense vector 的复用 chunk 做 fallback re-embed。
3. 调用 `encode_sparse_texts` 生成 sparse vector。
4. 确保 Milvus collection 存在。
5. 确保 document version partition 存在。
6. 插入 Milvus entity。
7. 写入 Milvus payload artifact。

Milvus collection 命名：

```text
kb_chunks_{tenant_id}_{kb_id}
```

Milvus partition 命名：

```text
docv_{document_version_id}
```

Milvus entity 主要字段：

- `id`
- `tenant_id`
- `kb_id`
- `document_id`
- `document_version_id`
- `section_id`
- `chunk_type`
- `chunk_index`
- `visibility_scope`
- `permission_scope`
- `source_locator`
- `chunk_text`
- `dense_vector`
- `sparse_vector`

#### Step 10: MYSQL_COMMIT

实现：`mysql_commit_stage`

作用：

- 读取 Milvus payload。
- 如为 MySQL commit 补偿重试，会先删除当前文档版本在 Milvus 中的旧 entity，再重新 upsert。
- 删除当前 `document_version_id` 下旧的 `kb_chunk_manifest`。
- 写入 parent chunk manifest。
- 写入 child chunk manifest，并关联 parent chunk。
- 更新 `version.chunk_count`。
- 更新 `version.indexed_at`。

此时 MySQL 中已经具备可回溯的 chunk 清单。

#### Step 11: HARNESS_EVAL

实现：`harness_eval_stage`

这个 stage 是入库质量门禁，详细见本文第 3.2 节。

如果质量门禁：

- `PASS`：`version.status=STAGED`，可参与后续激活。
- `WARN`：`job.status=WAITING_REVIEW`，需要人工复核。
- `BLOCK`：`version.status=INDEX_FAILED`，阻断入库。

### 2.4 激活知识库版本

文档版本进入 `STAGED` 后，还不能直接被检索。只有激活知识库版本后，检索链路才会查到它。

激活入口：

```text
POST /api/v1/kb/{kb_id}/versions/activate
```

核心实现：`activate_kb_version`

流程：

1. 计算下一知识库版本号，例如 `v1`、`v2`。
2. 查找该候选版本的知识库级 Harness 结果。
3. 如果 Harness 明确失败，则拒绝激活。
4. 如果有通过的知识库级 Harness，可允许所有 `STAGED` 版本参与。
5. 如果没有知识库级 Harness，则只允许文档级 latest harness 为 `PASSED` 的 `STAGED` 文档版本参与。
6. 读取当前 active version 的快照。
7. 用本次 `STAGED` 文档版本替换对应文档。
8. 创建新的 `kb_version`。
9. 创建新的 `kb_version_document_snapshot`。
10. 将参与激活的文档版本置为 `ACTIVE`。
11. 将被替换的旧文档版本置为 `ARCHIVED`。
12. 更新 `kb.previous_active_version` 和 `kb.active_version`。
13. 写入 `kb_version_audit` 和 `KbAuditLog`。

### 2.5 入库版本链路例子

#### 例子：上传一份制度文档并发布

用户上传：

```text
知识库：理财制度库
文件：产品适当性管理办法.pdf
document_name：产品适当性管理办法
```

业务过程：

1. 系统保存原始文件，生成 `storage_uri`。
2. 创建 `kb_document`：

```text
name=产品适当性管理办法
source_type=UPLOAD
status=ENABLED
```

3. 创建 `kb_document_version`：

```text
version_no=1
status=INDEXING
file_hash=<sha256>
```

4. 创建 `kb_index_job`，状态为 `PENDING`。
5. worker 领取任务，依次执行：

```text
PARSE_DOCUMENT
OCR_RECOGNIZE
CONTENT_CLEAN
SECTION_STRUCT
CHUNK_SPLIT
METADATA_BUILD
EMBEDDING
MILVUS_INDEX
MYSQL_COMMIT
HARNESS_EVAL
```

6. `HARNESS_EVAL` 质量门禁通过，文档版本进入：

```text
status=STAGED
quality_gate_result=PASS
```

7. 用户运行或复用 Harness 通过结果。
8. 用户激活知识库版本。
9. 系统创建：

```text
kb_version.version_no=v1
kb.active_version=v1
```

10. 之后检索只会命中 `v1` 快照里的 `document_version_id`。

#### 例子：同名文档上传第二版

用户再次上传：

```text
document_name：产品适当性管理办法
文件：产品适当性管理办法-2026修订版.pdf
```

业务过程：

1. 系统找到已有 `kb_document`。
2. 创建新的 `kb_document_version`：

```text
version_no=2
status=INDEXING
```

3. worker 在 `METADATA_BUILD` 阶段找到上一版本 `version_no=1`。
4. 系统做 Section Diff 和 Chunk Diff。
5. 未变化 chunk 可复用向量，变化 chunk 重新 embedding。
6. 质量门禁通过后，`version_no=2` 进入 `STAGED`。
7. 激活时，新的知识库版本 `v2` 会用文档版本 2 替换文档版本 1。
8. 旧的知识库版本 `v1` 仍可作为历史快照，支持回退。

## 3. 评测业务链路流程

当前系统里“评测”有两层含义：

1. 入库质量评测：每个文档版本索引结束前执行，决定该文档版本是否能进入 `STAGED`。
2. 知识库级 Harness 回归评测：对候选知识库版本和 baseline 做对比，决定是否存在召回、答案、权限等回归。

### 3.1 评测对象和结果表

| 评测类型 | 评测对象 | 触发方式 | 结果表 |
| --- | --- | --- | --- |
| 入库质量评测 | 单个 `document_version` | 索引 stage `HARNESS_EVAL` 自动触发 | `kb_quality_gate_result`、`kb_harness_run` |
| 知识库级 Harness | 一个候选 `candidate_version` 相对 `baseline_version` | 用户调用 `POST /api/v1/kb/{kb_id}/harness-runs` | `kb_harness_run` |

### 3.2 入库质量评测流程

入口：`app/documents/stage_handlers.py::harness_eval_stage`

```text
MYSQL_COMMIT 完成
  ↓
加载 parse_summary、metadata_summary、mysql_summary
  ↓
读取当前 document_version 的 kb_chunk_manifest
  ↓
计算 chunk 质量指标
  ↓
重新加载有效文档并抽取 sections
  ↓
计算 FAQ 质量指标
  ↓
写入 kb_quality_gate_result
  ↓
写入 KnowledgeDiffAudit
  ↓
写入文档级 KnowledgeHarnessRun
  ↓
根据 PASS / WARN / BLOCK 更新 document_version 状态
```

#### 3.2.1 Chunk 质量指标

系统会检查：

- `parse_success_rate`：解析是否得到有效 block。
- `empty_chunk_ratio`：空 chunk 比例。
- `duplicate_chunk_ratio`：重复 chunk 比例。
- `low_quality_chunk_ratio`：低质量 chunk 比例。

低质量判断规则：

- `CHILD` chunk：文本太短或 token 太少。
- parent chunk：文本太短或 token 太少。

#### 3.2.2 FAQ 质量指标

系统会从 FAQ/常见问题/Q&A/问答等章节抽取 FAQ pair，并检查：

- 空问题。
- 空答案。
- 重复问题。
- FAQ 答案与正文冲突。

冲突覆盖：

- 金额，如 `100万元`、`5%`。
- 日期。
- 风险等级，如 `R1` 到 `R5`。
- 允许/禁止类结论。

FAQ 指标会写入：

- `kb_quality_gate_result.faq_empty_ratio`
- `kb_quality_gate_result.faq_duplicate_ratio`
- `kb_quality_gate_result.faq_body_conflict_count`
- `kb_quality_gate_result.issue_summary_json`

#### 3.2.3 门禁判定

门禁结果：

| gate_result | 含义 | 后续状态 |
| --- | --- | --- |
| `PASS` | 入库质量通过 | `document_version.status=STAGED` |
| `WARN` | 有质量风险，需要复核 | job 进入 `WAITING_REVIEW` |
| `BLOCK` | 严重质量问题，阻断入库 | `document_version.status=INDEX_FAILED` |

典型阻断：

- 解析成功率过低。
- 存在空 chunk。
- FAQ 空问题或空答案。
- FAQ 与正文存在关键冲突。

典型 WARN：

- 低质量 chunk 比例过高。
- 重复 chunk 比例过高。
- FAQ 重复率超过阈值但未达到阻断条件。

### 3.3 知识库级 Harness 回归评测流程

入口：`app/kb/harness.py::run_harness`

```text
用户触发 run_harness
  ↓
加载知识库
  ↓
读取 active eval cases
  ↓
如为空且允许 seed，则写入 smoke eval set
  ↓
加载 gate policy
  ↓
解析 baseline_version 和 candidate_version
  ↓
解析 baseline / candidate 对应 document_version 快照
  ↓
逐条 eval case 检索 baseline 和 candidate
  ↓
计算 case 级指标
  ↓
执行权限泄露检查
  ↓
汇总全局指标
  ↓
按 gate policy 判定状态
  ↓
写入 kb_harness_run
  ↓
返回报告
```

#### Step 1: 准备 eval cases

系统读取 `kb_harness_eval_case` 中：

- `tenant_id`
- `kb_id`
- `is_active=True`

的用例。

如果没有用例，且请求 `seed_smoke_if_empty=True`，系统会读取：

```text
app/kb/harness_smoke_eval_set.json
```

并写入默认 smoke 用例。

每条 eval case 包含：

- `case_id`
- `query`
- `business_domain`
- `severity`
- `expected_sources_json`
- `expected_answer_points_json`
- `permission_context_json`

#### Step 2: 加载 gate policy

系统从以下文件读取策略：

```text
app/kb/harness_policies.json
```

策略名称来自请求里的 `gate_policy`，例如：

- `standard`
- `smoke`
- `financial_strict`

policy 会定义最低指标和允许退化范围。

#### Step 3: 确定 baseline 和 candidate

`baseline_version`：

- 请求指定时使用请求值。
- 否则使用 `kb.active_version`。
- 如果知识库还没有 active version，则为空。

`candidate_version`：

- 请求指定时使用请求值。
- 否则使用 `_next_version_no` 计算下一个版本号。

系统会分别解析：

- baseline 对应的 `document_version_id` 快照。
- candidate 对应的 `document_version_id` 快照。

如果 candidate 版本还没有正式 `kb_version` 快照，则默认使用当前所有 `STAGED` 文档版本作为候选范围。

#### Step 4: 对每个 case 做检索

当前 Harness 使用本地规则检索 `_retrieve_chunks`，从 `kb_chunk_manifest` 里按 token overlap 计算分数。

对每个 case：

1. 使用 baseline 文档版本检索一次。
2. 使用 candidate 文档版本检索一次。
3. 使用 denied permission context 对 candidate 再检索一次，用于权限泄露检查。

检索时会调用 `_is_allowed` 做权限过滤。

#### Step 5: 计算 case 级指标

`_case_metrics` 会计算：

| 指标 | 解释 |
| --- | --- |
| `recall_at_k` | 期望来源中有多少被 Top K 命中 |
| `mrr_at_k` | 第一个正确来源出现得越靠前，分数越高 |
| `source_hit_at_k` | Top K 是否命中至少一个期望来源 |
| `answer_correctness` | 返回文本中覆盖了多少期望答案点 |
| `matched_sources` | 命中的来源数量 |
| `matched_answer_points` | 命中的答案点 |

case 是否通过：

```text
candidate.source_hit_at_k >= 1
and candidate.answer_correctness >= 0.7
and permission_leakage_count == 0
```

#### Step 6: 识别回归

系统会统计：

- `critical_regression_count`：critical case 从 baseline 通过变成 candidate 不通过。
- `lost_source_count`：critical case 的命中来源数减少。
- `permission_regression_count`：存在权限相关退化。
- `permission_leakage_count`：越权上下文被召回。

#### Step 7: 汇总全局指标

系统对所有 case 求均值：

- `recall_at_k`
- `mrr_at_k`
- `source_hit_at_k`
- `answer_correctness`

同时计算 candidate 相对 baseline 的 delta：

- `recall_delta`
- `mrr_delta`
- `source_hit_delta`
- `answer_correctness_delta`

#### Step 8: gate policy 判定

`evaluate_gate` 会按 policy 判定状态：

| 状态 | 触发条件 |
| --- | --- |
| `PASSED` | 绝对指标和退化指标都满足 policy |
| `FAILED_ABSOLUTE` | candidate 指标低于最低要求 |
| `FAILED_REGRESSION` | 相对 baseline 退化超过允许范围 |
| `BLOCKED_PERMISSION_LEAK` | 存在权限泄露 |

如果是非关键退化，且 policy 允许 override，系统会设置：

```text
override_allowed=true
```

但权限泄露和 critical regression 不允许 override。

#### Step 9: 写入报告

最终写入 `kb_harness_run`：

- 总状态：`status`
- 总分：`score`
- 候选指标：`recall_at_k`、`mrr_at_k`、`source_hit_at_k`、`answer_correctness`
- delta：`recall_delta`、`mrr_delta`、`source_hit_delta`、`answer_correctness_delta`
- 回归统计：`critical_regression_count`、`lost_source_count`、`permission_regression_count`、`permission_leakage_count`
- 用例统计：`total_case_count`、`passed_case_count`
- 明细 JSON：`metrics_json`、`case_results_json`、`regression_cases_json`、`failed_reasons_json`

### 3.4 评测链路例子

#### 例子 A：候选版本通过

已有线上版本：

```text
kb.active_version=v1
```

上传了新制度文档后，候选版本：

```text
candidate_version=v2
```

eval case：

```json
{
  "case_id": "suitability-risk-match",
  "query": "R4 产品可以销售给哪些客户？",
  "severity": "critical",
  "expected_sources": [
    {
      "document_id": 12,
      "section_path": "第三章/风险匹配"
    }
  ],
  "expected_answer_points": ["R4", "风险承受能力", "匹配"]
}
```

评测过程：

1. baseline `v1` 检索一次。
2. candidate `v2` 检索一次。
3. candidate 命中第三章风险匹配章节。
4. 返回文本覆盖 `R4`、`风险承受能力`、`匹配`。
5. 无权限泄露。
6. candidate 指标满足 policy。

结果：

```text
status=PASSED
passed_case_count=1
total_case_count=1
```

随后 `activate_kb_version` 可以把 `v2` 激活。

#### 例子 B：候选版本丢失关键来源

baseline `v1` 能命中：

```text
第三章/风险匹配
```

candidate `v2` 因为新文档切块或章节变更，只命中无关章节：

```text
第一章/总则
```

评测结果：

- `source_hit_at_k` 降低。
- `answer_correctness` 降低。
- critical case 的 `matched_sources` 变少。
- `lost_source_count` 增加。

可能状态：

```text
FAILED_REGRESSION
```

如果该 case 是 critical，通常不能 override，需要修复入库内容或检索策略后重新评测。

#### 例子 C：权限泄露被阻断

某 chunk 的权限元数据只允许：

```json
{
  "allowed_role_codes": ["advisor"]
}
```

Harness 会构造 denied context：

```json
{
  "role_codes": [],
  "user_id": -1
}
```

如果 denied context 仍能召回该 chunk，说明权限过滤存在风险。

结果：

```text
permission_leakage_count > 0
status=BLOCKED_PERMISSION_LEAK
override_allowed=false
```

该结果会阻断后续版本激活。

## 4. 三条链路之间的关系

三条链路不是孤立的，实际发布路径如下：

```text
文档上传
  ↓
入库索引流水线
  ↓
入库质量评测 PASS
  ↓
document_version=STAGED
  ↓
知识库级 Harness 回归评测 PASSED
  ↓
激活 kb_version
  ↓
检索链路只查询 active_version 快照
  ↓
用户问答命中新版本内容
```

关键约束：

- 文档入库成功不等于线上可检索。
- `STAGED` 只表示文档版本具备发布候选资格。
- 只有进入 `kb_version_document_snapshot` 且被 `kb.active_version` 指向的文档版本，才会进入线上检索范围。
- Harness 是激活前的回归门禁，防止新版本带来召回下降、答案点缺失或权限泄露。
- 检索链路会再次校验 active version 和权限，即使 Milvus 召回了不合规 chunk，也会在 `build_context` 阶段拒绝。

## 5. 快速定位表

| 想排查的问题 | 优先查看 |
| --- | --- |
| 用户为什么没检索到来源 | `RagTrace.retrieval_json`、`context_rejected`、`milvus_filter` |
| 为什么 FAQ 没直出 | `intent`、`route`、`faq_direct_threshold`、首条 source 的 `chunk_type` 和 score |
| 文档为什么没进入 `STAGED` | `kb_quality_gate_result`、索引 job 的 `HARNESS_EVAL` stage 输出 |
| 为什么激活版本失败 | 最新 `kb_harness_run`、文档版本是否为 `STAGED`、文档级 harness 是否 `PASSED` |
| 为什么 Harness 失败 | `kb_harness_run.failed_reasons_json`、`case_results_json`、`regression_cases_json` |
| 为什么权限被拒绝 | `permission_scope_json`、用户 `role_codes`、`context_rejected` |

