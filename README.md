# King RAG

企业级金融 RAG 知识库项目。当前已完成基础前后端框架、配置、健康检查、依赖预检、登录认证、RBAC 权限和租户上下文。

## 后端启动

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
python main.py
```

基础存活检查：

```powershell
curl http://localhost:8000/api/v1/health/live
```

依赖预检：

```powershell
curl http://localhost:8000/api/v1/health/dependencies
```

`/api/v1/health/live` 只表示应用进程可用。`/api/v1/health/dependencies` 会分别检查 MySQL、Redis、Milvus 的配置和连接状态。

## 前端启动

```powershell
cd frontend
npm install
copy .env.example .env.local
npm run dev
```

默认前端地址为 `http://localhost:5173`，默认后端地址为 `http://localhost:8000`。如需修改后端地址，调整 `frontend/.env.local` 中的 `VITE_API_BASE_URL`。

## 默认登录账号

本地开发默认会在启动时创建内置角色、权限和初始化管理员：

```text
tenant_id: default
username: admin
password: admin123456
```

可以通过 `.env` 修改：

```env
INITIAL_ADMIN_TENANT_ID=default
INITIAL_ADMIN_USERNAME=admin
INITIAL_ADMIN_PASSWORD=admin123456
```

后端内置权限码包括 `kb:view`、`kb:manage`、`document:upload`、`document:view`、`version:activate`、`chat:ask`、`user:manage`、`role:manage`。

## 环境变量

后端环境变量示例见 `.env.example`，前端环境变量示例见 `frontend/.env.example`。连接地址和账号密码不要提交到仓库，放在本地 `.env` 或部署环境变量中。

## 数据库初始化 SQL

初始化 SQL 位于 `database/init/`：

- `001_auth_rbac_schema.sql`：认证、用户、角色、权限和关系表结构。
- `002_auth_rbac_seed.sql`：内置权限、内置角色和角色权限关系。

SQL 使用 MySQL `COMMENT` 标注每张表和每个字段的含义。

执行初始化：

```powershell
python scripts/init_mysql.py
```

该脚本会读取 `.env` 中的 `DATABASE_URL` 或 `MYSQL_URL`，自动创建数据库、执行初始化 SQL，并调用后端初始化逻辑创建默认管理员。

验证真实 MySQL 用户链路：

```powershell
python scripts/verify_mysql_auth_flow.py
```

该脚本会通过后端接口完成管理员登录、创建业务用户、业务用户登录、当前用户上下文读取和无权限访问拒绝校验。

## 测试

```powershell
python -m pytest
```

前端类型检查：

```powershell
cd frontend
npm run typecheck
```
