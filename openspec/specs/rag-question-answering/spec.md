# rag-question-answering Specification

## Purpose

定义企业级知识问答能力的正式规范，覆盖意图识别、检索召回、RRF 融合、CrossEncoder 重排、权限过滤、上下文治理、回答生成、多轮会话、审计 trace、调试接口和前端问答体验。

## Requirements

### Requirement: RAG Chat
系统 SHALL 支持已登录用户基于有权访问的知识库发起知识问答。

#### Scenario: 提交知识问题
- **WHEN** 具备 `chat:ask` 权限的用户提交知识问题
- **THEN** 系统 SHALL 基于当前用户可访问的 `ACTIVE` 知识库版本执行问答

#### Scenario: 未登录提问
- **WHEN** 未登录用户访问问答接口
- **THEN** 系统 SHALL 拒绝请求并要求登录

### Requirement: Intent Classification
系统 SHALL 将用户问题分类为固定 10 类意图，并根据意图选择处理路由。

#### Scenario: 高置信度本地意图
- **WHEN** 本地意图模型返回置信度大于等于 `0.78` 的结果
- **THEN** 系统 SHALL 使用该意图结果决定问答路由

#### Scenario: 低置信度意图
- **WHEN** 本地意图模型返回置信度低于 `0.78`
- **THEN** 系统 SHALL 使用 LLM fallback；当 fallback 置信度低于 `0.70`、需要澄清或 fallback 不可用时，系统 SHALL 返回 `CLARIFY`，不得默认进入 `RAG`

#### Scenario: FAQ 与正文问答边界
- **WHEN** 用户问题命中结构化 FAQ、与 FAQ 标准问或相似问高度匹配、且单条 FAQ 足以直接回答
- **THEN** 系统 SHALL 将意图识别为 `FAQ_QUERY` 并路由到 `FAQ_DIRECT`

#### Scenario: FAQ 命中不足
- **WHEN** 用户问题需要跨正文片段综合、解释条款、引用正文证据，或 FAQ 命中不足以直接回答
- **THEN** 系统 SHALL 将问题按 `KNOWLEDGE_QUERY` 处理并路由到 `RAG`

#### Scenario: SQL 和混合查询一期不执行
- **WHEN** 用户问题被识别为 `SQL_QUERY` 或 `HYBRID_QUERY`
- **THEN** 系统 SHALL 只返回可解释拒答并记录 trace，不得执行 SQL、NL2SQL、业务数据库查询或结构化数据分析

#### Scenario: 本地模型标签映射
- **WHEN** 系统加载 `models/bert_query_classifier`
- **THEN** 系统 SHALL 使用固定标签映射 `0=GREETING`、`1=HELP`、`2=FAQ_QUERY`、`3=KNOWLEDGE_QUERY`、`4=FOLLOW_UP`、`5=CLARIFY_REQUIRED`、`6=SENSITIVE_RESTRICTED`、`7=OUT_OF_SCOPE`、`8=SQL_QUERY`、`9=HYBRID_QUERY`，不得依赖隐式标签顺序

### Requirement: Hybrid Retrieval And RRF Fusion
系统 SHALL 使用保守查询变体和 Milvus Hybrid Search（dense + sparse）进行混合召回，并通过 RRF 融合排序后送入 CrossEncoder 重排。

#### Scenario: 查询分析
- **WHEN** 意图识别完成
- **THEN** 系统 SHALL 执行 `QueryAnalysis`，独立输出 `need_rewrite`、`need_variants`、`question_category`、`prefer_table` 和原因标签

#### Scenario: 查询变体生成
- **WHEN** `QueryAnalysis.need_variants=true`
- **THEN** 系统 SHALL 额外生成最多 2 条 query variant，总 query 数最多 3 条，且必须包含原始 query 或 rewritten_query 本身

#### Scenario: 查询变体语义边界
- **WHEN** 系统生成 query variant
- **THEN** 系统 SHALL NOT 新增原问题没有的主体、产品、时间、客户范围或业务动作；无法判断是否扩大语义时 SHALL 丢弃该变体

#### Scenario: 查询变体权限边界
- **WHEN** 系统使用 query variant 执行召回
- **THEN** 系统 SHALL 对每条 query variant 应用相同的租户、知识库、`ACTIVE` 版本对应的 `document_version_id` 和权限过滤

#### Scenario: 混合召回
- **WHEN** 用户提交知识问答
- **THEN** 系统 SHALL 对每条 query variant 同时执行 dense 语义召回和 sparse BM25 关键词召回

#### Scenario: RRF 融合
- **WHEN** dense 和 sparse 召回结果均返回
- **THEN** 系统 SHALL 使用 RRF（k=60）融合不同 query variant、dense 和 sparse 的候选，合并去重后送入 CrossEncoder 重排，并在 trace 中记录命中的 query variant

#### Scenario: sparse 不可用降级
- **WHEN** sparse BM25 生成失败或返回空向量
- **THEN** 系统 SHALL 降级为 dense-only 检索，记录降级原因

### Requirement: CrossEncoder Rerank
系统 SHALL 使用本地 `models/bge-reranker-large` 对融合后的候选进行重排，生产环境默认启用。

#### Scenario: CrossEncoder 重排
- **WHEN** RRF 融合得到候选列表
- **THEN** 系统 SHALL 使用 CrossEncoder 对候选重排并按分数降序返回

#### Scenario: 降级关闭重排
- **WHEN** 调试或故障场景通过配置关闭 CrossEncoder
- **THEN** 系统 SHALL 跳过重排步骤直接使用 RRF 融合结果

