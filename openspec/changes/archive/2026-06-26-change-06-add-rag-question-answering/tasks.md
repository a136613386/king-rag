## 1. 问答接口与前端页面
- [x] 1.1 实现 WebSocket 流式问答接口（事件协议：start/status/token/end/error）。
- [x] 1.2 实现 HTTP `POST /api/v1/chat/completions` 兜底接口。
- [x] 1.3 实现前端知识问答页面、消息列表、输入框和流式 token 渲染。
- [x] 1.4 实现来源引用（文档名/章节路径/页码/分数/片段摘要）、拒答原因和 trace_id 展示。

## 2. 意图识别与路由
- [x] 2.1 实现规则意图识别器（空问题/问候/帮助/敏感操作/隐私数据/明显越界）。
- [x] 2.2 接入本地 `models/bert_query_classifier` 意图模型，置信度 >= 0.78 直接采用。
- [x] 2.3 实现 LLM fallback JSON 分类（输出 intent/route/confidence/reason/need_clarification）。
- [x] 2.4 实现 10 类意图到 8 类路由的映射（DIRECT_ANSWER/FAQ_DIRECT/RAG/REWRITE_THEN_RAG/CLARIFY/REFUSE/FUTURE_SQL/FUTURE_HYBRID）。
- [x] 2.5 固定 FAQ 边界：只有结构化 FAQ 高匹配且单条 FAQ 可直接回答时走 `FAQ_DIRECT`，否则走 `RAG`。
- [x] 2.6 固定 `SQL_QUERY`、`HYBRID_QUERY` 一期策略：只识别、拒答、记录 trace，不执行 SQL/NL2SQL/结构化分析。
- [x] 2.7 固定本地模型标签映射：`0=GREETING`、`1=HELP`、`2=FAQ_QUERY`、`3=KNOWLEDGE_QUERY`、`4=FOLLOW_UP`、`5=CLARIFY_REQUIRED`、`6=SENSITIVE_RESTRICTED`、`7=OUT_OF_SCOPE`、`8=SQL_QUERY`、`9=HYBRID_QUERY`。
- [x] 2.8 固定低置信度决策：本地模型 `< 0.78` 时进入 LLM fallback；fallback `< 0.70`、需要澄清或不可用时返回 `CLARIFY`，不得默认走 `RAG`。

## 3. 检索、重排与生成
- [x] 3.1 实现当前 `ACTIVE` 版本读取和可访问知识库过滤。
- [x] 3.2 实现 `QueryAnalysis`：独立判断 `need_rewrite`、`need_variants`、`question_category`、`prefer_table` 和原因标签。
- [x] 3.3 实现 `RetrievalPlan`：包含 run_retrieval、dense_top_k、sparse_top_k、rrf_k、rerank_top_n、min_context_score、context_top_n、max_context_chars、max_single_context_chars、need_variants、prefer_table、reason。
- [x] 3.4 实现保守查询变体生成：仅当 `QueryAnalysis.need_variants=true` 时启用，额外最多 2 条，总 query 数最多 3 条，必须包含原始 query 或 rewritten_query 本身，默认不使用 LLM。
- [x] 3.5 实现查询变体语义边界校验：禁止新增原问题没有的主体、产品、时间、客户范围或业务动作；不确定时丢弃该变体。
- [x] 3.6 实现 Milvus Hybrid Search（dense + sparse）和权限 filter 表达式构建，确保每条 query variant 都应用相同租户、知识库、`ACTIVE` 版本、`document_version_id` 和权限过滤。
- [x] 3.7 实现 RRF（Reciprocal Rank Fusion，k=60）融合排序，合并不同 query variant、dense、sparse 的候选并记录命中来源。
- [x] 3.8 接入本地 `models/bge-reranker-large` CrossEncoder 重排，生产默认启用，支持降级关闭。
- [x] 3.9 实现上下文候选过滤：低分过滤、权限再校验、`document_version_id` 再校验、`chunk_id` 去重。
- [x] 3.10 实现上下文治理组装：同文档相邻片段合并、`parent_content` 优先、表格 chunk 优先、按 `RetrievalPlan` 控制上下文数量和长度。
- [x] 3.11 实现 FAQ 上下文策略：高置信 FAQ 直接返回；中置信 FAQ Top 1-2 作为标准口径；低置信 FAQ 不得压过正文依据。
- [x] 3.12 实现无上下文、低质量上下文、冲突上下文的拒答或澄清策略，不得调用 LLM 编造答案。
- [x] 3.13 实现 Prompt 组装、LLM 回答生成和来源引用注入，Prompt 中必须使用结构化来源块。

