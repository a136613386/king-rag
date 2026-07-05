## Why

当前项目需要先建立可运行、可扩展的前后端基础框架，为后续认证、知识库、上传、索引和问答能力提供统一工程骨架。该 change 只解决项目启动、配置、连接预检和基础开发体验，避免后续业务 change 重复搭建基础设施。

## What Changes

- 新增 FastAPI 后端基础工程结构，包含应用入口、路由注册、配置加载、日志、异常处理和健康检查。
- 新增前端 Vite 基础工程结构，支持本地通过 `npm run dev` 启动。
- 新增 MySQL、Redis、Milvus 的配置项和连接预检接口，不在本 change 实现业务读写。
- 新增统一 API 前缀、响应结构、错误码约定和本地开发环境示例。
- 新增基础测试框架和启动文档。

## Capabilities

### New Capabilities
- `platform-foundation`: 覆盖前后端基础工程、配置、健康检查、连接预检、统一响应和开发启动约定。

### Modified Capabilities

## Impact

- 影响后端目录 `app/`、配置文件、依赖文件和测试目录。
- 影响前端目录 `frontend/`、前端依赖和本地开发启动方式。
- 需要后续 change 基于该基础框架继续实现认证、知识库、上传、索引和问答能力。
