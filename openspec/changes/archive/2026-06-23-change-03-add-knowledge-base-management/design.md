## Context

PRD 要求“上传不等于上线”，线上问答必须使用当前激活版本，召回率不好时需要支持回退。因此知识库版本管理必须先于索引和问答落地。

## Goals / Non-Goals

**Goals:**
- 支持知识库创建、查询、更新和停用。
- 支持文档和文档版本元数据管理。
- 支持知识库当前激活版本指针。
- 支持索引完成后的版本激活和历史版本回退。
- 支持前端查看知识库、文档和版本状态。

**Non-Goals:**
- 不处理文件上传和解析。
- 不写入 Milvus 向量。
- 不执行 OCR、Embedding 或问答召回。
- 不实现复杂审批流。

## Decisions

- MySQL 是知识库、文档、版本和激活指针的权威存储。
- `kb_document_version` 保存单文档版本状态，6 种：INDEXING / STAGED / ACTIVE / INDEX_FAILED / ARCHIVED / CANCELLED。
- 去掉原始 10 状态中的 `DRAFT`（上传即进入 INDEXING）、`EVALUATING` / `PASSED` / `FAILED`（Harness 结果由 `kb_harness_run` 独立管理）。
- `ACTIVE` 是管理便利标记——激活时对 `kb_version_document_snapshot` 中的 `document_version` 显式设置，方便前端查询"哪些版本是线上的"。但**检索权威始终是 Milvus filter `kb_version == active_version`**，不依赖 `document_version.status`。
- Harness 回归测试结果由独立的 `kb_harness_run` 表承载。版本激活条件为 `document_version.status = STAGED AND latest_harness_run.status = PASSED`。
- 激活操作：生成新 `kb_version` + 快照 → 切换 `active_version` 指针 → 新快照中的标 ACTIVE → 旧快照中独有的标 ARCHIVED。
- 回退通过切换 `active_version` 实现，不删除旧版本对应的 Milvus 数据。

## Risks / Trade-offs

- 版本模型设计过粗会影响后续回退 → 第一阶段明确知识库级 `active_version`，后续可扩展到更细粒度。
- 历史版本保留会占用 Milvus 空间 → 首期保留用于回退，后续再做归档清理策略。
- 前端状态过多可能增加理解成本 → 页面只展示业务必要状态和可执行动作。
