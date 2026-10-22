"""构建评测语料库：把 10 所学校的报到指南汇总到独立的 EVAL 学校下。

为什么要单独建一所评测校：
1. 真实学校只有 1 份指南（约 8 个切片），召回率会恒为 100%，消融实验看不出差异；
2. 把 10 份指南（约 15k 字）放在同一 KB 下，检索才有区分度；
3. 不与真实学校数据混在一起，避免污染演示与生产。

用法：python scripts/build_eval_corpus.py
"""

from __future__ import annotations

import asyncio
import csv
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select

from app.core.config import settings
from app.db.init_db import init_db
from app.db.session import session_scope
from app.models import KbDocument, School, User
from app.rag.indexer import index_document
from app.schemas.school import SchoolCampusIn, SchoolCreate
from app.services.provision import create_school

ROOT = Path(__file__).resolve().parents[2] / "datasets" / "schools"
CODE = "EVAL"


def _faq_text(school_dir: Path) -> str:
    path = school_dir / "faqs.csv"
    if not path.exists():
        return ""
    rows = list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8-sig"))))
    if not rows:
        return ""
    lines = ["## 常见问题"]
    for row in rows:
        lines.append(f"- {row.get('question', '').strip()}：{row.get('answer', '').strip()}")
    return "\n".join(lines)


async def main() -> int:
    await init_db()
    async with session_scope() as db:
        operator = (await db.execute(select(User).where(User.username == "admin"))).scalar_one()
        school = (await db.execute(select(School).where(School.code == CODE))).scalar_one_or_none()
        if school is None:
            info = await create_school(
                db,
                SchoolCreate(
                    name="评测语料库（勿删）", code=CODE, short_name="评测",
                    intro="仅用于 RAG 评测，汇总各校公开报到指南。",
                    status="archived", init_mode="blank",
                    campuses=[SchoolCampusIn(name="主校区", code="MAIN",
                                             longitude=118.6, latitude=24.8)],
                ),
                operator=operator,
            )
            school = await db.get(School, __import__("uuid").UUID(info["school_id"]))
            print(f"已创建评测校 {CODE}")

        campus_id = (await db.execute(
            select(School).where(School.code == CODE)
        )).scalar_one()
        from app.models import Campus

        campus = (await db.execute(select(Campus).where(Campus.school_id == campus_id.id))).scalars().first()

        created = 0
        for child in sorted(ROOT.iterdir()):
            if not child.is_dir() or child.name == "tools":
                continue
            meta_file = child / "meta.json"
            if not meta_file.exists():
                continue
            import json

            meta = json.loads(meta_file.read_text(encoding="utf-8"))
            guide = child / "guide.md"
            if not guide.exists():
                continue

            title = f"{meta['name']}新生报到指南（公开信息整理）"
            exists = (await db.execute(
                select(KbDocument).where(KbDocument.school_id == campus_id.id, KbDocument.title == title)
            )).scalars().first()
            if exists is not None:
                continue

            body = guide.read_text(encoding="utf-8") + "\n\n" + _faq_text(child)
            rel = Path("kb") / CODE.lower() / f"{meta['code'].lower()}.md"
            abs_path = Path(settings.upload_path) / rel
            abs_path.parent.mkdir(parents=True, exist_ok=True)
            abs_path.write_text(body, encoding="utf-8")

            doc = KbDocument(
                school_id=campus_id.id, campus_id=campus.id, title=title,
                category="报到流程", file_name=f"{meta['code'].lower()}.md",
                file_path=str(abs_path), file_type="md", status="pending",
                char_count=len(body), is_enabled=True,
            )
            db.add(doc)
            await db.flush()
            created += 1

        await db.commit()
        print(f"新增文档 {created} 份")

        docs = (await db.execute(
            select(KbDocument).where(KbDocument.school_id == campus_id.id)
        )).scalars().all()
        print(f"评测校共 {len(docs)} 份文档")

    for doc in docs:
        if doc.status != "ready":
            result = await index_document(doc.id, force=True)
            print(f"索引 {doc.title[:24]}: {result.get('status')} chunks={result.get('chunks', '-')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
