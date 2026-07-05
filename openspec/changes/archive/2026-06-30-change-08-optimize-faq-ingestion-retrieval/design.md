## Context

当前系统已具备知识库管理、文档上传、索引入库、质量门禁、Milvus Hybrid Search、RRF、CrossEncoder 重排和 RAG 问答能力。FAQ 目前主要依赖索引阶段从文档章节标题中自动识别，缺少知识库级和上传级的显式业务声明，也没有完整的 FAQ pair 元数据、表格型问答对导入和前端配置流程。

本 change 的目标是让用户在创建知识库或上传文档时就能区分 FAQ/问答对数据，并让后端用更确定的策略完成解析、质量检查、索引和检索。

## Goals / Non-Goals

**Goals:**
- 支持知识库级 `kb_type`：`DOCUMENT`、`FAQ`、`MIXED`。
- 支持文档级 `content_type` 和版本级 `parse_profile`：`NORMAL_DOCUMENT`、`FAQ_DOCUMENT`、`TABLE_QA`、`RESUME_DOCUMENT`、`AUTO`。
- 支持 Word/PDF/Markdown FAQ 章节抽取和 Excel/CSV 表格型问答对抽取。
- 支持 FAQ 专用质量门禁和质量报告展示。
- 支持 FAQ 专用索引元数据写入 MySQL 和 Milvus。
- 支持 FAQ 优先检索、高置信直出、中置信作为上下文、低置信不压过正文。
- 支持前端创建知识库、上传文档和索引结果页面展示 FAQ 类型与质量结果。

**Non-Goals:**
- 不实现独立 FAQ 在线编辑器。
- 不实现 FAQ 人工审核流转工作台。
- 不新增 Java 端。
- 不改变普通 `DOCUMENT` 知识库的默认入库和检索行为。
- 不在问答阶段执行 OCR；OCR 仍属于索引阶段。

## Decisions

1. **显式类型优先，AUTO 兜底**
   - 创建知识库时增加 `kb_type`，上传文档时增加 `content_type`。
   - 当用户选择明确类型时，索引阶段必须尊重该类型；只有 `AUTO` 才使用启发式识别。
   - 理由：企业数据入库需要可控，不能完全依赖模型或标题猜测。

2. **FAQ pair 作为特殊 chunk，而不是第一阶段新增独立 FAQ 管理表**
   - 有效 FAQ pair 写入 `kb_chunk_manifest`，`chunk_type=FAQ`，并在 manifest/Milvus 元数据中保存 question/answer/category/tags/confidence。
   - 理由：复用现有版本、快照、权限、Milvus 分区、trace 和回滚链路，避免第一阶段引入双写和独立发布流程。
   - 备选方案：新增 `kb_faq_pair` 表。暂不采用，除非后续需要在线编辑、审核和单条 FAQ 生命周期管理。

3. **表格型问答对采用列映射解析**
   - Excel/CSV 的默认表头支持：`question`、`问题`、`标准问题`、`answer`、`答案`、`标准答案`、`category`、`分类`、`tags`、`标签`、`source`。
   - 缺少 question 或 answer 时，该行进入质量问题，不生成可直出 FAQ chunk。

4. **FAQ 质量门禁继承现有 `kb_quality_gate_result`**
   - 在现有字段基础上补充 FAQ 专项指标；若字段不足，优先扩展 JSON 详情字段，必要时增加显式字段。
   - 关键冲突阻断 `STAGED`；非关键问题进入 WARN 或 PENDING。

5. **检索策略按知识库类型分流**
   - `FAQ` 知识库：FAQ 精确/语义匹配优先，高置信单条可直出。
   - `MIXED` 知识库：FAQ 与正文联合检索，FAQ 只能作为标准口径之一。
   - `DOCUMENT` 知识库：维持当前正文优先策略，仅当文档中存在高质量 FAQ chunk 时参与辅助。

6. **高置信 FAQ 直出必须满足多条件**
   - `chunk_type=FAQ`。
   - FAQ 分数达到阈值。
   - 单条答案足以覆盖问题。
   - 当前问题不要求综合、对比、引用正文、解释条款。
   - 权限、租户、active version 和 document_version_id 二次校验通过。

## Risks / Trade-offs

- FAQ 解析误判 → 用户显式类型优先，AUTO 结果必须记录原因，并在前端展示抽取统计。
- FAQ 答案与正文冲突 → 质量门禁检测金额、日期、风险等级、允许/禁止类结论冲突，关键冲突阻断发布。
- FAQ 直出误答 → 高置信直出必须满足单条可覆盖问题；综合类问题强制走 RAG。
- 元数据膨胀 → FAQ 专用字段只写必要信息，长文本仍以 chunk_text/source_locator 为主。
- 兼容已有数据 → 新字段提供默认值，历史知识库按 `DOCUMENT` 处理，历史文档按 `AUTO` 或 `NORMAL_DOCUMENT` 处理。

## Migration Plan

1. 新增数据库迁移 SQL，给 `kb_knowledge_base` 增加 `kb_type`，给 `kb_document` 增加 `content_type`，给 `kb_document_version` 增加 `parse_profile` 和 FAQ 统计字段。
2. 历史知识库默认 `kb_type='DOCUMENT'`，历史文档默认 `content_type='AUTO'`，历史文档版本默认 `parse_profile='AUTO'`。
3. 更新后端 schema、接口和前端表单，保持旧请求不传字段时兼容。
4. 更新索引 worker，只有新上传/重新索引的文档会生成 FAQ 专用元数据。
5. 如需回滚，保留字段但停止写入 FAQ 专用元数据，检索链路退回当前普通 chunk 策略。

## Open Questions

- 第一阶段是否需要支持用户在上传 Excel/CSV 时手动选择列映射，还是只支持默认表头自动映射。
- 是否需要给 FAQ 知识库设置单独的默认直出阈值配置，还是先使用代码常量。
- 是否需要在前端提供 FAQ 抽取预览，还是只展示统计和质量结果。
