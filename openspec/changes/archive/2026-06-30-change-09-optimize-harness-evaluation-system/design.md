## Context

当前系统里已经有三段相关能力：`change-05` 负责文档入库，`change-06` 负责线上 RAG 问答，`change-07` 负责 Harness 回归门禁。问题在于这三段能力的观测面还没有合并：入库质量在 `app/documents/stage_handlers.py`，检索与生成在 `app/rag/service.py` / `app/rag/retrieval.py`，回归门禁在 `app/kb/harness.py`。现在的 Harness 还带有一条局部规则检索路径，和线上 RAG 链路不完全一致，容易出现“门禁通过但线上链路仍退化”的情况。

这次优化的目标，是把 Harness 从“单点回归”升级为“版本管理 + 入库质量 + 检索质量 + 生成质量”的统一评估系统，并且尽量复用现有生产链路，而不是再造一套平行实现。

## Goals / Non-Goals

**Goals:**
- 统一评估对象，覆盖 `active_version` / `baseline_version` / `candidate_version`。
- 让 Harness 评估尽量走与线上一致的检索、RRF、重排和生成路径。
- 把入库质量、检索质量、生成质量和总体结果放进同一份报告里。
- 保持现有门禁和激活前校验可继续工作。

**Non-Goals:**
- 不在这次变更里实现自动触发的全量调度器。
- 不在这次变更里替换人工复核或引入复杂的 LLM Judge 体系作为唯一评分源。
- 不修改知识库业务规则本身，只优化评估体系。

## Decisions

- 采用“单一评估域模型 + 分 stage 结果”的方式，而不是拆成多个互相独立的评估系统。这样可以继续复用现有 `kb_harness_run` 作为聚合入口，同时保留 stage 级明细。
- Harness 的检索与生成应优先复用 `app.rag.service` / `app.rag.retrieval` 的生产逻辑，而不是继续依赖 `app/kb/harness.py` 里的局部规则检索。这样可以减少线上和评估之间的偏差。
- 入库质量评估继续依赖索引流水线里的结果，但在 Harness 视角下要把它纳入同一条版本评估链路里，作为候选版本是否可用的重要输入。
- 报告存储继续以 `kb_harness_run` 为中心，扩展 JSON 型 stage 明细，而不是一开始就拆成多张明细表。原因是当前系统已经有 run 级聚合和 case 级 JSON 结构，延续这个模型改动面更小。

**Alternatives considered:**
- 继续保留局部规则检索作为评估主路径。这个方案实现简单，但会和线上链路分叉，评估结果不够可信。
- 新建一套独立的评估服务和报告表。这个方案查询能力更强，但会放大 schema 和接口改造面，短期收益不高。

## Risks / Trade-offs

- [评估成本上升] → 采用分层运行模式，默认先跑 smoke，再按需跑完整 eval set。
- [评估结果与线上结果仍有漂移] → 评估链路尽量复用生产检索与生成实现，并在报告里保留原始候选与上下文明细。
- [stage 明细变多导致报告膨胀] → 只保留必要的 stage 级指标和 case 级摘要，重型原始数据继续放在可追溯字段里。
- [入库与问答链路耦合加深] → 以版本快照和只读评估方式串联，不把 Harness 变成线上写路径的一部分。

## Migration Plan

1. 先扩展评估报告结构，补齐 stage 级明细和版本对照字段，保证老报告仍可读取。
2. 再把 Harness 的检索/生成执行路径切到生产 RAG 逻辑，先做对比验证，再正式替换局部规则路径。
3. 最后把入库质量结果和版本激活前校验统一接到新的评估结果上，保持旧接口兼容。

## Open Questions

- 是否需要在第一版就引入可插拔的 LLM Judge，还是继续以规则评分为主。
- `kb_harness_run` 现有 JSON 字段是否足够承载 stage 明细，还是需要新增结构化子表。
- 报告页是否要按 `ingestion`、`retrieval`、`generation` 三个视图拆分展示。
