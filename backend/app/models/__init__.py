"""集中导出，保证 Base.metadata 注册完整。"""

from app.db.base import Base
from app.models.flow import FlowNode, FlowNodeDependency, FlowTemplate, NODE_TYPES
from app.models.knowledge import ChatMessage, ChatSession, DOC_STATUS, KbChunk, KbDocument
from app.models.map import MapPoint, MapRoute, POINT_CATEGORIES
from app.models.notice import Faq, Notice
from app.models.organization import Campus, CheckinPoint, Department, DormBuilding, Major, School
from app.models.student import Material, PROGRESS_STATUS, Student, StudentFlowProgress
from app.models.system import AuditLog, SystemConfig
from app.models.user import Permission, Role, User, role_permissions

__all__ = [
    "AuditLog",
    "Base",
    "Campus",
    "ChatMessage",
    "ChatSession",
    "CheckinPoint",
    "DOC_STATUS",
    "Department",
    "DormBuilding",
    "Faq",
    "FlowNode",
    "FlowNodeDependency",
    "FlowTemplate",
    "KbChunk",
    "KbDocument",
    "Major",
    "MapPoint",
    "MapRoute",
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