### Requirement: Permission Filtered Retrieval
系统 SHALL 在召回时同时应用租户、知识库、版本、角色、部门和用户权限过滤。

#### Scenario: 有权限召回
- **WHEN** 用户对某个 `ACTIVE` 知识库版本具备访问权限
- **THEN** 系统 SHALL 只从该用户有权访问的 chunk 中召回候选内容

#### Scenario: 无权限召回
- **WHEN** 用户无权访问某些 chunk
- **THEN** 系统 SHALL 不得将这些 chunk 作为召回结果或回答来源

### Requirement: Rerank And Answer Generation
系统 SHALL 使用本地 CrossEncoder 对召回候选重排，并基于重排后的上下文生成带来源的回答。

#### Scenario: 上下文候选过滤
- **WHEN** CrossEncoder 重排完成
- **THEN** 系统 SHALL 对候选执行低分过滤、权限再校验、`document_version_id` 再校验和 `chunk_id` 去重，不得直接把 top_k 结果拼入 Prompt

#### Scenario: 上下文治理组装
- **WHEN** 系统组装 Prompt 上下文
- **THEN** 系统 SHALL 优先使用 `parent_content`，合并同文档相邻片段，按 `RetrievalPlan` 限制上下文数量、总长度和单片段长度，并保留文档名、章节、页码、chunk_id、document_version_id 和分数

#### Scenario: FAQ 上下文策略
- **WHEN** FAQ 高置信命中且单条 FAQ 足以直接回答
- **THEN** 系统 SHALL 直接返回 FAQ 标准答案，不调用 LLM

#### Scenario: FAQ 中低置信策略
- **WHEN** FAQ 未达到高置信直出条件
- **THEN** 系统 SHALL 最多将 Top 1-2 条中置信 FAQ 作为标准口径上下文，低置信 FAQ 不得压过正文依据

#### Scenario: 表格上下文优先
- **WHEN** `QueryAnalysis.prefer_table=true`
- **THEN** 系统 SHALL 优先选择 `chunk_type=table` 或带表格定位信息的 chunk，且 FAQ 只允许精确直出

#### Scenario: 生成带来源回答
- **WHEN** 检索和重排得到有效上下文
- **THEN** 系统 SHALL 生成回答并返回引用来源、文档、页码或章节信息

#### Scenario: 无有效上下文
- **WHEN** 检索结果不足以回答问题
- **THEN** 系统 SHALL 拒答或要求澄清，不得编造答案

### Requirement: Session And Multi Turn Context
系统 SHALL 使用 Redis 存储会话上下文，支持多轮追问改写，默认 24 小时过期。

#### Scenario: 会话创建和存储
- **WHEN** 用户首次发起问答
- **THEN** 系统 SHALL 创建 session 并在 Redis 中保存问答历史和命中来源

#### Scenario: 会话过期
- **WHEN** 会话超过 24 小时未活动
- **THEN** 系统 SHALL 清除会话上下文，后续追问视为新问题

#### Scenario: Redis 不可用降级
- **WHEN** Redis 连接失败
- **THEN** 系统 SHALL 降级为单轮问答模式，不阻断主链路

### Requirement: Multi Turn Follow Up
系统 SHALL 支持多轮追问改写，并在改写后重新执行权限、版本、召回、重排和生成。

#### Scenario: 处理追问
- **WHEN** 用户提出依赖上一轮上下文的追问
- **THEN** 系统 SHALL 将追问改写为独立问题并重新执行完整问答链路

#### Scenario: 追问信息不足
- **WHEN** 历史上下文不足以改写追问（指代对象不唯一）
- **THEN** 系统 SHALL 返回澄清问题而不是强行猜测

#### Scenario: 追问复用限制
- **WHEN** 改写后执行重新检索
- **THEN** 系统 SHALL NOT 直接复用上一轮 chunk 作为最终回答依据，最多使用最近 3 轮历史作为改写参考

### Requirement: Audit Trace And Log
系统 SHALL 记录每次问答的完整 trace（`rag_trace`），并记录关键操作审计（`kb_audit_log`）。

#### Scenario: 问答 trace 记录
- **WHEN** 问答完成
- **THEN** 系统 SHALL 写入 `rag_trace`（trace_id、query、rewritten_query、query_analysis、retrieval_plan、query_variants、sources、retrieval_json、answer、confidence、refusal_reason、elapsed_ms）

#### Scenario: 检索诊断记录
- **WHEN** 系统完成检索和上下文治理
- **THEN** 系统 SHALL 在 `retrieval_json` 中记录 Milvus filter、RRF 候选、rerank 候选、context_selected、context_rejected 和各阶段耗时

#### Scenario: 操作审计记录
- **WHEN** 管理员执行激活、回滚、权限变更等操作
- **THEN** 系统 SHALL 写入 `kb_audit_log`（action、target_type、target_id、detail_json、user_id）

### Requirement: Retrieval Debug
系统 SHALL 提供检索调试接口，用于排查召回、重排和上下文选择问题。

#### Scenario: 检索调试
- **WHEN** 具备权限的用户调用 `POST /api/v1/chat/retrieval-debug`
- **THEN** 系统 SHALL 返回 query_analysis、retrieval_plan、query_variants、Milvus filter、RRF 候选、rerank 候选、context_selected 和 context_rejected，且不得调用 LLM 生成最终答案

### Requirement: Chat Frontend
前端 SHALL 提供知识问答页面，展示消息流、回答状态、来源引用、拒答信息和错误状态。

#### Scenario: 展示回答来源
- **WHEN** 系统返回带来源的回答
- **THEN** 前端 SHALL 展示回答内容和对应来源引用
