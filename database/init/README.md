# 数据库初始化脚本

该目录存放 King RAG 项目的数据库初始化 SQL。

执行顺序：
1. `001_auth_rbac_schema.sql`：创建租户登录、用户、角色、权限和关系表。
2. `002_auth_rbac_seed.sql`：写入内置权限、内置角色和角色权限关系。
3. `003_knowledge_base_schema.sql`：创建知识库、文档、文档版本、知识库版本快照、Harness 结果和版本审计表。
4. `004_document_upload_jobs.sql`：补充文档上传审计字段，并创建上传任务主表与任务阶段流水表。
5. `005_document_indexing_pipeline.sql`：补充文档版本索引字段，并创建章节、chunk、OCR、质量门禁和 Diff 审计表。

当前 SQL 面向 MySQL 8.x，字符集使用 `utf8mb4`。每张表和每个字段都通过 `COMMENT` 标明业务含义，便于后续维护和排查。

初始化方式：
1. 配置 `.env` 中的 `DATABASE_URL` 或 `MYSQL_URL`。
2. 执行 `python scripts/init_mysql.py`。
3. 脚本会自动创建数据库、按文件名顺序执行 `database/init/*.sql`，然后补齐内置权限和初始管理员账号。

## 当前知识库相关表

- `kb_knowledge_base`：知识库主表。
- `kb_document`：知识库下的文档主表。
- `kb_document_version`：文档版本表，记录每次入库后的版本状态。
- `kb_version`：知识库发布版本表。
- `kb_version_document_snapshot`：知识库版本与文档版本的快照关联表。
- `kb_harness_run`：版本评测结果表。
- `kb_version_audit`：版本激活、回退、停用等审计表。
- `kb_index_job`：上传后创建的异步索引任务主表。
- `kb_index_job_stage`：索引任务阶段流水表。
- `kb_section_manifest`：章节级权威清单表。
- `kb_chunk_manifest`：chunk 级权威清单表。
- `kb_ocr_report`：OCR 摘要结果表。
- `kb_quality_gate_result`：入库质量门禁结果表。
- `kb_diff_audit`：Section Diff 与 Chunk Diff 审计表。

## 当前本地测试账号

当前本地 MySQL `king_rag` 库中已有以下测试账号：

| tenant_id | username | password | 说明 |
| --- | --- | --- | --- |
| `default` | `admin` | `admin123456` | 初始化管理员账号，由后端启动初始化逻辑创建 |
| `default` | `biz_20260623164021` | `biz123456` | 业务用户测试账号，由 `scripts/verify_mysql_auth_flow.py` 创建 |

数据库表 `sys_user.password_hash` 保存的是带随机盐的密码哈希，不保存明文密码，不能从数据库反查原始密码。
