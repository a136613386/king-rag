## Why

文档上传后需要经过解析、OCR、清洗、切分、Embedding、Milvus 写入和索引验收，才能成为可激活版本。该 change 建立离线索引链路，确保知识库内容以可回退、可审计、可过滤的方式进入向量库。

## What Changes

- 新增异步索引任务执行器和阶段状态推进。
- 新增 PDF、Word、文本等文档解析和内容清洗。
- 新增扫描 PDF OCR，参考 `D:\heima\04_代码\knowforge-rag-platform` 的 OCR 实现思路。
- 新增 chunk 切分、元数据构建、本地 BGE-M3 Embedding 和 Milvus 写入。
- 新增索引 manifest、验收结果和 `STAGED` 待激活状态。
- 新增索引失败、低 OCR 置信度和人工复核状态处理。
- 新增入库质量门禁，覆盖解析成功率、低质量 chunk 比例、FAQ 空值/重复率和 FAQ/正文冲突检测。

## Capabilities

### New Capabilities
- `document-indexing-pipeline`: 覆盖异步索引、OCR、解析切分、Embedding、Milvus 写入、索引验收和待激活状态。

### Modified Capabilities

## Impact

- 依赖上传任务、文档版本和知识库版本管理。
- 影响后端索引模块、模型加载、Milvus collection、任务执行器和配置。
- 后续问答 change SHALL 只读取已激活版本对应的 Milvus chunk。
