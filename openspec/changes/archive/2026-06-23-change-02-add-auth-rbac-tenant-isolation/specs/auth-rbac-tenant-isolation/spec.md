## ADDED Requirements

### Requirement: User Login
系统 SHALL 支持用户通过账号密码登录，并在登录成功后返回可用于后续请求的认证凭证。

#### Scenario: 登录成功
- **WHEN** 用户提交有效账号和密码
- **THEN** 系统 SHALL 返回认证凭证、用户信息、角色列表和权限列表

#### Scenario: 登录失败
- **WHEN** 用户提交错误账号或密码
- **THEN** 系统 SHALL 拒绝登录并返回明确错误信息

### Requirement: RBAC Permission Model
系统 SHALL 支持用户、角色、权限、用户角色关系和角色权限关系，并使用权限码控制接口访问。

#### Scenario: 具备权限访问接口
- **WHEN** 已登录用户拥有目标接口所需权限码
- **THEN** 系统 SHALL 允许该用户访问接口

#### Scenario: 缺少权限访问接口
- **WHEN** 已登录用户缺少目标接口所需权限码
- **THEN** 系统 SHALL 拒绝访问并返回权限不足错误

### Requirement: Tenant Context
系统 SHALL 在认证上下文中包含用户所属租户，并要求后续业务数据访问基于租户上下文隔离。

#### Scenario: 构建用户上下文
- **WHEN** 用户认证成功后访问业务接口
- **THEN** 系统 SHALL 在请求上下文中提供 `tenant_id`、`user_id`、`role_ids`、`permission_codes`

### Requirement: Frontend Auth Guard
前端 SHALL 支持登录页面、登录态保存和路由守卫。

#### Scenario: 未登录访问受保护页面
- **WHEN** 未登录用户访问受保护页面
- **THEN** 前端 SHALL 引导用户进入登录页

#### Scenario: 已登录访问受保护页面
- **WHEN** 已登录用户访问其有权限的页面
- **THEN** 前端 SHALL 渲染目标页面并携带认证凭证请求后端