## 4. 会话、多轮追问与审计
- [x] 4.1 实现 Redis 会话存储：创建 session、保存最近 3 轮历史、24h 过期、Redis 不可用时降级单轮。
- [x] 4.2 实现追问改写：基于最近 3 轮历史 + 上一轮来源 -> LLM 改写完整独立问题。
- [x] 4.3 确保追问改写后重新执行权限过滤、active_version 读取、检索、RRF、重排和生成，不得直接复用上一轮 chunk。
- [x] 4.4 实现问答 trace（`rag_trace` 表）：记录 trace_id、query、rewritten_query、query_analysis、retrieval_plan、query_variants、sources、retrieval_json、answer、confidence、refusal_reason、elapsed_ms。
- [x] 4.5 在 `retrieval_json` 中记录 Milvus filter、RRF 候选、rerank 候选、context_selected、context_rejected 和各阶段耗时。
- [x] 4.6 实现操作审计（`kb_audit_log` 表）：记录激活/回滚/权限变更等关键操作。
- [x] 4.7 实现检索调试接口 `POST /api/v1/chat/retrieval-debug`，只执行意图、分析、改写、检索、重排和上下文选择，不调用 LLM。

## 5. 验证
- [x] 5.1 添加 10 类意图识别测试用例。
- [x] 5.1.1 添加 FAQ 边界测试：FAQ 高匹配走 `FAQ_DIRECT`，正文综合类问题走 `RAG`。
- [x] 5.1.2 添加本地模型标签映射测试，确保 label id 与 10 类意图一一对应。
- [x] 5.2 添加权限过滤召回测试（无权限用户命中 0 chunk）。
- [x] 5.2.1 添加 `ACTIVE` 版本快照过滤测试，确认 Milvus filter 使用 `kb_version_document_snapshot.document_version_id`。
- [x] 5.3 添加多轮追问改写和重新召回测试（改写后复用历史不越权、应答基于本轮 sources）。
- [x] 5.4 验证 `SQL_QUERY` 和 `HYBRID_QUERY` 只识别不执行。
- [x] 5.4.1 验证 `SQL_QUERY` 和 `HYBRID_QUERY` 返回可解释拒答并写入 `rag_trace.refusal_reason`。
- [x] 5.5 验证 RRF 融合 + CrossEncoder 重排端到端链路。
- [x] 5.5.1 验证查询变体额外最多 2 条、总数最多 3 条、包含原始/改写 query、不会扩大主体/产品/时间/客户范围。
- [x] 5.5.2 验证不同 query variant 的 dense/sparse 候选统一进入 RRF，并在 trace 中记录命中变体。
- [x] 5.6 验证低置信度/无上下文拒答和拒绝原因返回。
- [x] 5.6.1 验证低置信度本地模型 + 低置信度 LLM fallback 时返回 `CLARIFY`，不得默认进入 `RAG`。
- [x] 5.6.2 验证上下文治理：低分候选被拒绝、无上下文不调用 LLM、`parent_content` 优先、表格问题优先 table chunk。
- [x] 5.6.3 验证 `retrieval-debug` 返回 query_analysis、retrieval_plan、query_variants、filter、rerank_candidates、context_selected、context_rejected。
- [x] 5.7 验证 WebSocket 事件协议各 type 正确收发。
