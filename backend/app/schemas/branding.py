"""品牌图片上传相关的 Schema。"""

from __future__ import annotations

from pydantic import BaseModel


class BrandingAssetOut(BaseModel):
    """上传成功后返回可直接写入学校/校区字段的公开地址。"""

    url: str
    kind: str
    file_name: str
    size: int
    content_type: str
