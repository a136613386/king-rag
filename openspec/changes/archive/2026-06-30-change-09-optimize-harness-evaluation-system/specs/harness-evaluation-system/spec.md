## ADDED Requirements

### Requirement: End-to-End Evaluation Coverage
系统 SHALL 将 Harness 评估覆盖到 `ingestion`、`retrieval`、`generation` 和 `overall` 四个阶段，并允许一次运行输出全部阶段结果。

#### Scenario: 运行全链路评估
- **WHEN** 管理员对候选版本发起 Harness 评估
- **THEN** 系统 SHALL 记录每个阶段的输入版本、评估结果、失败原因和 case 级明细

### Requirement: Version Scoped Evaluation
系统 SHALL 在 Harness 中显式区分 `active_version`、`baseline_version` 和 `candidate_version`，并确保 `baseline_version` 代表当前线上版本，`candidate_version` 代表待评估版本。

#### Scenario: baseline 绑定线上版本
- **WHEN** 系统启动一次版本评估
- **THEN** 系统 SHALL 自动将当前 `active_version` 作为 `baseline_version`

#### Scenario: candidate 绑定待评估版本
- **WHEN** 管理员指定候选版本
- **THEN** 系统 SHALL 只评估该候选版本对应的 `document_version` 快照，不得混入其他版本

### Requirement: Ingestion Quality Evaluation
系统 SHALL 对文档入库质量进行评估，至少覆盖解析成功率、空 chunk、重复 chunk、低质量 chunk、FAQ 冲突和权限信息完整性。

#### Scenario: 入库质量阻断
- **WHEN** 某个 `document_version` 的入库结果存在空 chunk、关键 FAQ 冲突或明显质量退化
- **THEN** 系统 SHALL 将该版本标记为不可进入后续评估或激活流程，并记录阻断原因

#### Scenario: 入库质量回放
- **WHEN** 管理员查看某次入库评估结果
- **THEN** 系统 SHALL 返回解析、切块、重复、FAQ 和权限相关的质量指标

### Requirement: Retrieval Quality Evaluation
系统 SHALL 使用评估用例中的 `expected_sources` 和 `permission_context` 计算 `Recall@K`、`MRR`、`Source Hit` 和 `Permission Leakage`，并记录 baseline 与 candidate 的差异。

#### Scenario: 检索命中评估
- **WHEN** 系统对某个评估 case 执行检索
- **THEN** 系统 SHALL 输出命中来源、`Recall@K`、`MRR` 和 `Source Hit`

#### Scenario: 权限泄露检测
- **WHEN** 候选版本召回到越权 chunk
- **THEN** 系统 SHALL 记录 `Permission Leakage`，并在泄露大于 0 时阻断评估结论通过

### Requirement: Generation Quality Evaluation
系统 SHALL 基于 `expected_answer_points` 计算 `Answer Correctness`，并记录未命中的答案要点和评分依据。

#### Scenario: 生成质量评分
- **WHEN** 候选版本完成回答生成
- **THEN** 系统 SHALL 对答案内容与 `expected_answer_points` 做对齐评分，并写入 case 级结果

#### Scenario: 生成质量退化
- **WHEN** 候选版本遗漏关键答案要点
- **THEN** 系统 SHALL 在报告中标记 `Answer Correctness` 退化并保留未命中的要点

### Requirement: Unified Harness Report
系统 SHALL 将 Harness 结果写入 `kb_harness_run`，并提供按 run、版本和 case 维度查询的报告能力。

#### Scenario: 查看评估报告
- **WHEN** 管理员查询某次 Harness 运行
- **THEN** 系统 SHALL 返回总体指标、stage 指标、case 级明细、失败原因和版本对照信息

#### Scenario: 列出历史运行
- **WHEN** 管理员查看某个知识库的 Harness 历史
- **THEN** 系统 SHALL 按时间倒序返回历史运行记录
