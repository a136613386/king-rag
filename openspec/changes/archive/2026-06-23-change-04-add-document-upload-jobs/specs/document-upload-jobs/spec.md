## ADDED Requirements

### Requirement: Document Upload
系统 SHALL 支持已登录用户上传文档到指定知识库，单文件大小上限为 100MB。

#### Scenario: 上传合法文档
- **WHEN** 具备 `document:upload` 权限的用户上传 PDF、图片 PDF、DOC、DOCX、TXT、Markdown、CSV、XLS、XLSX、PNG、JPG 或 JPEG 文件
- **THEN** 系统 SHALL 通过校验、保存原始文件、创建文档版本和索引任务，并立即返回 job_id

#### Scenario: 上传非法文件
- **WHEN** 用户上传不支持的文件类型
- **THEN** 系统 SHALL 拒绝上传并返回 `UNSUPPORTED_FILE_TYPE` 错误

#### Scenario: 上传空文件
- **WHEN** 用户上传空文件
- **THEN** 系统 SHALL 拒绝上传并返回 `EMPTY_FILE` 错误

#### Scenario: 上传超大文件
- **WHEN** 用户上传超过 100MB 的文件
- **THEN** 系统 SHALL 拒绝上传并返回 `FILE_TOO_LARGE` 错误

### Requirement: File Validation And Storage
系统 SHALL 对上传文件计算 sha256、文件大小和 MIME 类型，并将原始文件持久化到本地存储。

#### Scenario: 文件校验通过
- **WHEN** 文件通过后缀、大小、MIME 和基础安全检查
- **THEN** 系统 SHALL 保存原始文件并记录 `storage_uri`、`sha256`、`file_size`、`original_file_name`、`safe_file_name` 和 `mime_type`

#### Scenario: 重复文件上传
- **WHEN** 同一知识库内上传相同 sha256 的文件
- **THEN** 系统 SHALL 提示已存在版本，允许创建新版本但必须记录重复来源

#### Scenario: 上传图片类文件
- **WHEN** 用户上传 PNG、JPG、JPEG 或扫描类 PDF
- **THEN** 系统 SHALL 只完成上传校验、落盘和任务创建，不在 HTTP 请求生命周期内执行 OCR

### Requirement: Index Job Creation
系统 SHALL 在上传成功后创建索引任务记录，初始状态为 PENDING，任务不得在 HTTP 请求生命周期内执行。

#### Scenario: 任务创建
- **WHEN** 文件校验和存储完成
- **THEN** 系统 SHALL 创建 `kb_index_job` 主记录和首批 `kb_index_job_stage` 阶段记录，并返回 `document_id`、`document_version_id`、`job_id` 和 `status`

#### Scenario: 上传不等价于上线
- **WHEN** 上传接口返回成功
- **THEN** 前端 MUST 只展示 job_id 和任务状态，不得提示"已上线"或"已可检索"

### Requirement: Job Status Query
系统 SHALL 支持按 job_id 查询任务当前阶段、状态和错误信息。

#### Scenario: 查询任务进度
- **WHEN** 用户查询 job_id
- **THEN** 系统 SHALL 返回任务状态、当前阶段名称、各阶段耗时和错误摘要

#### Scenario: 查询任务阶段流水
- **WHEN** 用户查看任务详情
- **THEN** 系统 SHALL 返回 `kb_index_job_stage` 阶段列表，至少包含阶段名、阶段状态、开始时间、结束时间和错误摘要

### Requirement: Upload Frontend
前端 SHALL 提供文档上传页面，支持选择知识库、选择文件、查看任务状态和错误信息。

#### Scenario: 上传页面交互
- **WHEN** 用户访问 `/upload` 页面
- **THEN** 前端 SHALL 展示知识库选择器、文件选择区域、上传进度和任务状态轮询

#### Scenario: 任务状态展示
- **WHEN** 上传成功后
- **THEN** 前端 SHALL 轮询任务状态，展示校验/解析/索引等阶段进度
