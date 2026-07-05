## ADDED Requirements

### Requirement: Eval Set Management
系统 SHALL 支持管理 Harness 评测用例集，每个 case 包含 query、expected_sources、expected_answer_points、permission_context 和 severity。

#### Scenario: 创建评测用例
- **WHEN** 管理员创建评测用例
- **THEN** 系统 SHALL 保存 case_id、query、expected_sources（document_id + section_path）、expected_answer_points、permission_context 和 severity（critical/normal）

### Requirement: Harness Execution
系统 SHALL 支持对候选 STAGED 版本执行 Harness 回归测试，并输出 Recall@K、MRR、Source Hit 和 Answer Correctness 指标。

#### Scenario: 运行 Harness
- **WHEN** 管理员对候选版本触发 Harness
- **THEN** 系统 SHALL 对每个 case 执行检索、记录实际召回结果，计算并存储所有指标

#### Scenario: Harness 运行中状态
- **WHEN** Harness 正在执行
- **THEN** 系统 SHALL 返回 RUNNING 状态，前端可轮询进度

### Requirement: Absolute Gate
系统 SHALL 根据门禁策略判断候选版本是否达到绝对指标要求。

#### Scenario: financial_strict 通过
- **WHEN** 候选版本各项指标达到 financial_strict 门禁（Recall@5>=0.90, MRR@5>=0.80, Source Hit@5>=0.95, Answer Correctness>=0.85, Critical Regression=0）
- **THEN** 系统 SHALL 标记绝对门禁通过

#### Scenario: 绝对门禁失败
- **WHEN** 候选版本任一指标低于门禁阈值
- **THEN** 系统 SHALL 标记绝对门禁失败，记录失败指标和 case 明细

### Requirement: Relative Regression Gate
系统 SHALL 对比候选版本与 baseline 版本（当前 ACTIVE）的指标差异，阻止退化版本激活。

#### Scenario: 相对回归通过
- **WHEN** 候选版本各项 delta 指标在门禁范围内
- **THEN** 系统 SHALL 标记相对回归门禁通过

#### Scenario: Critical Regression 阻断
- **WHEN** 候选版本出现 critical case 退化（baseline 通过但 candidate 失败）
- **THEN** 系统 SHALL 阻断激活，金融核心知识不允许人工豁免

### Requirement: Permission Leakage Detection
系统 SHALL 在 Harness 中验证候选版本不存在权限泄露，Permission Leakage > 0 时阻断激活。

#### Scenario: 无权限泄露
- **WHEN** Harness 权限泄露检测结果为 0
- **THEN** 系统 SHALL 允许继续激活流程

#### Scenario: 检测到权限泄露
- **WHEN** 候选版本召回了权限范围外的 chunk
- **THEN** 系统 SHALL 阻断激活并记录泄露 case 明细

### Requirement: Harness Report And Activation Gate
系统 SHALL 将 Harness 结果写入 `kb_harness_run` 表，激活接口 MUST 校验最近一次 Harness 是否通过。

#### Scenario: Harness 通过后激活
- **WHEN** 候选版本 Harness 绝对门禁和相对回归门禁均通过
- **THEN** 激活接口 SHALL 允许执行激活

#### Scenario: Harness 未通过拒绝激活
- **WHEN** 候选版本 Harness 未通过
- **THEN** 激活接口 SHALL 拒绝激活并返回 Harness 失败原因
