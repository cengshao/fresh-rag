"""学生端—校园地图与路线。"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.public import public_map
from app.core.deps import get_current_student
from app.db.session import get_db
from app.models import Student

router = APIRouter(prefix="/map", tags=["学生端-校园地图"])


@router.get("", summary="校园地图点位与推荐路线")
async def my_map(
    student: Student = Depends(get_current_student), db: AsyncSession = Depends(get_db)
):
    return await public_map(
        campus_id=student.campus_id, school_id=student.school_id, db=db
    )


@router.get("/route-to", summary="查询前往某点位的推荐路线")
async def route_to(
    target_point_id: uuid.UUID,
    student: Student = Depends(get_current_student),
    db: AsyncSession = Depends(get_db),
):
    data = await public_map(
        campus_id=student.campus_id, school_id=student.school_id, db=db
    )
    matched = [r for r in data["routes"] if r["to_point_id"] == str(target_point_id)]
    matched.sort(key=lambda r: (not r["is_recommended"], r["duration_min"]))
    point = next((p for p in data["points"] if p["id"] == str(target_point_id)), None)
    return {
        "target": point,
        "routes": matched,
        "fallback": {
            "amap_uri": (
                f"https://uri.amap.com/marker?position={point['longitude']},{point['latitude']}"
                f"&name={point['name']}" if point else ""
            ),
            "walk_uri": (
                f"https://uri.amap.com/navigation?to={point['longitude']},{point['latitude']},"
                f"{point['name']}&mode=walk&coordinate=gaode" if point else ""
            ),
        },
    }
