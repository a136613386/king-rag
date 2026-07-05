## Context

PRD-index-upload 已明确上传链路需要异步任务和状态管理。为了降低风险，先将“接收文件并创建任务”与“解析索引”拆开，确保文件入口、权限、大小限制和任务状态稳定。

## Goals / Non-Goals

**Goals:**
- 支持知识库内上传文档。
- 强制单文件大小不超过 100MB。
- 支持 `.pdf`、`.doc`、`.docx`、`.txt`、`.md`、`.csv`、`.xls`、`.xlsx`、`.png`、`.jpg`、`.jpeg` 上传，并执行扩展名、MIME、文件头和基础安全校验。
- 保存原始文件并创建文档版本和上传任务。
- 支持前端查看上传进度和任务状态。

**Non-Goals:**
- 不执行 OCR、切分、Embedding 或 Milvus 写入。
- 不让上传文件直接进入线上召回。
- 不实现复杂断点续传。
- 不实现对象存储多云适配。

## Decisions

- 上传接口必须校验用户是否具备目标知识库的 `document:upload` 权限。
- 原始文件先存储到本地或配置化文件存储路径，后续可替换为对象存储。
- 上传成功后创建 `kb_document`、`kb_document_version`、`kb_index_job` 和 `kb_index_job_stage` 初始记录。
- 图片文件与扫描类 PDF 在本 change 中只负责接收、校验、落盘和建任务，不在 HTTP 请求中执行 OCR；OCR 与解析链路由后续 `change-05-add-document-indexing-pipeline` 异步消费任务完成。
- `kb_document_version` 除现有 `file_name`、`file_size`、`file_hash`、`storage_uri` 外，应补充 `mime_type`、`original_file_name`、`safe_file_name` 和重复来源标识字段，满足 PRD 的上传审计要求。
- 任务初始状态为等待索引，不允许标记为 `ACTIVE`。
- 第一期任务模型以 MySQL 为准，使用 `kb_index_job` 作为任务主表，`kb_index_job_stage` 作为阶段流水表；主表记录任务状态、锁和重试信息，阶段表记录每个 stage 的输入输出摘要、耗时和错误。
- 前端通过任务查询接口轮询展示上传任务状态。

## Risks / Trade-offs

- 大文件上传可能占用应用进程资源 → 首期限制 100MB，并采用流式保存和大小检查。
- 文件类型伪造可能带来安全风险 → 同时检查扩展名、MIME 和文件头基础特征。
- 图片类文件虽然本期允许上传，但不会在上传接口中直接完成 OCR 或转为可检索内容 → 页面必须明确展示“已创建任务，待异步处理”。
- 上传和索引拆分会让用户看到“待处理”状态 → 前端明确展示任务阶段和后续处理状态。
