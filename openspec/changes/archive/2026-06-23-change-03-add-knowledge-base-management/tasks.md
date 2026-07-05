## 1. 数据模型

- [x] 1.1 创建知识库、文档、文档版本表结构（`kb_knowledge_base`、`kb_document`、`kb_document_version`）。
- [x] 1.2 创建知识库版本快照表（`kb_version`）和版本-文档快照关联表（`kb_version_document_snapshot`）。
- [x] 1.3 实现知识库级 `active_version` 字段和 6 种文档版本状态枚举（INDEXING/STAGED/ACTIVE/INDEX_FAILED/ARCHIVED/CANCELLED）。`ACTIVE` 是便于管理查询的冗余标记，检索权威条件仍以 `kb_version == active_version` 为准；激活条件为 `status = STAGED AND latest_harness_run.status = PASSED`。
- [x] 1.4 添加租户、创建人、更新时间和软删除字段。

## 2. 后端接口

- [x] 2.1 实现知识库创建、查询、更新和停用接口。
- [x] 2.2 实现文档和文档版本元数据查询接口。
- [x] 2.3 实现知识库版本快照查询接口（`kb_version` + `kb_version_document_snapshot`）。
- [x] 2.4 实现版本激活接口（校验 Harness 结果、使用 MySQL 事务切换 `active_version`、生成快照）。
- [x] 2.5 实现版本回退接口（切换回 `previous_active_version`、记录审计日志）。
- [x] 2.6 为接口接入认证、租户和权限校验。

## 3. 前端页面

- [x] 3.1 实现知识库列表页。
- [x] 3.2 实现知识库详情页、文档列表和版本状态展示。
- [x] 3.3 根据权限控制创建、编辑、激活和回退按钮展示。

## 4. 验证

- [x] 4.1 添加知识库权限过滤测试（跨租户不可见、无权限不可操作）。
- [x] 4.2 添加版本激活测试（PASSED 可激活、非 PASSED 拒绝激活、事务原子性）。
- [x] 4.3 添加版本回退测试（回退后检索使用 `previous_active_version`、审计记录可查）。
- [x] 4.4 验证 `kb_version` 快照完整性：激活后 `kb_version_document_snapshot` 包含所有文档版本引用。
- [x] 4.5 验证未激活版本不会被标记为线上版本，`STAGED` chunk 不会被线上召回。
