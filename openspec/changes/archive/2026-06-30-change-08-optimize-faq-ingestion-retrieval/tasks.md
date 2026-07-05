## 1. 数据模型与初始化 SQL
- [x] 1.1 新增数据库初始化/迁移 SQL，扩展 `kb_knowledge_base.kb_type`，默认 `DOCUMENT`。
- [x] 1.2 扩展 `kb_document.content_type`，默认 `AUTO`。
- [x] 1.3 扩展 `kb_document_version.parse_profile`、FAQ 抽取数量、有效 FAQ 数量、FAQ 质量摘要字段。
- [x] 1.4 如现有 manifest 字段不足，扩展 `kb_chunk_manifest` 的 FAQ 元数据字段或统一写入 `source_locator_json`。
- [x] 1.5 更新 SQLAlchemy models、Pydantic schemas 和数据库 README。

## 2. 知识库与上传接口
- [x] 2.1 更新知识库创建/编辑接口，支持 `kb_type=DOCUMENT/FAQ/MIXED`。
- [x] 2.2 更新知识库列表和详情接口，返回 `kb_type`。
- [x] 2.3 更新文档上传接口，支持 `content_type=NORMAL_DOCUMENT/FAQ_DOCUMENT/TABLE_QA/RESUME_DOCUMENT/AUTO`。
- [x] 2.4 上传时根据知识库 `kb_type` 设置默认文档内容类型，用户显式选择优先。
- [x] 2.5 增加非法组合校验，例如 `FAQ` 知识库默认不允许普通正文策略覆盖 FAQ 策略，除非选择 `MIXED`。

## 3. FAQ 解析与抽取
- [x] 3.1 实现 FAQ 文档解析策略：从 Word/PDF/Markdown 的 FAQ/常见问题/Q&A/问答章节抽取 question/answer pair。
- [x] 3.2 实现 `TABLE_QA` 解析策略：从 Excel/CSV 表头映射 question、answer、category、tags、source。
- [x] 3.3 实现 `AUTO` 策略识别：根据章节标题、表头和内容模式推断 `FAQ_DOCUMENT`、`TABLE_QA` 或 `NORMAL_DOCUMENT`。
- [x] 3.4 生成 FAQ chunk 时固定 `chunk_type=FAQ`，`chunk_text` 使用 question + answer 的稳定格式。
- [x] 3.5 为 FAQ chunk 写入 `faq_question`、`faq_answer`、`faq_category`、`faq_tags`、`faq_confidence` 和 source locator。

## 4. FAQ 质量门禁
- [x] 4.1 实现 FAQ 空问题、空答案、答案过短检查。
- [x] 4.2 实现 FAQ 重复问题和相似重复问题检查。
- [x] 4.3 实现 FAQ 与正文冲突检查，覆盖金额、日期、风险等级、允许/禁止类结论。
- [x] 4.4 将 FAQ 质量指标写入 `kb_quality_gate_result.issue_summary_json`，并同步关键统计到文档版本。
- [x] 4.5 关键冲突或空值问题阻断文档版本进入 `STAGED`；轻微问题进入 WARN/PENDING。

## 5. Milvus 与索引入库
- [x] 5.1 更新 Milvus entity payload，确保 FAQ chunk 写入 FAQ 元数据和权限元数据。
- [x] 5.2 更新 chunk manifest 写入逻辑，确保 FAQ chunk 可由 active version 快照回溯。
- [x] 5.3 更新索引任务输出 summary，展示 parse_profile、faq_pair_count、valid_faq_pair_count 和质量结果。
- [x] 5.4 保持普通 `DOCUMENT` 文档索引链路兼容，不改变原 parent-child 默认策略。

## 6. FAQ 检索与问答
- [x] 6.1 更新检索计划，根据 `kb_type`、`content_type`、intent 和 `QueryAnalysis` 决定 FAQ 优先或 FAQ+正文联合检索。
- [x] 6.2 实现 FAQ 精确匹配与语义匹配组合策略，保留 RRF 和 CrossEncoder 重排。
- [x] 6.3 高置信 FAQ 单条命中且可覆盖问题时直接返回，不调用 LLM。
- [x] 6.4 中置信 FAQ 最多 Top 1-2 作为标准口径上下文，继续检索正文并统一重排。
- [x] 6.5 低置信 FAQ 不得压过正文依据；综合、对比、解释、引用正文类问题不得 FAQ 直出。
- [x] 6.6 `retrieval_json` 中记录 FAQ 命中方式、FAQ 分数、直出/非直出原因。

## 7. 前端页面
- [x] 7.1 知识库创建/编辑页增加 `kb_type` 选择和展示。
- [x] 7.2 文档上传页增加 `content_type` 选择，并根据知识库类型给出默认值。
- [x] 7.3 文档版本/任务状态页展示 parse_profile、FAQ 抽取数量、有效 FAQ 数量和质量门禁结果。
- [x] 7.4 问答来源展示 FAQ 来源时显示 question、answer 摘要、分类和命中类型。

## 8. 验证
- [x] 8.1 添加知识库 `kb_type` 创建、编辑、列表、详情接口测试。
- [x] 8.2 添加上传 `content_type` 参数和默认策略测试。
- [x] 8.3 添加 FAQ 文档抽取测试，覆盖 Word/PDF/Markdown FAQ 章节。
- [x] 8.4 添加 Excel/CSV 表格型问答对抽取测试。
- [x] 8.5 添加 FAQ 质量门禁测试，覆盖空值、重复、相似重复和正文冲突。
- [x] 8.6 添加 Milvus payload 和 manifest FAQ 元数据测试。
- [x] 8.7 添加 FAQ 高置信直出、中置信上下文、低置信不压过正文的问答测试。
- [x] 8.8 添加前端 typecheck，并手动验证创建知识库、上传 FAQ 文档、问答命中来源展示。
