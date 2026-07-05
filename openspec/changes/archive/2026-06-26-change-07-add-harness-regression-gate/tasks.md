## 1. 数据模型与 Eval Set

- [x] 1.1 创建 `kb_harness_run` 表，支持 baseline/candidate 版本、指标字段、退化 case 明细和权限泄露计数。
- [x] 1.2 实现 eval set 存储和管理接口，支持 case 级 CRUD，并支持按 `kb_id` / `severity` 分组查询。
- [x] 1.3 准备金融核心 smoke eval set，至少 10 个 case，覆盖制度、合规、产品、风控四种业务域。

## 2. Harness 执行引擎

- [x] 2.1 实现 Harness runner：遍历 eval set，对每个 case 执行检索，计算 Recall@K、MRR、Source Hit。
- [x] 2.2 实现 Answer Correctness 评分，第一阶段采用规则打分，锚定 `expected_answer_points` 中的关键词和事实点。
- [x] 2.3 实现权限泄露检测：对每个 case 使用不同权限上下文检索，验证无越权 chunk 召回。
- [x] 2.4 实现相对回归对比：同时运行 baseline 和 candidate，计算 delta 指标。

## 3. 门禁策略

- [x] 3.1 实现三种门禁策略配置文件：`financial_strict`、`standard`、`smoke`，门禁阈值可配置。
- [x] 3.2 实现绝对门禁判定：候选版本指标 vs 门禁阈值。
- [x] 3.3 实现相对回归门禁判定：Recall Delta、MRR Delta、Source Hit Delta、Answer Correctness Delta、Critical Regression Count、Lost Source Count、Permission Regression Count。
- [x] 3.4 实现门禁结论汇总：`PASSED`、`FAILED_ABSOLUTE`、`FAILED_REGRESSION`、`BLOCKED_PERMISSION_LEAK`。

## 4. 激活前置校验

- [x] 4.1 在版本激活接口中集成 Harness 前置校验：校验最近一次 Harness 状态为 `PASSED`。
- [x] 4.2 实现人工豁免记录入口：仅允许非 critical regression 和非权限泄露场景豁免，必须填写原因。
- [x] 4.3 实现 Harness 报告查询接口和前端 Harness 报告展示页。

## 5. 验证

- [x] 5.1 添加 Harness 执行测试：smoke eval set 全部通过时状态为 `PASSED`。
- [x] 5.2 添加绝对门禁失败测试：Recall 低于门禁时状态为 `FAILED_ABSOLUTE`。
- [x] 5.3 添加相对回归阻断测试：candidate 比 baseline 退化时状态为 `FAILED_REGRESSION`。
- [x] 5.4 添加权限泄露阻断测试：Permission Leakage > 0 时状态为 `BLOCKED_PERMISSION_LEAK`。
- [x] 5.5 添加激活前置校验测试：Harness 未通过时激活拒绝。
