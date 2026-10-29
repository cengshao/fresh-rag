# 贡献指南

## 本地开发

```bash
# 后端
cd backend
python -m venv .venv && .venv/Scripts/pip install -r requirements-dev.txt
python -m app.cli init-db
python -m app.cli seed-demo
uvicorn app.main:app --reload

# 管理端 / H5
cd admin-web && npm ci && npm run dev
cd h5-web && npm ci && npm run dev
```

依赖版本的唯一来源是 `backend/requirements*.txt` 与两端 `package-lock.json`；不要在 `pyproject.toml` 重复声明依赖。

## 提交前

```bash
cd backend && python -m ruff check app && python -m pytest -q
cd admin-web && npm run typecheck && npm run lint && npm run test && npm run build
cd h5-web && npm run typecheck && npm run lint && npm run test && npm run build
```

数据库变更必须同时提供：

1. 模型字段；
2. `app/db/light_migrate.py` 的开发库补列（仅开发）；
3. `alembic/versions/` 迁移（幂等，使用 inspector 判存在）；
4. 测试。

生产只走 `python -m app.cli db-upgrade`，应用启动 `SCHEMA_MODE=validate`，不会隐式建表。

## 分支与提交

- 分支：`main` 保持可部署；功能分支 `feat/xxx`，修复 `fix/xxx`。
- 提交信息：`feat:`、`fix:`、`refactor:`、`docs:`、`test:`、`chore:`。
- 不提交 `.env`、数据库、上传文件、运行日志、token 或截图中的个人信息。
- 大改动需同步更新 `docs/` 与 `CHANGELOG.md`。

## 代码风格

- Python：ruff（line-length 110）+ 类型注解；核心模块需通过 mypy。
- 前端：TypeScript strict + ESLint；新增组件优先拆分，不继续扩大超大 SFC。
- 面向用户的错误文案必须中文、可行动，不暴露堆栈和 SQL。
