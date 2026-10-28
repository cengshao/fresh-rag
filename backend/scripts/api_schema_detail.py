"""打印所有写接口的请求体字段，便于编写全链路脚本。

用法：python scripts/api_schema_detail.py openapi.json > schema-detail.md
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

METHODS = ("post", "put", "patch")


def resolve(spec: dict, schema: dict) -> dict:
    if "$ref" in schema:
        name = schema["$ref"].rsplit("/", 1)[-1]
        return spec.get("components", {}).get("schemas", {}).get(name, {})
    return schema


def type_of(prop: dict) -> str:
    if "$ref" in prop:
        return prop["$ref"].rsplit("/", 1)[-1]
    if prop.get("anyOf"):
        return "|".join(type_of(p) for p in prop["anyOf"])
    if prop.get("type") == "array":
        return f"array[{type_of(prop.get('items', {}))}]"
    return prop.get("type", "any")


def main() -> int:
    spec = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    for path, item in sorted(spec.get("paths", {}).items()):
        for method in METHODS:
            op = item.get(method)
            if not op:
                continue
            content = op.get("requestBody", {}).get("content", {})
            if "application/json" not in content:
                print(f"\n{method.upper()} {path}  [multipart/other]")
                continue
            schema = resolve(spec, content["application/json"].get("schema", {}))
            props = schema.get("properties", {})
            required = set(schema.get("required", []))
            print(f"\n{method.upper()} {path}")
            for name, prop in props.items():
                flag = "*" if name in required else " "
                extra = ""
                if prop.get("enum"):
                    extra = f" enum={prop['enum']}"
                if prop.get("default") is not None:
                    extra += f" default={prop['default']!r}"
                print(f"  {flag}{name}: {type_of(prop)}{extra}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
