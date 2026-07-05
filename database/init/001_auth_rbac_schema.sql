-- King RAG 认证/RBAC/租户隔离表结构初始化脚本
-- 适用数据库：MySQL 8.x
-- 说明：每张表和每个字段均通过 COMMENT 说明业务含义。

SET NAMES utf8mb4;

CREATE TABLE IF NOT EXISTS sys_user (
  id BIGINT NOT NULL AUTO_INCREMENT COMMENT '用户主键ID，系统内部唯一标识',
  tenant_id VARCHAR(64) NOT NULL COMMENT '租户标识，用于多租户数据隔离',
  username VARCHAR(128) NOT NULL COMMENT '登录账号，同一租户内唯一',
  display_name VARCHAR(128) NOT NULL DEFAULT '' COMMENT '用户展示名称，用于页面显示',
  password_hash VARCHAR(256) NOT NULL COMMENT '密码哈希值，使用带盐哈希存储，不保存明文密码',
  is_active TINYINT(1) NOT NULL DEFAULT 1 COMMENT '用户是否启用，1启用，0禁用',
  is_superuser TINYINT(1) NOT NULL DEFAULT 0 COMMENT '是否超级管理员，1是，0否',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '记录创建时间',
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '记录最后更新时间',
  PRIMARY KEY (id),
  UNIQUE KEY uq_sys_user_tenant_username (tenant_id, username),
  KEY idx_sys_user_tenant_id (tenant_id),
  KEY idx_sys_user_username (username),
  KEY idx_sys_user_is_active (is_active)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='系统用户表，保存登录账号、租户、密码哈希和用户状态';

CREATE TABLE IF NOT EXISTS sys_role (
  id BIGINT NOT NULL AUTO_INCREMENT COMMENT '角色主键ID，系统内部唯一标识',
  code VARCHAR(64) NOT NULL COMMENT '角色编码，稳定英文标识，例如 system_admin',
  name VARCHAR(128) NOT NULL COMMENT '角色名称，用于页面显示',
  is_builtin TINYINT(1) NOT NULL DEFAULT 0 COMMENT '是否内置角色，1内置，0自定义',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '记录创建时间',
  PRIMARY KEY (id),
  UNIQUE KEY uq_sys_role_code (code),
  KEY idx_sys_role_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='系统角色表，定义用户可绑定的角色';

CREATE TABLE IF NOT EXISTS sys_permission (
  id BIGINT NOT NULL AUTO_INCREMENT COMMENT '权限主键ID，系统内部唯一标识',
  code VARCHAR(128) NOT NULL COMMENT '权限编码，稳定英文标识，例如 user:manage',
  name VARCHAR(128) NOT NULL COMMENT '权限名称，用于页面显示',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '记录创建时间',
  PRIMARY KEY (id),
  UNIQUE KEY uq_sys_permission_code (code),
  KEY idx_sys_permission_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='系统权限表，定义接口和功能访问权限码';

CREATE TABLE IF NOT EXISTS sys_user_role (
  id BIGINT NOT NULL AUTO_INCREMENT COMMENT '用户角色关系主键ID',
  user_id BIGINT NOT NULL COMMENT '用户ID，关联 sys_user.id',
  role_id BIGINT NOT NULL COMMENT '角色ID，关联 sys_role.id',
  PRIMARY KEY (id),
  UNIQUE KEY uq_sys_user_role (user_id, role_id),
  KEY idx_sys_user_role_user_id (user_id),
  KEY idx_sys_user_role_role_id (role_id),
  CONSTRAINT fk_sys_user_role_user FOREIGN KEY (user_id) REFERENCES sys_user (id) ON DELETE CASCADE,
  CONSTRAINT fk_sys_user_role_role FOREIGN KEY (role_id) REFERENCES sys_role (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='用户角色关系表，一个用户可绑定多个角色';

CREATE TABLE IF NOT EXISTS sys_role_permission (
  id BIGINT NOT NULL AUTO_INCREMENT COMMENT '角色权限关系主键ID',
  role_id BIGINT NOT NULL COMMENT '角色ID，关联 sys_role.id',
  permission_id BIGINT NOT NULL COMMENT '权限ID，关联 sys_permission.id',
  PRIMARY KEY (id),
  UNIQUE KEY uq_sys_role_permission (role_id, permission_id),
  KEY idx_sys_role_permission_role_id (role_id),
  KEY idx_sys_role_permission_permission_id (permission_id),
  CONSTRAINT fk_sys_role_permission_role FOREIGN KEY (role_id) REFERENCES sys_role (id) ON DELETE CASCADE,
  CONSTRAINT fk_sys_role_permission_permission FOREIGN KEY (permission_id) REFERENCES sys_permission (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='角色权限关系表，一个角色可绑定多个权限码';
