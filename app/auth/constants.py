SYSTEM_ADMIN_ROLE = "system_admin"
KB_ADMIN_ROLE = "kb_admin"
BUSINESS_USER_ROLE = "business_user"

BUILTIN_PERMISSIONS = [
    ("kb:view", "查看知识库"),
    ("kb:manage", "管理知识库"),
    ("document:upload", "上传文档"),
    ("document:view", "查看文档"),
    ("version:activate", "激活或回退版本"),
    ("chat:ask", "发起知识问答"),
    ("user:manage", "管理用户"),
    ("role:manage", "管理角色和权限"),
]

BUILTIN_ROLES = [
    (SYSTEM_ADMIN_ROLE, "系统管理员", [code for code, _ in BUILTIN_PERMISSIONS]),
    (
        KB_ADMIN_ROLE,
        "知识库管理员",
        ["kb:view", "kb:manage", "document:upload", "document:view", "version:activate", "chat:ask"],
    ),
    (BUSINESS_USER_ROLE, "业务用户", ["kb:view", "document:view", "chat:ask"]),
]
