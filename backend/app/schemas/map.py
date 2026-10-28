"""地图点位与路线 Schema。"""

from __future__ import annotations

import uuid

from pydantic import BaseModel, Field, model_validator

from app.schemas.common import Timestamped


class MapPointBase(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    category: str = "other"
    longitude: float = Field(ge=-180, le=180)
    latitude: float = Field(ge=-90, le=90)
    address: str = ""
    icon: str = ""
    color: str = "#1E5EFF"
    description: str = ""
    open_time: str = ""
    phone: str = ""
    images: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    checkin_point_id: uuid.UUID | None = None
    is_public: bool = True
    is_key_point: bool = False
    sort_order: int = 0


class MapPointCreate(MapPointBase):
    campus_id: uuid.UUID


class MapPointUpdate(BaseModel):
    name: str | None = None
    category: str | None = None
    longitude: float | None = Field(default=None, ge=-180, le=180)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    address: str | None = None
    icon: str | None = None
    color: str | None = None
    description: str | None = None
    open_time: str | None = None
    phone: str | None = None
    images: list[str] | None = None
    tags: list[str] | None = None
    checkin_point_id: uuid.UUID | None = None
    is_public: bool | None = None
    is_key_point: bool | None = None
    sort_order: int | None = None


class MapPointOut(Timestamped, MapPointBase):
    campus_id: uuid.UUID


class Waypoint(BaseModel):
    name: str = ""
    longitude: float = Field(ge=-180, le=180)
    latitude: float = Field(ge=-90, le=90)


class MapRouteBase(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    route_type: str = "walk"
    from_point_id: uuid.UUID | None = None
    to_point_id: uuid.UUID | None = None
    waypoints: list[Waypoint] = Field(default_factory=list)
    polyline: str = ""
    distance_m: int = Field(default=0, ge=0)
    duration_min: int = Field(default=0, ge=0)
    description: str = ""
    steps: list[str] = Field(default_factory=list)
    is_recommended: bool = False
    is_active: bool = True
    sort_order: int = 0

    @model_validator(mode="after")
    def _check_points(self):
        if self.from_point_id and self.to_point_id and self.from_point_id == self.to_point_id:
            raise ValueError("起点与终点不能相同")
        return self


class MapRouteCreate(MapRouteBase):
    campus_id: uuid.UUID


class MapRouteUpdate(BaseModel):
    name: str | None = None
    route_type: str | None = None
    from_point_id: uuid.UUID | None = None
    to_point_id: uuid.UUID | None = None
    waypoints: list[Waypoint] | None = None
    polyline: str | None = None
    distance_m: int | None = Field(default=None, ge=0)
    duration_min: int | None = Field(default=None, ge=0)
    description: str | None = None
    steps: list[str] | None = None
    is_recommended: bool | None = None
    is_active: bool | None = None
    sort_order: int | None = None


class MapRouteOut(Timestamped, MapRouteBase):
    campus_id: uuid.UUID
    from_point_name: str = ""
    to_point_name: str = ""


class AmapConfigOut(BaseModel):
    configured: bool
    js_key: str = ""
    security_code: str = ""
    web_key_configured: bool = False
    message: str = ""


class AmapConfigUpdate(BaseModel):
    js_key: str = ""
    security_code: str = ""
    web_key: str = ""


class MapPointMoveIn(BaseModel):
    """拖拽点位后提交的新坐标。"""

    longitude: float = Field(ge=-180, le=180)
    latitude: float = Field(ge=-90, le=90)


class MapPointMoveOut(BaseModel):
    """移动结果：点位 + 因坐标变化而重算的关联路线。"""

    point: MapPointOut
    routes: list[MapRouteOut] = Field(default_factory=list)
