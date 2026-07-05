-- King RAG 认证/RBAC 内置数据初始化脚本
-- 执行前请先执行：001_auth_rbac_schema.sql
-- 说明：初始化管理员账号由后端启动时创建，本脚本只写入内置权限、角色和角色权限关系。

SET NAMES utf8mb4;

INSERT IGNORE INTO sys_permission (code, name) VALUES
  ('kb:view', '查看知识库'),
  ('kb:manage', '管理知识库'),
  ('document:upload', '上传文档'),
  ('document:view', '查看文档'),
  ('version:activate', '激活或回退版本'),
  ('chat:ask', '发起知识问答'),
  ('user:manage', '管理用户'),
  ('role:manage', '管理角色和权限');

INSERT IGNORE INTO sys_role (code, name, is_builtin) VALUES
  ('system_admin', '系统管理员', 1),
  ('kb_admin', '知识库管理员', 1),
  ('business_user', '业务用户', 1);

INSERT IGNORE INTO sys_role_permission (role_id, permission_id)
SELECT r.id, p.id
FROM sys_role r
JOIN sys_permission p
WHERE r.code = 'system_admin';

INSERT IGNORE INTO sys_role_permission (role_id, permission_id)
SELECT r.id, p.id
FROM sys_role r
JOIN sys_permission p ON p.code IN (
  'kb:view',
  'kb:manage',
  'document:upload',
  'document:view',
  'version:activate',
  'chat:ask'
)
WHERE r.code = 'kb_admin';

INSERT IGNORE INTO sys_role_permission (role_id, permission_id)
SELECT r.id, p.id
FROM sys_role r
JOIN sys_permission p ON p.code IN (
  'kb:view',
  'document:view',
  'chat:ask'
)
WHERE r.code = 'business_user';
