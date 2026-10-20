"""统一分页参数与响应包装。"""

from __future__ import annotations

from typing import Any, Generic, TypeVar

from fastapi import Query
from pydantic import BaseModel, Field
from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

T = TypeVar("T")

MAX_PAGE_SIZE = 100


class PageParams(BaseModel):
    page: int = Field(1, ge=1, description="页码，从 1 开始")
    size: int = Field(20, ge=1, le=MAX_PAGE_SIZE, description="每页条数")

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.size

    @classmethod
    def as_query(
        cls,
        page: int = Query(1, ge=1),
        size: int = Query(20, ge=1, le=MAX_PAGE_SIZE),
    ) -> "PageParams":
        return cls(page=page, size=size)


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    size: int
    pages: int

    @classmethod
    def build(cls, items: list[Any], total: int, params: PageParams) -> "Page[Any]":
        pages = (total + params.size - 1) // params.size if params.size else 0
        return cls(items=items, total=total, page=params.page, size=params.size, pages=pages)


async def paginate(db: AsyncSession, stmt: Select, params: PageParams) -> tuple[list[Any], int]:
    """返回 (当前页记录, 总条数)。自动剔除 order_by 后做 count，避免子查询报错。"""
    count_stmt = select(func.count()).select_from(stmt.order_by(None).subquery())
    total = int((await db.execute(count_stmt)).scalar_one())
    rows = (
        await db.execute(stmt.offset(params.offset).limit(params.size))
    ).scalars().all()
    return list(rows), total
