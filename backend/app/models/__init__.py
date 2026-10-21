"""集中导出，保证 Base.metadata 注册完整。"""

from app.db.base import Base
from app.models.checkin import Appointment, CheckinScan, MetricsDaily
from app.models.dorm import BED_STATUS, DormBed, DormRoom
from app.models.flow import FlowNode, FlowNodeDependency, FlowTemplate, NODE_TYPES
from app.models.knowledge import ChatMessage, ChatSession, DOC_STATUS, KbChunk, KbDocument
from app.models.map import MapPoint, MapRoute, POINT_CATEGORIES
from app.models.message import CATEGORIES, Message, MessageRead
from app.models.request import (
    REQUEST_STATUS, REQUEST_TYPES, ArrivalPlan, StudentRequest, SupplyOrder,
)
from app.models.notice import Faq, Notice
from app.models.organization import Campus, CheckinPoint, Department, DormBuilding, Major, School
from app.models.student import Material, PROGRESS_STATUS, Student, StudentFlowProgress
from app.models.system import AuditLog, SystemConfig
from app.models.user import Permission, Role, User, role_permissions

__all__ = [
    "Appointment",
    "ArrivalPlan",
    "AuditLog",
    "BED_STATUS",
    "Base",
    "DormBed",
    "DormRoom",
    "Campus",
    "ChatMessage",
    "ChatSession",
    "CheckinPoint",
    "CheckinScan",
    "MetricsDaily",
    "DOC_STATUS",
    "Department",
    "DormBuilding",
    "Faq",
    "FlowNode",
    "FlowNodeDependency",
    "FlowTemplate",
    "KbChunk",
    "KbDocument",
    "CATEGORIES",
    "Major",
    "MapPoint",
    "MapRoute",
    "Message",
    "MessageRead",
    "REQUEST_STATUS",
    "REQUEST_TYPES",
    "StudentRequest",
    "SupplyOrder",
    "Material",
    "NODE_TYPES",
    "Notice",
    "POINT_CATEGORIES",
    "PROGRESS_STATUS",
    "Permission",
    "Role",
    "School",
    "Student",
    "StudentFlowProgress",
    "SystemConfig",
    "User",
    "role_permissions",
]
