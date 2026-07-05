## Context

PRD 已确认第一阶段需要知识问答、多轮追问、意图分类、CrossEncoder 重排和权限过滤。当前问答链路必须只基于当前激活版本和用户有权访问的数据回答，不能绕过租户、角色或知识库权限。

## Goals / Non-Goals

**Goals:**
- 支持前端知识问答页面和后端问答接口。
- 支持 10 类意图识别，其中 SQL 和混合查询仅识别不执行。
- 支持当前 `ACTIVE` 版本、租户和权限过滤召回。
- 支持本地 `models/bge-reranker-large` CrossEncoder 重排。
- 支持多轮追问改写和重新检索。
- 支持来源引用、拒答、trace 和审计。

**Non-Goals:**
- 不实现 Java 端。
- 不执行 SQL 查询、NL2SQL 或业务数据库分析。
- 不让 LangChain Agent 接管业务路由、权限和版本决策。
- 不在在线问答链路执行 OCR。

## Decisions

- 问答流程为：认证上下文 → trace 创建 → 获取可访问知识库和 `ACTIVE` 版本 → 意图识别 → `QueryAnalysis` → 多轮改写或澄清 → `RetrievalPlan` → 查询变体 → 权限过滤召回（BM25 + 向量 Hybrid）→ RRF 融合排序 → CrossEncoder 重排 → 上下文候选过滤 → 上下文治理组装 → Prompt 组装 → LLM 生成 → 来源引用和审计 trace。
- 意图类别固定为 10 类：`GREETING`、`HELP`、`FAQ_QUERY`、`KNOWLEDGE_QUERY`、`FOLLOW_UP`、`CLARIFY_REQUIRED`、`SENSITIVE_RESTRICTED`、`OUT_OF_SCOPE`、`SQL_QUERY`、`HYBRID_QUERY`。
- 意图识别采用规则优先、本地 `models/bert_query_classifier`、LLM fallback 的分层策略。
- 本地小模型置信度大于等于 `0.78` 时直接采用，小于阈值时进入 LLM fallback 或澄清。
- FAQ 与正文知识问答边界必须固定：只有命中 FAQ 结构化数据、问法与 FAQ 标准问/相似问高度匹配、且答案可由单条 FAQ 直接覆盖时，才归类为 `FAQ_QUERY` 并路由到 `FAQ_DIRECT`；需要跨段落综合、需要解释条款、需要引用正文证据、或 FAQ 命中不足时，统一归类为 `KNOWLEDGE_QUERY` 并走 `RAG`。
- `SQL_QUERY` 和 `HYBRID_QUERY` 第一阶段只做识别和审计，不执行 SQL、NL2SQL、业务数据库查询或结构化数据分析。路由分别固定为 `FUTURE_SQL`、`FUTURE_HYBRID`，接口返回“当前阶段暂不支持该类查询”的可解释拒答，同时写入 `rag_trace.refusal_reason`。
- 本地 `models/bert_query_classifier` 的标签映射必须由项目常量或配置文件固定，顺序为：`0=GREETING`、`1=HELP`、`2=FAQ_QUERY`、`3=KNOWLEDGE_QUERY`、`4=FOLLOW_UP`、`5=CLARIFY_REQUIRED`、`6=SENSITIVE_RESTRICTED`、`7=OUT_OF_SCOPE`、`8=SQL_QUERY`、`9=HYBRID_QUERY`。禁止依赖模型目录中的隐式顺序或运行时猜测。
- 低置信度策略必须固定：规则命中优先级最高；规则未命中且本地模型置信度 `< 0.78` 时调用 LLM fallback；LLM fallback 置信度 `>= 0.70` 且 `need_clarification=false` 时采用；LLM fallback 置信度 `< 0.70` 或 `need_clarification=true` 时返回 `CLARIFY`；若 LLM fallback 不可用，则返回 `CLARIFY` 而不是默认走 `RAG`。
- 意图识别后必须执行 `QueryAnalysis`，独立判断 `need_rewrite`、`need_variants`、`question_category` 和 `prefer_table`。意图只决定大方向，不得直接决定是否改写或生成变体。`KNOWLEDGE_QUERY` 默认不改写；`FOLLOW_UP` 只有依赖历史且可唯一还原指代对象时才改写。
- 混合检索采用 Milvus 2.5 Hybrid Search（dense + sparse），RRF（Reciprocal Rank Fusion）融合排序后再送入 CrossEncoder 重排。
- 查询变体第一阶段采用保守策略：仅当 `QueryAnalysis.need_variants=true` 时启用，额外最多生成 2 条轻量变体，总 query 数最多 3 条（必须包含原始 query 或 rewritten_query 本身）。变体来源优先使用规则词表，包括金融术语同义词、缩写展开、表达方式轻微改写；默认不使用 LLM 生成查询变体。
- 查询变体不得扩大语义范围，不得新增原问题没有的主体、产品、时间、客户范围或业务动作。无法判断是否扩大语义时，不生成该变体。
- 每条查询变体都必须应用相同的租户、知识库、`ACTIVE` 版本和权限过滤；不得通过变体绕过权限或扩大可检索知识库范围。
- 查询变体检索策略为：对每条 query variant 分别执行 dense 和 sparse 召回，候选统一进入 RRF（k=60）融合去重，再送入 CrossEncoder 重排。RRF 记录必须保留命中的 query variant 信息，便于 trace 排查。
- 检索计划必须显式包含 `run_retrieval`、`dense_top_k`、`sparse_top_k`、`rrf_k`、`rerank_top_n`、`min_context_score`、`context_top_n`、`max_context_chars`、`max_single_context_chars`、`need_variants`、`prefer_table` 和 `reason`，下游检索、上下文和生成只消费计划，不直接散落读取意图判断。
- CrossEncoder 重排第一阶段使用本地 `models/bge-reranker-large`，生产环境默认启用，仅允许调试或故障降级时通过配置关闭。
- 上下文治理必须在 LLM 前执行，不得直接把 top_k 召回结果拼进 Prompt。上下文候选只来自本轮 CrossEncoder 重排后的候选，且必须重新校验租户、知识库、`ACTIVE` 版本对应的 `document_version_id`、角色、部门、用户和可见范围。
- 上下文筛选顺序固定为：低分过滤 → 权限和 `document_version_id` 再校验 → `chunk_id` 去重 → 同文档相邻片段合并 → `parent_content` 优先补全 → 按计划截断总长度和单片段长度 → 生成结构化来源。无有效上下文时必须拒答或澄清，不得调用 LLM 编造答案。
- 上下文数量第一阶段默认 `context_top_n=5`；合规、金额、风险类问题提高到 6；总结、对比、表格、清单类问题提高到 8；`max_context_chars=8000`，`max_single_context_chars=1600`。这些值必须进入 `RetrievalPlan`，后续可通过评测集调优。
- FAQ 上下文策略固定：高置信 FAQ 直接返回标准答案，不调用 LLM；中置信 FAQ 最多取 Top 1-2 作为标准口径进入上下文；低置信 FAQ 不得压过正文依据。合规、金额、风险类问题必须有正文或制度依据，不得仅靠模糊 FAQ 生成最终结论。
- 表格和清单类问题必须设置 `prefer_table=true`，优先选择 `chunk_type=table` 或带表格定位信息的 chunk；FAQ 只允许精确直出，不允许相似分数直出。
- Redis 用于会话上下文存储，默认 24 小时过期，保存最近 3 轮问答历史和命中来源。
- 多轮追问改写最多使用最近 3 轮会话、上一轮命中来源和上一轮知识库 ID 作为语义参考。这些信息只用于改写，不得作为权限豁免依据。上一轮 chunk 不得直接复用为本轮最终回答依据，最终答案必须基于本轮重新检索得到的来源。
- 每次问答请求必须记录 trace（`rag_trace` 表），包含 query、rewritten_query、query_analysis、retrieval_plan、query_variants、sources、retrieval_json、answer、confidence、refusal_reason、elapsed_ms。`retrieval_json` 必须包含 Milvus filter、RRF 候选、rerank 候选、context_selected 和 context_rejected。关键操作（激活/回滚/权限变更）写入 `kb_audit_log`。
- LangChain 可用于 `Document`、loader、Embedding、LLM 和 Milvus 集成，但权限、版本、路由、审计由项目代码控制。

## Risks / Trade-offs

- 意图识别错误会导致路由错误 → 增加规则兜底、置信度阈值和澄清分支。
- 多轮追问可能误用历史上下文 → 改写后必须重新执行权限、版本和召回；限制最多 3 轮历史引用；无法唯一还原指代对象时返回澄清问题。
- CrossEncoder 增加延迟 → 限制候选数量（top_k 后送入重排），并记录耗时用于后续调优。
- LLM 可能编造答案 → 回答必须基于检索上下文，无法命中时拒答或澄清。
- 上下文选择错误会导致答案看似有来源但依据错误 → 在上下文治理层记录 `context_selected` 和 `context_rejected`，并对表格、合规、金额类问题提高上下文门槛。
- RRF 融合参数调优依赖经验值 → 首期固定 k=60，后续根据 eval set 调整。
- 查询变体可能引入噪声 → 首期限制最多 3 条、规则优先、禁止语义扩大，并由 CrossEncoder 做最终相关性压制。
- Redis 不可用时影响多轮追问 → 降级为单轮问答模式，不阻断主链路。
