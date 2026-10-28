"""导出当前应用的 OpenAPI 描述，供全链路覆盖脚本做 diff。

用法：
    python scripts/dump_openapi.py ../results/e2e-20261026/openapi.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.main import app


def main() -> int:
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("openapi.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(app.openapi(), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    paths = app.openapi().get("paths", {})
    operations = sum(
        len([m for m in item if m in {"get", "post", "put", "patch", "delete"}])
        for item in paths.values()
    )
    print(f"paths={len(paths)} operations={operations} -> {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
