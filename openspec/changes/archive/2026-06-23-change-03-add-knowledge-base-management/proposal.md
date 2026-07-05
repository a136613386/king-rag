## Why

知识问答系统需要先有知识库、文档元数据和版本生命周期，才能保证上传后的内容不会直接污染线上召回。该 change 建立知识库管理和版本控制能力，为后续上传、索引、激活和回退提供控制面。

## What Changes

- 新增知识库 CRUD、知识库可见范围和基础授权字段。
- 新增文档、文档版本、知识库版本的数据模型。
- 新增 `STAGED`、`ACTIVE`、`ARCHIVED`、`FAILED` 等状态管理。
- 新增版本激活、当前版本查询和回退到历史版本能力。
- 新增前端知识库列表、详情和版本查看基础页面。

## Capabilities

### New Capabilities
- `knowledge-base-management`: 覆盖知识库管理、文档元数据、版本生命周期、激活和回退。

### Modified Capabilities

## Impact

- 依赖认证租户上下文。
- 影响后端知识库模块、数据库迁移、前端知识库页面。
- 后续上传、索引和问答 MUST 使用该版本模型，线上问答只能读取 `ACTIVE` 版本。
