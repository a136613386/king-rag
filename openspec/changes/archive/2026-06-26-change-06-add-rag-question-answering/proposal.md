## Why

知识库最终价值来自可控、可追溯的知识问答。该 change 在已完成认证、知识库版本、上传和索引的基础上，实现面向用户的问答页面、意图识别、召回、重排、生成、来源引用和多轮追问处理。

## What Changes

- 新增知识问答接口和前端问答页面。
- 新增分层意图识别：规则、本地 BERT 小模型、LLM fallback。
- 新增当前 `ACTIVE` 版本读取、租户和权限过滤召回。
- 新增 Milvus 混合召回、保守查询变体、本地 CrossEncoder 重排和上下文组装。
- 新增 LLM 回答生成、来源引用、拒答和审计 trace。
- 新增多轮追问改写，追问后重新执行权限、版本、召回、重排和生成。

## Capabilities

### New Capabilities
- `rag-question-answering`: 覆盖知识问答、意图识别、多轮追问、权限过滤召回、CrossEncoder 重排、回答生成和来源审计。

### Modified Capabilities

## Impact

- 依赖认证、知识库版本和索引链路。
- 影响后端问答模块、检索模块、意图模块、前端问答页面和审计记录。
- 第一阶段识别 `SQL_QUERY` 和 `HYBRID_QUERY`，但不执行 SQL 或结构化数据库查询。
