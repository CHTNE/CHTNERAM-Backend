# CHTNERAM Backend

CHTNERAM（CHTNE Reagent Asset Manager）后端是一个基于 FastAPI 与 SQLite 的试剂管理 API。它保留了 `astrbot_plugin_CHTNEReagentManager` 的试剂字段和业务行为，并增加了用户登录、邀请码注册、QQ 绑定、管理员权限和操作记录。

## 功能

- 试剂新增、删除、编辑、搜索与按分社盘点
- 使用 `g / kg / ml / l` 的领用、补充和同类单位换算
- 跨分社整瓶或定量调拨，同属性试剂自动合并
- 分社管理与用户默认分社
- 姓名 + 密码登录，管理员邀请码注册
- 用户绑定 QQ；迁移旧绑定后，绑定同一 QQ 会自动恢复默认分社
- AstrBot 专用 API Key 鉴权、QQ 身份映射与插件操作审计
- 管理员邀请码生成、查看和停用
- SQLite 持久化、操作审计、OpenAPI 文档

## 本地运行

需要 Python 3.11 或更高版本。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

务必在 `.env` 中修改 `SECRET_KEY`、`ADMIN_PASSWORD` 与 `PLUGIN_API_KEY`。管理员固定使用用户名 `admin`，密码读取自 `ADMIN_PASSWORD`；服务启动时会创建管理员，之后修改该环境变量也会同步更新管理员密码。`PLUGIN_API_KEY` 留空时，插件 API 会返回 503 并保持禁用。

```powershell
python run.py
```

API 默认地址为 `http://127.0.0.1:8000/api/v1`，交互文档位于 `http://127.0.0.1:8000/docs`。

## 主要接口

| 方法与路径 | 用途 |
| --- | --- |
| `POST /api/v1/auth/login` | 使用姓名和密码登录 |
| `POST /api/v1/auth/register` | 使用邀请码注册 |
| `GET/PATCH /api/v1/auth/me` | 查看资料、绑定 QQ 和默认分社 |
| `GET/POST /api/v1/branches` | 查询或新建分社 |
| `GET/POST /api/v1/reagents` | 查询或新增试剂 |
| `GET/PATCH/DELETE /api/v1/reagents/{id}` | 试剂详情、修改和删除 |
| `POST /api/v1/reagents/{id}/take` | 领用或耗尽试剂 |
| `POST /api/v1/reagents/{id}/return` | 归还或补充试剂 |
| `POST /api/v1/reagents/{id}/move` | 跨分社调拨 |
| `GET /api/v1/stats/overview` | 首页统计与最近操作 |
| `GET/POST /api/v1/admin/invitations` | 管理邀请码（仅管理员） |
| `/api/v1/plugin/*` | AstrBot 专用接口，使用插件密钥和 QQ 请求头 |

常规接口除健康检查、登录和注册外，均使用 `Authorization: Bearer <token>` 鉴权。`/api/v1/plugin/*` 不使用用户 JWT，而是要求 `X-CHTNERAM-Plugin-Key`；需要识别用户或执行写操作的接口还要求 `X-CHTNERAM-QQ`。写操作只有在该 QQ 已绑定后端用户时才允许执行，操作日志记录该用户姓名。

## 从 AstrBot 插件迁移

插件数据目录中应包含 `reagents.json`、`branches.json` 和 `bindings.json`。执行：

```powershell
python scripts/migrate_astrbot_data.py "D:\path\to\plugin_data\astrbot_plugin_CHTNEReagentManager"
```

迁移脚本支持旧版的 `stock / spec_unit` 字段，保留原 8 位试剂 ID，并将 `bindings.json` 写入 QQ 默认分社兼容表。脚本默认幂等跳过已有记录；需要以插件数据覆盖同 ID 记录时追加 `--overwrite`。

指定其他数据库可使用：

```powershell
python scripts/migrate_astrbot_data.py "D:\path\to\data" --database-url "sqlite:///./data/chtneram.db"
```

## 验证与部署

```powershell
pytest
ruff check .
docker compose up --build -d
```

生产环境请使用随机长密钥、强管理员密码和 HTTPS，并将 `CORS_ORIGINS` 设置为实际允许访问 API 的来源。
