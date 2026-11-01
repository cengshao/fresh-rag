"""可用性测试：任务清单记录表 + SUS 计分。

用法：
    python scripts/usability.py --sheet usability.csv   # 生成空白记录表
    python scripts/usability.py --score usability.csv   # 计算完成率与 SUS

记录表列：tester,t1_ok,t1_sec,t2_ok,t2_sec,...,sus_1..sus_10
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

TASKS = [
    ("t1", "选择自己的学校"),
    ("t2", "学号+初始密码登录"),
    ("t3", "填写并提交信息确认"),
    ("t4", "上传两份材料"),
    ("t5", "选择宿舍床位"),
    ("t6", "打开电子报到单"),
]

SUS_QUESTIONS = [
    "我愿意经常使用这个系统",
    "我觉得系统没有必要这么复杂",
    "我认为系统容易使用",
    "我需要技术人员帮助才能用起来",
    "我觉得系统的各项功能整合得很好",
    "我认为系统里有很多不一致的地方",
    "我认为大多数人能很快学会使用",
    "我觉得系统用起来很麻烦",
    "我对使用系统很有信心",
    "我需要先学很多东西才能上手",
]


def make_sheet(path: Path, count: int = 10) -> None:
    header = ["tester"]
    for key, _ in TASKS:
        header += [f"{key}_ok", f"{key}_sec"]
    header += [f"sus_{i + 1}" for i in range(10)]

    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        for i in range(1, count + 1):
            writer.writerow([f"T{i}"] + [""] * (len(header) - 1))
    print(f"已生成 {path}（{count} 位测试者）")
    print("任务说明：")
    for key, label in TASKS:
        print(f"  {key}: {label}")


def score(path: Path, min_testers: int = 10) -> tuple[str, bool]:
    """计分并返回 (报告文本, 是否满足真人样本门槛)。

    模拟数据（文件名含 simulated）或样本不足一律拒绝，避免冒充论文数据。
    """
    if "simulated" in path.stem.lower():
        text = "拒绝计分：文件名包含 simulated，模拟数据不得用于论文或答辩"
        print(text)
        return text, False
    rows = list(csv.DictReader(path.open(encoding="utf-8-sig")))
    if not rows:
        return "记录表为空", False

    done_total = 0
    done_slots = 0
    durations: dict[str, list[float]] = {k: [] for k, _ in TASKS}

    for row in rows:
        for key, _ in TASKS:
            done_slots += 1
            if str(row.get(f"{key}_ok", "")).strip() in ("1", "y", "Y", "是", "true"):
                done_total += 1
            try:
                sec = float(row.get(f"{key}_sec", "") or 0)
                if sec > 0:
                    durations[key].append(sec)
            except ValueError:
                pass

    sus_scores: list[float] = []
    for row in rows:
        vals = []
        for i in range(10):
            try:
                vals.append(int(row.get(f"sus_{i + 1}", "") or 0))
            except ValueError:
                vals.append(0)
        if all(1 <= v <= 5 for v in vals):
            raw = sum(v - 1 if i % 2 == 0 else 5 - v for i, v in enumerate(vals))
            sus_scores.append(raw * 2.5)

    lines = [
        f"测试人数        : {len(rows)}（要求 ≥ {min_testers}）",
        f"任务完成率      : {done_total}/{done_slots} = {done_total / max(done_slots, 1):.1%}",
        "各任务平均耗时（秒）：",
    ]
    for key, label in TASKS:
        vals = durations[key]
        avg = sum(vals) / len(vals) if vals else 0
        lines.append(f"  {key} {label:<16} {avg:6.1f}")
    if sus_scores:
        lines.append(
            f"SUS 平均分      : {sum(sus_scores) / len(sus_scores):.1f}（基准 68，优秀 ≥80）"
        )
    else:
        lines.append("SUS 未填写完整，无法计分")

    enough = len(rows) >= min_testers
    if not enough:
        lines.append(f"样本不足：仅 {len(rows)} 人，未达 {min_testers} 人，结果不得写入论文或答辩材料")
    text = "\n".join(lines)
    print(text)
    return text, enough and bool(sus_scores)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sheet", default="", help="生成空白记录表到该路径")
    parser.add_argument("--score", default="", help="对已有记录表计分")
    parser.add_argument("--out", default="", help="把计分结果写入文本文件")
    parser.add_argument("--count", type=int, default=10)
    parser.add_argument("--min-testers", type=int, default=10, help="计分所需的真人样本下限")
    args = parser.parse_args()

    status = 0
    if args.sheet:
        make_sheet(Path(args.sheet), args.count)
    if args.score:
        text, ok = score(Path(args.score), args.min_testers)
        if args.out:
            out = Path(args.out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(text + "\n", encoding="utf-8")
            print(f"已写入 {out}")
        if not ok:
            status = 2
    if not args.sheet and not args.score:
        parser.print_help()
    return status


if __name__ == "__main__":
    raise SystemExit(main())
