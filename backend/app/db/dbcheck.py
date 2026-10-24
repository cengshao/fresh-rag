"""Schema 一致性检查：模型定义 ↔ 实库。

项目里同时存在两条建表路径（``create_all`` + 启动时 light_migrate 补列、
以及 alembic 迁移），任何一条漏掉都会表现为「启动正常、查询 500」。
本模块只做只读比对，供 ``python -m app.cli db-check`` 使用。
"""

from __future__ import annotations

from dataclasses import dataclass, field

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncConnection

from app import models  # noqa: F401  确保所有模型已注册到 Base.metadata
from app.db.base import Base


@dataclass
class SchemaAudit:
    missing_tables: list[str] = field(default_factory=list)
    missing_columns: dict[str, list[str]] = field(default_factory=dict)
    extra_columns: dict[str, list[str]] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not (self.missing_tables or self.missing_columns or self.extra_columns)

    def summary(self) -> str:
        if self.ok:
            return f"schema 一致：模型定义的 {len(Base.metadata.sorted_tables)} 张表在实库中均存在且列齐全"
        lines = ["schema 存在差异："]
        if self.missing_tables:
            lines.append(f"  缺失表 {len(self.missing_tables)} 张：{', '.join(self.missing_tables)}")
        for table, columns in self.missing_columns.items():
            lines.append(f"  缺列 {table}: {', '.join(columns)}")
        for table, columns in self.extra_columns.items():
            lines.append(f"  多列 {table}: {', '.join(columns)}")
        lines.append("  处理建议：升级用 alembic，老库可执行 init-db 或等待启动时自动补列")
        return "\n".join(lines)


async def audit_schema(conn: AsyncConnection) -> SchemaAudit:
    """对比 ORM 元数据与实库，返回缺失表 / 缺列 / 多列。"""

    def _collect(sync_conn) -> tuple[set[str], dict[str, set[str]]]:
        inspector = sa.inspect(sync_conn)
        tables = set(inspector.get_table_names())
        columns: dict[str, set[str]] = {}
        for table in Base.metadata.sorted_tables:
            if table.name not in tables:
                continue
            columns[table.name] = {col["name"] for col in inspector.get_columns(table.name)}
        return tables, columns

    tables, columns = await conn.run_sync(_collect)

    audit = SchemaAudit()
    for table in Base.metadata.sorted_tables:
        if table.name not in tables:
            audit.missing_tables.append(table.name)
            continue
        expected = {col.name for col in table.columns}
        actual = columns.get(table.name, set())
        missing = sorted(expected - actual)
        extra = sorted(actual - expected)
        if missing:
            audit.missing_columns[table.name] = missing
        if extra:
            audit.extra_columns[table.name] = extra
    return audit
