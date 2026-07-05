## Why

PRD-index-upload 明确要求"新版本激活前必须通过 Harness 回归测试"。当前索引 pipeline（change-05）产出 STAGED 版本后缺少质量门禁，无法自动验证 Recall@K、MRR、Source Hit、Answer Correctness 和权限泄露。该 change 建立完整的 Harness 回归测试体系，确保只有通过门禁的版本才能激活上线。

## What Changes

- 新增 Harness eval set 管理（case 级 JSON，含 query/expected_sources/expected_answer_points/permission_context/severity）。
- 新增 Harness 执行引擎：对候选版本运行 eval set，输出检索和问答指标。
- 新增绝对门禁 + 相对回归门禁（baseline vs candidate 指标 delta 对比）。
- 新增三种门禁策略：`financial_strict`、`standard`、`smoke`。
- 新增权限泄露检测（Permission Leakage = 0 为 P0 硬性门禁）。
- 新增 Harness 报告生成与存储（`kb_harness_run` 表）。
- 新增激活前置校验：Harness 未通过时拒绝激活。

## Capabilities

### New Capabilities
- `harness-regression-gate`: 覆盖 eval set 管理、Harness 执行、绝对/相对门禁、权限泄露检测、报告存储和激活前置校验。

### Modified Capabilities

## Impact

- 依赖认证、知识库版本管理、索引 pipeline（change-03/05/06）。
- 影响后端 Harness 模块、`kb_harness_run` 表、版本激活接口前置校验。
- 激活流程 MUST 在 Harness 通过后才允许执行。
