## 1. 评估模型与报告结构
- [x] 1.1 扩展 Harness 评估结果模型，补齐 stage 级指标、版本对照信息和 case 级明细字段。
- [x] 1.2 调整 `kb_harness_run` 的读写逻辑，保证旧报告兼容，新报告可查询。
- [x] 1.3 更新相关 schema 和 API 返回结构，确保前端可以拿到完整评估信息。

## 2. 评估链路对齐

- [x] 2.1 将 Harness 检索路径对齐到 `app.rag.retrieval`，避免继续依赖局部规则检索作为主路径。
- [x] 2.2 将 Harness 回答生成对齐到 `app.rag.service` 的生产链路，保留 debug 与 trace 信息。
- [x] 2.3 补齐 baseline/candidate 版本解析逻辑，确保评估对象与 `active_version` 快照一致。

## 3. 入库质量纳入评估

- [x] 3.1 把 `app.documents.stage_handlers.harness_eval_stage` 的结果汇总进 Harness 报告。
- [x] 3.2 补齐空 chunk、重复 chunk、低质量 chunk、FAQ 冲突和权限完整性的记录与展示。
- [x] 3.3 确保入库质量退化可以阻断后续评估或激活判断。

## 4. 验证与回归
- [x] 4.1 添加端到端 Harness 测试，覆盖入库、检索、生成和版本对比。
- [x] 4.2 添加权限泄露和回归退化测试，验证报告与门禁结果一致。
- [x] 4.3 更新相关文档与示例，确保评估体系的使用方式清晰可查。
