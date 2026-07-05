# Harness Evaluation System

## 目标

Harness 评估系统用于在知识库版本激活前统一检查 `ingestion`、`retrieval`、`generation` 和 `overall` 四个阶段，避免候选版本只通过局部回归检查，却在线上 RAG 链路中出现召回、回答或权限退化。

## 版本范围

一次 Harness 运行会写入 `version_context`：

- `active_version`：运行时知识库当前线上版本。
- `baseline_version`：默认绑定 `active_version`，也可以在请求中显式指定。
- `candidate_version`：默认使用下一版知识库版本号，也可以在请求中显式指定。
- `baseline_document_version_ids`：baseline 快照中的文档版本集合。
- `candidate_document_version_ids`：candidate 快照或当前 `STAGED` 文档版本集合。

评估时 baseline 和 candidate 使用各自的文档版本集合，不混入其他版本。

## 报告结构

`kb_harness_run` 继续作为统一报告入口。结构化指标优先写入已有 JSON 字段，避免新增明细表带来迁移成本：

- `metrics_json.version_context`：版本对照信息。
- `metrics_json.stage_results.ingestion`：入库质量、FAQ 冲突、权限元数据完整性和阻断原因。
- `metrics_json.stage_results.retrieval`：`Recall@K`、`MRR@K`、`Source Hit` 和权限泄露数量。
- `metrics_json.stage_results.generation`：`Answer Correctness` 和回答质量状态。
- `metrics_json.stage_results.overall`：总状态、用例数量、通过数量和失败原因。
- `case_results_json`：case 级 baseline/candidate 指标、生成答案、trace、泄露 chunk 明细。

旧报告如果没有 `stage_results` 或 `version_context`，API 会返回空对象，保证历史数据可读取。

## 执行链路

Harness 检索优先调用 `app.rag.retrieval.retrieve_candidates`，并复用 `RetrievalCandidate`、`rrf_fuse`、`rerank_candidates`、`build_context` 和 `generate_answer`。在本地测试或 Milvus 不可用时，系统会从 `kb_chunk_manifest` 构造兼容的 `RetrievalCandidate` 作为 fallback，然后继续进入同一套 RAG context、rerank 和 generation 逻辑。

这种方式保留了 candidate 版本快照隔离，同时让评估链路尽量贴近线上问答链路。

## 入库质量门禁

Harness 会汇总 `kb_quality_gate_result` 和 `kb_document_version` 状态：

- `BLOCK` 或 `INDEX_FAILED` 会让本次 Harness 直接进入 `FAILED_ABSOLUTE`，并写入 `ingestion_quality_blocked`。
- `WARN` 会记录在 `stage_results.ingestion.warnings`，供报告页和人工复核使用。
- 空 chunk、重复 chunk、低质量 chunk、FAQ 空答案、FAQ 重复、FAQ 正文冲突和权限 scope 缺失都会进入报告。

如果入库质量被阻断，系统不会继续运行 retrieval/generation case，`overall.evaluated_case_count` 为 `0`。

## API 与前端

`HarnessRunOut` 新增：

- `stage_results`
- `version_context`

前端 `HarnessReport.vue` 会展示版本对照、阶段结果和 case 明细。详细 trace 仍保存在返回 JSON 中，便于后续扩展详情页或导出报告。

## 使用示例

```http
POST /api/v1/kb/{kb_id}/harness-runs
```

```json
{
  "candidate_version": "v2",
  "baseline_version": "v1",
  "gate_policy": "smoke",
  "top_k": 5,
  "seed_smoke_if_empty": false
}
```

当返回 `status` 为 `PASSED` 时，候选版本可以进入激活判断；当返回 `FAILED_ABSOLUTE`、`FAILED_REGRESSION` 或 `BLOCKED_PERMISSION_LEAK` 时，激活流程会拒绝最新候选版本的发布。
