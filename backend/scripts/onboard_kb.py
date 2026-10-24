"""高校知识库接入运维脚本。

用法（在仓库根目录执行）：

    backend/.venv/Scripts/python.exe backend/scripts/onboard_kb.py inventory
    backend/.venv/Scripts/python.exe backend/scripts/onboard_kb.py build
    backend/.venv/Scripts/python.exe backend/scripts/onboard_kb.py validate
    backend/.venv/Scripts/python.exe backend/scripts/onboard_kb.py import --school QZTC --target staging --publish
    backend/.venv/Scripts/python.exe backend/scripts/onboard_kb.py verify --school QZTC

脚本默认只读源目录，整理结果写入 ``datasets/kb/onboarding``。
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_ROOT = BACKEND_ROOT.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import settings  # noqa: E402
from app.services.kb_onboarding import (  # noqa: E402
    SCHOOLS,
    build_manifest,
    extract_source_urls,
    import_manifest_documents,
    inventory_summary,
    load_manifest,
    manifest_summary,
    review_content,
    scan_inventory,
    validate_manifest,
    write_content_review,
    write_duplicate_report,
    write_inventory_csv,
)

DEFAULT_SOURCE = WORKSPACE_ROOT / "下载"
DEFAULT_DATA = WORKSPACE_ROOT / "datasets" / "kb" / "onboarding"


def _print_json(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2))


def cmd_inventory(args: argparse.Namespace) -> int:
    source = Path(args.source).resolve()
    out = Path(args.out).resolve()
    rows = scan_inventory(source)
    write_inventory_csv(rows, out / "inventory.csv")
    summary = inventory_summary(rows)

    logs = sorted(source.glob("log*.txt"))
    urls = extract_source_urls(logs)
    source_urls = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "log_files": [path.name for path in logs],
        "articles": urls,
    }
    (out / "source-urls.json").write_text(
        json.dumps(source_urls, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    all_hashes = sorted(row["sha256"] for row in rows)
    snapshot = {
        "source_root": source.as_posix(),
        "frozen_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "file_count": len(rows),
        "total_bytes": summary["total_bytes"],
        "inventory_sha256": __import__("hashlib").sha256(
            "\n".join(all_hashes).encode("ascii")
        ).hexdigest(),
        "files": {
            row["relative_path"]: {
                "sha256": row["sha256"],
                "size_bytes": row["size_bytes"],
                "asset_role": row["asset_role"],
            }
            for row in rows
        },
        "summary": summary,
    }
    (out / "source-snapshot.json").write_text(
        json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    summary["output"] = str(out)
    _print_json(summary)
    return 0


def cmd_incremental(args: argparse.Namespace) -> int:
    source = Path(args.source).resolve()
    out = Path(args.out).resolve()
    snapshot_path = out / "source-snapshot.json"
    if not snapshot_path.exists():
        _print_json({"ok": False, "reason": "缺少基线快照，请先执行 inventory"})
        return 1
    baseline = json.loads(snapshot_path.read_text(encoding="utf-8"))
    previous = baseline.get("files") or {}
    if not previous:
        _print_json({"ok": False, "reason": "基线快照不含逐文件哈希，请重新执行 inventory"})
        return 1
    current_rows = scan_inventory(source)
    current = {
        row["relative_path"]: {
            "sha256": row["sha256"],
            "size_bytes": row["size_bytes"],
            "asset_role": row["asset_role"],
        }
        for row in current_rows
    }
    added = [
        {"path": path, **meta}
        for path, meta in sorted(current.items())
        if path not in previous
    ]
    changed = [
        {"path": path, **meta, "previous_sha256": previous[path]["sha256"]}
        for path, meta in sorted(current.items())
        if path in previous and meta["sha256"] != previous[path]["sha256"]
    ]
    removed = [
        {"path": path, **meta}
        for path, meta in sorted(previous.items())
        if path not in current
    ]
    report = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "source_root": source.as_posix(),
        "baseline_frozen_at": baseline.get("frozen_at"),
        "added": added,
        "changed": changed,
        "removed": removed,
        "changed_count": len(added) + len(changed) + len(removed),
        "next_action": (
            "无变化"
            if not (added or changed or removed)
            else "变更必须重新 build、validate、review，经审核后再 import；禁止自动发布"
        ),
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / "incremental-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    with (out / "incremental-report.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["change", "path", "sha256", "size_bytes", "asset_role"])
        writer.writeheader()
        for change, items in (("added", added), ("changed", changed), ("removed", removed)):
            for item in items:
                writer.writerow({"change": change, **item})
    _print_json(report)
    return 0 if not report["changed_count"] else 2


def cmd_build(args: argparse.Namespace) -> int:
    source = Path(args.source).resolve()
    out = Path(args.out).resolve()
    catalog_path = Path(args.catalog).resolve()
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    manifest_path = out / "documents.manifest.json"
    manifest = build_manifest(
        source_root=source,
        catalog=catalog,
        manifest_path=manifest_path,
    )
    write_duplicate_report(manifest, out / "duplicate-report.md")
    issues = validate_manifest(manifest, base_dir=out, source_root=source)
    validation = {
        "validated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "ok": not issues,
        "issues": issues,
        "summary": manifest_summary(manifest),
    }
    (out / "validation-report.json").write_text(
        json.dumps(validation, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    _print_json(validation)
    return 0 if not issues else 1


def cmd_validate(args: argparse.Namespace) -> int:
    manifest_path = Path(args.manifest).resolve()
    manifest = load_manifest(manifest_path)
    source = Path(args.source).resolve() if args.source else Path(manifest["source_root"])
    issues = validate_manifest(manifest, base_dir=manifest_path.parent, source_root=source)
    result = {
        "validated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "ok": not issues,
        "issues": issues,
        "summary": manifest_summary(manifest),
    }
    _print_json(result)
    return 0 if not issues else 1


def cmd_review(args: argparse.Namespace) -> int:
    manifest_path = Path(args.manifest).resolve()
    manifest = load_manifest(manifest_path)
    report = review_content(manifest, manifest_path.parent)
    out = Path(args.out).resolve()
    write_content_review(report, out)
    report["report"] = str(out)
    _print_json(report)
    summary = report["summary"]
    return 0 if summary["sensitive_findings"] == 0 and summary["engineering_pass"] == summary["documents"] else 1


def _write_import_report(rows: list[dict[str, Any]], out: Path) -> Path:
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = out / f"import-report-{timestamp}.csv"
    fields = [
        "school_code",
        "document_key",
        "document_id",
        "version",
        "chunks",
        "characters",
        "status",
        "enabled",
        "reason",
    ]
    out.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    return target


def _write_import_summary(rows: list[dict[str, Any]], manifest: dict[str, Any], out: Path) -> dict[str, Any]:
    summary = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "results": rows,
        "counts": {
            status: sum(1 for row in rows if row.get("status") == status)
            for status in ("created", "skipped", "blocked", "failed")
        },
        "manifest_generated_at": manifest.get("generated_at"),
    }
    (out / "import-summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return summary


async def _import_async(args: argparse.Namespace) -> int:
    from sqlalchemy import select

    from app.db.init_db import init_db
    from app.db.session import session_scope
    from app.models import User

    manifest_path = Path(args.manifest).resolve()
    out = manifest_path.parent
    manifest = load_manifest(manifest_path)
    validation = validate_manifest(
        manifest, base_dir=out, source_root=Path(manifest["source_root"])
    )
    if validation:
        _print_json({"ok": False, "issues": validation})
        return 1

    requested = [code.strip().upper() for code in args.school.split(",") if code.strip()]
    unknown = [code for code in requested if code not in SCHOOLS]
    if unknown:
        _print_json({"ok": False, "reason": f"未知学校代码：{unknown}"})
        return 2

    await init_db()
    rows: list[dict[str, Any]] = []
    async with session_scope() as db:
        operator = (
            await db.execute(select(User).where(User.username == "admin"))
        ).scalars().first()
        for school_code in requested:
            part = await import_manifest_documents(
                db,
                manifest=manifest,
                base_dir=out,
                upload_root=Path(settings.upload_path),
                school_code=school_code,
                target=args.target,
                publish=args.publish,
                operator=operator,
            )
            rows.extend(part)

    report = _write_import_report(rows, out)
    summary = _write_import_summary(rows, manifest, out)
    summary["report"] = str(report)
    _print_json(summary)
    return 0 if summary["counts"]["failed"] == 0 and summary["counts"]["blocked"] == 0 else 1


def cmd_import(args: argparse.Namespace) -> int:
    return asyncio.run(_import_async(args))


async def _retrieve_for_school(
    db: Any,
    *,
    school_id: Any,
    campus_id: Any,
    query: str,
    top_k: int,
) -> list[Any]:
    from app.rag.retriever import retrieve

    hits, _stats = await retrieve(
        db,
        query,
        school_id,
        campus_id,
        top_k=max(top_k * 3, 12),
        rerank_top_n=top_k,
        apply_threshold=False,
    )
    return hits


async def _verify_async(args: argparse.Namespace) -> int:
    from sqlalchemy import select

    from app.db.init_db import init_db
    from app.db.session import session_scope
    from app.models import Campus, School

    manifest_path = Path(args.manifest).resolve()
    manifest = load_manifest(manifest_path)
    qa_path = Path(args.questions).resolve()
    qa = json.loads(qa_path.read_text(encoding="utf-8"))
    school_code = args.school.upper()
    expected_school = SCHOOLS.get(school_code)
    if expected_school is None:
        _print_json({"ok": False, "reason": f"未知学校代码 {school_code}"})
        return 2

    total = 0
    passed = 0
    rows: list[dict[str, Any]] = []
    isolation_ok = True
    await init_db()
    async with session_scope() as db:
        school = (
            await db.execute(select(School).where(School.code == school_code))
        ).scalar_one_or_none()
        if school is None:
            _print_json({"ok": False, "reason": "目标学校不存在，无法验证"})
            return 1
        campus = (
            await db.execute(
                select(Campus)
                .where(Campus.school_id == school.id)
                .order_by(Campus.is_main.desc(), Campus.sort_order, Campus.name)
            )
        ).scalars().first()
        if campus is None:
            _print_json({"ok": False, "reason": "目标学校没有可用校区"})
            return 1

        doc_titles = {
            doc["document_key"]: doc["title"]
            for doc in manifest["documents"]
            if doc["school_code"] == school_code
        }
        for item in qa.get("questions", []):
            total += 1
            hits = await _retrieve_for_school(
                db,
                school_id=school.id,
                campus_id=campus.id,
                query=item["question"],
                top_k=args.top_k,
            )
            expected_title = doc_titles.get(item["expected_doc"], "")
            expected_hits = [hit for hit in hits if hit.document_title == expected_title]
            combined = "\n".join(hit.content for hit in expected_hits)
            terms = item.get("expected_terms", [])
            matched = [term for term in terms if term in combined]
            cited = bool(expected_hits)
            passed_item = cited and len(matched) == len(terms)
            passed += int(passed_item)
            rows.append(
                {
                    "id": item["id"],
                    "question": item["question"],
                    "expected_doc": item["expected_doc"],
                    "expected_terms": " | ".join(terms),
                    "matched_terms": " | ".join(matched),
                    "citation": expected_hits[0].document_title if expected_hits else "",
                    "top_score": round(expected_hits[0].rerank_score, 4) if expected_hits else 0,
                    "result": "PASS" if passed_item else "FAIL",
                }
            )

        # 跨校隔离：在一所未接入本批文档的学校检索，不得出现目标学校标题。
        other = (
            await db.execute(
                select(School).where(School.id != school.id, School.code != "EVAL")
            )
        ).scalars().first()
        if other is not None:
            other_campus = (
                await db.execute(
                    select(Campus)
                    .where(Campus.school_id == other.id)
                    .order_by(Campus.is_main.desc(), Campus.sort_order, Campus.name)
                )
            ).scalars().first()
            if other_campus is not None:
                for item in qa.get("questions", [])[:3]:
                    hits = await _retrieve_for_school(
                        db,
                        school_id=other.id,
                        campus_id=other_campus.id,
                        query=item["question"],
                        top_k=args.top_k,
                    )
                    leaked = [hit for hit in hits if hit.document_title in doc_titles.values()]
                    if leaked:
                        isolation_ok = False

    out = manifest_path.parent
    report_path = out / "qa-report.csv"
    with report_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=[
                "id",
                "question",
                "expected_doc",
                "expected_terms",
                "matched_terms",
                "citation",
                "top_score",
                "result",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)
    result = {
        "checked_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "school_code": school_code,
        "questions": total,
        "passed": passed,
        "failed": total - passed,
        "pass_rate": round(passed / total, 4) if total else 0,
        "cross_school_isolation": "PASS" if isolation_ok else "FAIL",
        "report": str(report_path),
        "rows": rows,
    }
    (out / "qa-report.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    _print_json(result)
    return 0 if total and passed == total and isolation_ok else 1


def cmd_verify(args: argparse.Namespace) -> int:
    return asyncio.run(_verify_async(args))


async def _status_async(args: argparse.Namespace) -> int:
    from sqlalchemy import func, select

    from app.db.init_db import init_db
    from app.db.session import session_scope
    from app.models import KbChunk, KbDocument, School

    await init_db()
    async with session_scope() as db:
        school = (
            await db.execute(select(School).where(School.code == args.school.upper()))
        ).scalar_one_or_none()
        if school is None:
            _print_json({"ok": False, "reason": "学校不存在"})
            return 1
        docs = (
            await db.execute(
                select(KbDocument)
                .where(KbDocument.school_id == school.id)
                .order_by(KbDocument.version, KbDocument.title)
            )
        ).scalars().all()
        chunk_count = int(
            (
                await db.execute(
                    select(func.count())
                    .select_from(KbChunk)
                    .where(KbChunk.school_id == school.id)
                )
            ).scalar_one()
        )
    result = {
        "school_code": school.code,
        "school_name": school.name,
        "chunk_count": chunk_count,
        "documents": [
            {
                "title": doc.title,
                "category": doc.category,
                "status": doc.status,
                "enabled": doc.is_enabled,
                "version": doc.version,
                "chunks": doc.chunk_count,
                "characters": doc.char_count,
                "source_url": doc.source_url,
            }
            for doc in docs
        ],
    }
    _print_json(result)
    return 0 if docs else 1


def cmd_status(args: argparse.Namespace) -> int:
    return asyncio.run(_status_async(args))


async def _mapping_async(args: argparse.Namespace) -> int:
    from sqlalchemy import select

    from app.db.init_db import init_db
    from app.db.session import session_scope
    from app.models import Campus, KbDocument, School

    manifest_path = Path(args.manifest).resolve()
    manifest = load_manifest(manifest_path)
    expected_by_school: dict[str, list[dict[str, Any]]] = {}
    for doc in manifest["documents"]:
        expected_by_school.setdefault(doc["school_code"], []).append(doc)

    rows: list[dict[str, Any]] = []
    await init_db()
    async with session_scope() as db:
        for code, expected in sorted(expected_by_school.items()):
            school = (
                await db.execute(select(School).where(School.code == code))
            ).scalar_one_or_none()
            campus = None
            docs: list[KbDocument] = []
            if school is not None:
                campus = (
                    await db.execute(
                        select(Campus)
                        .where(Campus.school_id == school.id)
                        .order_by(Campus.is_main.desc(), Campus.sort_order, Campus.name)
                    )
                ).scalars().first()
                docs = (
                    await db.execute(
                        select(KbDocument).where(KbDocument.school_id == school.id)
                    )
                ).scalars().all()
            expected_titles = {doc["title"] for doc in expected}
            imported = [doc for doc in docs if doc.title in expected_titles]
            active = [doc for doc in imported if doc.is_enabled and doc.status == "ready"]
            if school is None:
                status = "blocked_school_not_provisioned"
                reason = "目标学校未建立"
            elif campus is None:
                status = "blocked_campus_missing"
                reason = "目标学校没有可用校区"
            elif len(active) == len(expected):
                status = "staging_ready_production_review_pending"
                reason = "试导可检索；生产发布待学校审核"
            else:
                status = "staging_not_imported"
                reason = "文档尚未导入或未启用"
            rows.append(
                {
                    "school_code": code,
                    "school_name": SCHOOLS[code]["name"],
                    "school_exists": school is not None,
                    "campus": campus.name if campus else "",
                    "expected_documents": len(expected),
                    "imported_documents": len(imported),
                    "active_ready_documents": len(active),
                    "status": status,
                    "reason": reason,
                }
            )

    out = manifest_path.parent / "school-mapping-report.json"
    out.write_text(
        json.dumps(
            {
                "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
                "rows": rows,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    csv_path = manifest_path.parent / "school-mapping-report.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    _print_json({"report": str(out), "rows": rows})
    return 0 if all(row["status"].startswith("staging_ready") for row in rows) else 1


def cmd_mapping(args: argparse.Namespace) -> int:
    return asyncio.run(_mapping_async(args))


def cmd_check_backup(args: argparse.Namespace) -> int:
    """对 SQLite 备份做完整性检查与业务行数对账。"""
    import sqlite3

    backup = Path(args.backup).resolve()
    live = Path(args.live).resolve()
    if not backup.exists() or not live.exists():
        _print_json({"ok": False, "reason": "备份或现网数据库不存在"})
        return 1

    def inspect(path: Path) -> dict[str, Any]:
        conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
        try:
            integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
            counts = {
                table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                for table in ("schools", "campuses", "kb_documents", "kb_chunks")
            }
            return {"integrity": integrity, "counts": counts}
        finally:
            conn.close()

    backup_state = inspect(backup)
    live_state = inspect(live)
    ok = (
        backup_state["integrity"] == "ok"
        and backup_state["counts"]["schools"] == live_state["counts"]["schools"]
        and backup_state["counts"]["campuses"] == live_state["counts"]["campuses"]
    )
    result = {
        "checked_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "backup": str(backup),
        "live": str(live),
        "backup_state": backup_state,
        "live_state": live_state,
        "ok": ok,
        "note": "恢复演练在只读副本上执行，不覆盖现网数据库。",
    }
    (Path(args.out).resolve()).write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    _print_json(result)
    return 0 if ok else 1


async def _checklist_async(args: argparse.Namespace) -> int:
    """生成逐文档验收清单，并读取数据库与 QA 结果回填。"""
    from sqlalchemy import select

    from app.db.init_db import init_db
    from app.db.session import session_scope
    from app.models import Campus, KbDocument, School

    manifest_path = Path(args.manifest).resolve()
    manifest = load_manifest(manifest_path)
    docs = manifest.get("documents", [])
    qa_path = manifest_path.parent / "qa-report.json"
    qa_by_school: dict[str, bool] = {}
    if qa_path.exists():
        qa = json.loads(qa_path.read_text(encoding="utf-8"))
        qa_by_school[qa.get("school_code", "")] = (
            qa.get("failed", 1) == 0 and qa.get("cross_school_isolation") == "PASS"
        )

    rows: list[dict[str, Any]] = []
    await init_db()
    async with session_scope() as db:
        for doc in docs:
            school_code = doc["school_code"]
            school = (
                await db.execute(select(School).where(School.code == school_code))
            ).scalar_one_or_none()
            campus = None
            found = None
            if school is not None:
                campus = (
                    await db.execute(
                        select(Campus)
                        .where(Campus.school_id == school.id)
                        .order_by(Campus.is_main.desc(), Campus.sort_order, Campus.name)
                    )
                ).scalars().first()
                found = (
                    await db.execute(
                        select(KbDocument)
                        .where(
                            KbDocument.school_id == school.id,
                            KbDocument.title == doc["title"],
                        )
                        .order_by(KbDocument.version.desc())
                    )
                ).scalars().first()
            imported = found is not None
            index_ready = bool(found and found.status == "ready" and found.chunk_count > 0)
            active = bool(found and found.is_enabled)
            review = doc.get("review") or {}
            release = doc.get("release") or {}
            rows.append(
                {
                    "school_code": school_code,
                    "school_name": doc["school_name"],
                    "document_key": doc["document_key"],
                    "category": doc["category"],
                    "source_verified": "PASS" if doc.get("source_url") else "FAIL",
                    "metadata_verified": "PASS" if doc.get("tags") else "FAIL",
                    "school_mapped": "PASS" if school and campus else "BLOCKED",
                    "school_reviewed": "PASS" if review.get("school_reviewed") else "PENDING",
                    "staging_approved": "PASS" if release.get("staging_approved") else "FAIL",
                    "production_approved": "PASS" if release.get("production_approved") else "PENDING",
                    "imported": "PASS" if imported else ("BLOCKED" if not school else "PENDING"),
                    "index_ready": "PASS" if index_ready else ("BLOCKED" if not school else "PENDING"),
                    "active": "PASS" if active else ("BLOCKED" if not school else "PENDING"),
                    "qa_verified": (
                        "PASS"
                        if qa_by_school.get(school_code)
                        else ("BLOCKED" if not school else "PENDING")
                    ),
                    "ocr_coverage": (
                        "WARN"
                        if (doc.get("quality") or {}).get("ocr_recommended")
                        else "PASS"
                    ),
                    "document_id": str(found.id) if found else "",
                    "version": found.version if found else "",
                    "chunks": found.chunk_count if found else 0,
                }
            )
    out = Path(args.out).resolve()
    fields = list(rows[0].keys()) if rows else ["school_code"]
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    summary = {
        "checklist": str(out),
        "rows": len(rows),
        "school_mapped": sum(1 for row in rows if row["school_mapped"] == "PASS"),
        "imported": sum(1 for row in rows if row["imported"] == "PASS"),
        "active": sum(1 for row in rows if row["active"] == "PASS"),
        "production_approved": sum(1 for row in rows if row["production_approved"] == "PASS"),
        "ocr_warnings": sum(1 for row in rows if row["ocr_coverage"] == "WARN"),
    }
    _print_json(summary)
    return 0 if summary["active"] == summary["rows"] else 1


def cmd_checklist(args: argparse.Namespace) -> int:
    return asyncio.run(_checklist_async(args))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="高校迎新知识库接入工具")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("inventory", help="生成逐文件清单与源目录快照")
    p.add_argument("--source", default=str(DEFAULT_SOURCE))
    p.add_argument("--out", default=str(DEFAULT_DATA))
    p.set_defaults(func=cmd_inventory)

    p = sub.add_parser("incremental", help="对比源目录基线，输出新增/变更/删除清单")
    p.add_argument("--source", default=str(DEFAULT_SOURCE))
    p.add_argument("--out", default=str(DEFAULT_DATA))
    p.set_defaults(func=cmd_incremental)

    p = sub.add_parser("build", help="清洗正文并生成 manifest")
    p.add_argument("--source", default=str(DEFAULT_SOURCE))
    p.add_argument("--out", default=str(DEFAULT_DATA))
    p.add_argument("--catalog", default=str(DEFAULT_DATA / "catalog.json"))
    p.set_defaults(func=cmd_build)

    p = sub.add_parser("validate", help="校验 manifest、来源与规范稿")
    p.add_argument("--manifest", default=str(DEFAULT_DATA / "documents.manifest.json"))
    p.add_argument("--source", default=None)
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser("review", help="执行元数据、来源和敏感信息体检")
    p.add_argument("--manifest", default=str(DEFAULT_DATA / "documents.manifest.json"))
    p.add_argument("--out", default=str(DEFAULT_DATA / "content-review.json"))
    p.set_defaults(func=cmd_review)

    p = sub.add_parser("import", help="按学校导入并建立索引")
    p.add_argument("--manifest", default=str(DEFAULT_DATA / "documents.manifest.json"))
    p.add_argument("--school", required=True)
    p.add_argument("--target", choices=["staging", "production"], default="staging")
    p.add_argument("--publish", action="store_true", help="索引成功后启用文档")
    p.set_defaults(func=cmd_import)

    p = sub.add_parser("verify", help="运行高频问答、引用和跨校隔离检查")
    p.add_argument("--manifest", default=str(DEFAULT_DATA / "documents.manifest.json"))
    p.add_argument("--school", required=True)
    p.add_argument("--questions", default=str(DEFAULT_DATA / "qa" / "qztc-2026.json"))
    p.add_argument("--top-k", type=int, default=8)
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser("status", help="查看目标学校知识文档与切片状态")
    p.add_argument("--school", required=True)
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("mapping", help="核对七校建校、导入与启用状态")
    p.add_argument("--manifest", default=str(DEFAULT_DATA / "documents.manifest.json"))
    p.set_defaults(func=cmd_mapping)

    p = sub.add_parser("check-backup", help="校验 SQLite 备份完整性与基线行数")
    p.add_argument("--backup", required=True)
    p.add_argument("--live", default=str(BACKEND_ROOT / "data" / "fresh_rag.db"))
    p.add_argument("--out", default=str(DEFAULT_DATA / "backup-check.json"))
    p.set_defaults(func=cmd_check_backup)

    p = sub.add_parser("checklist", help="生成逐文档验收清单")
    p.add_argument("--manifest", default=str(DEFAULT_DATA / "documents.manifest.json"))
    p.add_argument("--out", default=str(DEFAULT_DATA / "acceptance-checklist.csv"))
    p.set_defaults(func=cmd_checklist)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
