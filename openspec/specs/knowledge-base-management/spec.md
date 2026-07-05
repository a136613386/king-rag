# knowledge-base-management Specification

## Purpose

定义企业级知识库的基础管理规范，覆盖知识库主数据、文档版本快照、版本激活、版本回退以及前端管理页面的统一行为约束。

## Requirements

### Requirement: Knowledge Base CRUD
系统 SHALL 支持创建、查询、更新和停用知识库，每个知识库必须绑定租户、业务域和可见范围。

#### Scenario: 创建知识库
- **WHEN** 具备 `kb:manage` 权限的管理员创建知识库
- **THEN** 系统 SHALL 记录知识库名称、租户、业务域、描述并返回知识库 ID

#### Scenario: 查询知识库列表
- **WHEN** 已登录用户查询知识库列表
- **THEN** 系统 SHALL 只返回该用户租户内且有权限查看的知识库

#### Scenario: 停用知识库
- **WHEN** 管理员停用知识库
- **THEN** 系统 SHALL 保留知识库数据但标记为 DISABLED，线上问答不得召回该知识库内容

### Requirement: Document And Version Metadata
系统 SHALL 管理文档元数据和文档版本生命周期，`document_version.status` 为 6 种：INDEXING / STAGED / ACTIVE / INDEX_FAILED / ARCHIVED / CANCELLED。`ACTIVE` 是管理便利标记（激活时显式设置，方便快速查询"哪些版本在线上"），检索权威始终走 Milvus filter `kb_version == active_version`。

#### Scenario: 文档版本创建
- **WHEN** 文档上传成功
- **THEN** 系统 SHALL 创建文档版本记录，初始状态为 INDEXING

#### Scenario: 文档版本状态转换
- **WHEN** 索引任务到达不同阶段
- **THEN** 系统 SHALL 更新文档版本状态：INDEXING →（成功）→ STAGED →（激活）→ ACTIVE →（被新版本替代）→ ARCHIVED；失败时 INDEX_FAILED（可重试回 INDEXING）；人工取消 → CANCELLED

### Requirement: Knowledge Base Version Snapshot
系统 SHALL 维护知识库级版本快照（`kb_version`），每次激活生成一份包含所有文档版本引用的快照（`kb_version_document_snapshot`）。

#### Scenario: 生成版本快照
- **WHEN** 管理员激活知识库版本
- **THEN** 系统 SHALL 生成 `kb_version` 记录和对应的 `kb_version_document_snapshot` 记录

#### Scenario: 版本一致性约束
- **WHEN** 线上问答检索时
- **THEN** 系统 SHALL 只使用当前 `active_version` 对应的单一 `kb_version`，不允许跨版本混合检索

### Requirement: Active Version Activation
系统 SHALL 支持将 STAGED + Harness PASSED 的文档版本通过生成新 `kb_version` 快照激活上线。激活时对快照中的 `document_version` 显式标记 ACTIVE，旧快照独有的标记 ARCHIVED。

#### Scenario: 激活版本
- **WHEN** 具备 `version:activate` 权限的管理员对 STAGED + Harness PASSED 的版本集合执行激活
- **THEN** 系统 SHALL 在 MySQL 事务中：(1) 生成新 `kb_version`，(2) 创建 `kb_version_document_snapshot`，(3) 新快照中的 `document_version` 标记为 ACTIVE，(4) 旧快照中不被新快照引用的标记为 ARCHIVED，(5) 切换 `active_version` 指针，(6) 记录 `previous_active_version`，(7) 写入审计日志

#### Scenario: 拒绝激活未就绪版本
- **WHEN** 管理员尝试激活但存在 `document_version.status != STAGED` 或 `latest_harness_run.status != PASSED`
- **THEN** 系统 SHALL 拒绝激活并返回明确原因

### Requirement: Version Rollback
系统 SHALL 支持将线上版本回退到 `previous_active_version`，回退不删除 Milvus 数据。

#### Scenario: 回退版本
- **WHEN** 具备 `version:activate` 权限的管理员执行回退
- **THEN** 系统 SHALL 将 `active_version` 切换回 `previous_active_version`，1 分钟内完成

### Requirement: KB Frontend Pages
前端 SHALL 提供知识库列表页和详情页展示。

#### Scenario: 知识库列表页
- **WHEN** 用户访问 `/kb` 页面
- **THEN** 前端 SHALL 展示知识库名称、业务域、文档数和当前 ACTIVE 版本状态

#### Scenario: 知识库详情页
- **WHEN** 用户访问 `/kb/:kbId` 页面
- **THEN** 前端 SHALL 展示文档列表、文档版本号、索引状态（INDEXING/STAGED/INDEX_FAILED）、Harness 结果（PENDING/PASSED/FAILED）、上传人和更新时间，并明确标识当前 ACTIVE 版本

