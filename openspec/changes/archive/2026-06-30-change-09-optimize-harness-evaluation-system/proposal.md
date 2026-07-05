## Why

当前 Harness 主要解决的是“候选版本能不能过门禁”，但它还没有把文档入库、检索召回、回答生成和版本回归放进同一套评估体系里。随着知识库版本管理和 RAG 问答链路逐步稳定，现在需要把 Harness 从单点回归检查升级为端到端评估体系。

## What Changes

- 新增统一的 Harness 评估能力，覆盖文档入库质量、检索质量、生成质量和端到端版本对比。
- 新增版本感知的评估上下文，明确 `active_version`、`baseline_version`、`candidate_version` 和 `document_version` 的对应关系。
- 新增入库质量评估结果归档，能够识别解析失败、空 chunk、重复 chunk、低质量 chunk 和 FAQ 冲突。
- 新增检索与生成分层指标，统一输出 `Recall@K`、`MRR`、`Source Hit`、`Answer Correctness` 及其版本差异。
- 新增评估报告聚合与钻取能力，支持按版本、场景、严重级别查看 case 级明细和失败原因。
- 保持现有激活前校验兼容，但让其依赖更完整的 Harness 结果。

## Capabilities

### New Capabilities
- `harness-evaluation-system`: 覆盖评估用例、版本对比、入库质量、检索质量、生成质量、报告存储和端到端门禁。

### Modified Capabilities

## Impact

- 影响 `app/kb/harness.py`、`app/documents/stage_handlers.py`、`app/rag/service.py`、`app/rag/retrieval.py` 的评估路径。
- 影响 `app/kb/models.py`、`app/kb/schemas.py`、`app/api/v1/kb.py` 的报告与用例数据结构。
- 影响知识库版本激活前校验和 Harness 报告查询展示。
- 可能需要补充评估报告中的 stage 级明细与版本对照信息。
