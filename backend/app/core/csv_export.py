"""统一的 CSV 导出：带 BOM（Excel 识别 UTF-8）并生成下载响应。"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Sequence

from fastapi.responses import StreamingResponse


def csv_bytes(rows: Iterable[Sequence[object]], *, bom: bool = True) -> bytes:
    buf = io.StringIO()
    if bom:
        buf.write("\ufeff")
    writer = csv.writer(buf)
    for row in rows:
        writer.writerow(row)
    return buf.getvalue().encode("utf-8")


def csv_response(
    rows: Iterable[Sequence[object]], filename: str, *, bom: bool = True
) -> StreamingResponse:
    return StreamingResponse(
        io.BytesIO(csv_bytes(rows, bom=bom)),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
