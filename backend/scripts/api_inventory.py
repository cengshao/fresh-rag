"""把 OpenAPI 压成可执行的接口清单（方法、路径、必填字段），供全链路脚本与报告使用。

用法：
    python scripts/api_inventory.py ../results/e2e-20261026/openapi.json \
        ../results/e2e-20261026/api-inventory.md
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

METHODS = ("get", "post", "put", "patch", "delete")


def schema_required(spec: dict, schema: dict | None, depth: int = 0) -> str:
    if not schema or depth > 2:
        return ""
    if "$ref" in schema:
        name = schema["$ref"].rsplit("/", 1)[-1]
        schema = spec.get("components", {}).get("schemas", {}).get(name, {})
        if schema.get("type") == "array":
            return schema_required(spec, schema.get("items"), depth + 1)
        props = schema.get("properties", {})
        req = schema.get("required", [])
        parts = []
        for key in req:
            prop = props.get(key, {})
            if "$ref" in prop:
                target = prop["$ref"].rsplit("/", 1)[-1]
            else:
                target = prop.get("type", "any")
            parts.append(f"{key}:{target}")
        return ", ".join(parts)
    return ""


def main() -> int:
    source = Path(sys.argv[1])
    target = Path(sys.argv[2])
    spec = json.loads(source.read_text(encoding="utf-8"))
    lines = ["# API 清单", "", f"共 {len(spec.get('paths', {}))} 个路径", ""]
    lines.append("| # | 方法 | 路径 | 摘要 | 必填 Query/Path | 必填 Body |")
    lines.append("| --- | --- | --- | --- | --- | --- |")
    idx = 0
    for path, item in sorted(spec.get("paths", {}).items()):
        for method in METHODS:
            op = item.get(method)
            if not op:
                continue
            idx += 1
            params = [
                p["name"]
                for p in op.get("parameters", [])
                if p.get("required") and p.get("in") in ("query", "path")
            ]
            body = ""
            content = op.get("requestBody", {}).get("content", {})
            if "application/json" in content:
                body = schema_required(spec, content["application/json"].get("schema"))
            elif content:
                body = "multipart/form-data"
            summary = (op.get("summary") or "").replace("|", "/")
            lines.append(
                f"| {idx} | {method.upper()} | `{path}` | {summary} | "
                f"{', '.join(params)} | {body} |"
            )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"operations={idx} -> {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
