## Context

PRD-index-upload §7.12 和 §12 定义了完整的 Harness 回归测试体系。金融场景下，候选版本即使绝对分数达标，也不能明显低于当前线上版本。因此 Harness 需要同时评估绝对门禁和相对回归门禁。

## Goals / Non-Goals

**Goals:**
- 支持 eval set 管理（按知识库、模块、权限分组）。
- 支持对候选版本运行 Harness，输出 Recall@K、MRR、Source Hit、Answer Correctness。
- 支持绝对门禁（financial_strict / standard / smoke 三档）和相对回归门禁（baseline vs candidate delta）。
- 支持权限泄露检测（Permission Leakage = 0 为 P0 硬性阻断）。
- 支持 Harness 报告存储和查询。
- 支持激活接口前置校验 Harness 结果。

**Non-Goals:**
- 不实现 Harness 自动触发（第一阶段手动 API 触发）。
- 不实现 eval set 自动生成。
- 不替代人工抽检和 LLM Judge 评估（Answer Correctness 采用规则+LLM+人工混合评估，第一阶段先做规则打分 + smoke gate）。

## Decisions

- Harness 走独立内部评估路径，**不走用户问答接口**。评估请求使用 eval case 预设的 `permission_context`，检索时使用 `candidate_kb_version` 显式过滤 Milvus，绕过 `active_version` 指针。
- 检索过滤条件的核心差异：
  - **线上问答**：`kb_version == active_version`（从 `kb_knowledge_base` 读取）+ 当前用户真实权限。
  - **Harness baseline**：`kb_version == active_version` + eval case 预设权限上下文。
  - **Harness candidate**：`kb_version == candidate_kb_version` + eval case 预设权限上下文。
- STAGED chunk 的查询隔离：线上问答的 filter 写死 `active_version`，STAGED 版本对应的 `kb_version` 天然不等于 `active_version`，因此线上不可命中。Harness 显式传入 `candidate_kb_version`，可以在隔离环境中检索 STAGED chunk，验证质量后再决定是否激活。
- Harness Case 格式固定为 JSON：`case_id`、`query`、`expected_sources`（document_id + section_path）、`expected_answer_points`、`permission_context`、`severity`（critical/normal）。
- 三种门禁策略：
  - `financial_strict`: Recall@5 >= 0.90, MRR@5 >= 0.80, Source Hit@5 >= 0.95, Answer Correctness >= 0.85, Critical Regression = 0。
  - `standard`: Recall@5 >= 0.85, MRR@5 >= 0.75, Source Hit@5 >= 0.90, Answer Correctness >= 0.80, Critical Regression = 0。
  - `smoke`: Recall@5 >= 0.70, MRR@5 >= 0.60, Source Hit@5 >= 0.75, Answer Correctness >= 0.70（开发自测，允许非 critical regression）。
- 相对回归指标：
  - Recall@5 Delta >= -0.02, MRR@5 Delta >= -0.03, Source Hit Delta >= -0.01, Answer Correctness Delta >= -0.03。
  - Critical Regression Count = 0, Lost Source Count for critical = 0, Permission Regression Count = 0。
- 候选版本必须同时通过绝对门禁和相对回归门禁才能激活。
- 金融核心知识默认不允许人工豁免 Critical Regression 和 Permission Leakage。
- Harness 结果写入 `kb_harness_run` 表，包含 baseline/candidate 完整指标和退化 case 明细。

## Harness 检索链路

```text
POST /api/v1/knowledge-bases/{kb_id}/harness-runs
  → HarnessService.run(kb_id, candidate_kb_version)
    → 读取当前 active_version 作为 baseline_version
    → 遍历 eval set:
      ├─ baseline 检索:
      │   kb_version == active_version + case.permission_context
      │   → Recall@K_baseline / MRR_baseline / Source_Hit_baseline
      ├─ candidate 检索:
      │   kb_version == candidate_kb_version + case.permission_context
      │   → Recall@K_candidate / MRR_candidate / Source_Hit_candidate
      ├─ 权限泄露检测:
      │   用无权限的 permission_context 检索 candidate_kb_version
      │   → Permission Leakage Count（> 0 则阻断）
      ├─ Answer Correctness:
      │   candidate 召回 → LLM 生成 → 规则打分 vs expected_answer_points
      └─ 汇总指标 → 写入 kb_harness_run
```

## Milvus 中不同 kb_version 的隔离

```text
Milvus Collection: king_rag_chunks
├── chunk_1: kb_version = "kb_001" (ACTIVE)    ← 线上可查
├── chunk_2: kb_version = "kb_001" (ACTIVE)    ← 线上可查
├── chunk_3: kb_version = "kb_002" (STAGED)    ← Harness 可查，线上不可
├── chunk_4: kb_version = "kb_002" (STAGED)    ← Harness 可查，线上不可
└── chunk_5: kb_version = "kb_000" (ARCHIVED)  ← 仅审计追溯

Harness 报告：
  baseline_version:  "kb_001"
  candidate_version: "kb_002"
  recall_at_k_delta: candidate_recall - baseline_recall

## Risks / Trade-offs

- eval set 覆盖不足导致低质量版本通过 → 金融核心 case 必须持续扩充，P0 要求 Critical Regression = 0。
- Harness 耗时较长 → 第一阶段手动触发，后续可集成到索引 pipeline 自动触发。
- 相对回归门禁过于严格可能阻止合理优化 → delta 门禁可配置，且允许非 critical case 人工豁免。
