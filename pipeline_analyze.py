#!/usr/bin/env python3
"""管道第3节 · 情感/话题分析标注

输入契约：pipeline/data/<project>/clean/<platform>.json (第2节产出) + project.json
输出契约：pipeline/data/<project>/analyzed/<platform>.json

工作模式：
  --export  导出待标注的批次文本文件（供 WorkBuddy 对话内逐批分析）
  --import-file <path>  导入标注结果 JSON 写回 analyzed/
  --stats  查看当前标注进度

每条输出新增字段：_sentiment / _topic_type / _viewpoint / _category
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

PIPELINE_ROOT = Path(__file__).resolve().parent
BATCH_SIZE = 20  # 每批导出条数


def load_project(project_id: str) -> dict:
    path = PIPELINE_ROOT / "projects" / f"{project_id}.project.json"
    return json.loads(path.read_text(encoding="utf-8"))


def get_all_clean_items(project_id: str) -> list[dict]:
    """加载所有平台的 clean 数据，附带平台和原始索引。"""
    clean_dir = PIPELINE_ROOT / "data" / project_id / "clean"
    items = []
    for f in sorted(clean_dir.glob("*.json")):
        if f.name.startswith("_"):
            continue
        data = json.loads(f.read_text(encoding="utf-8"))
        for i, x in enumerate(data):
            x["_platform_file"] = f.stem
            x["_idx"] = i
            items.append(x)
    return items


def item_text(x: dict) -> str:
    return (x.get("title") or x.get("content") or x.get("threadTitle") or x.get("summary") or "").strip()


def export_batches(project_id: str, project: dict):
    """导出待标注批次 → pipeline/data/<pid>/analyze_batches/"""
    items = get_all_clean_items(project_id)
    # 过滤已标注的
    pending = [x for x in items if not x.get("_sentiment")]
    if not pending:
        print("✓ 全部已标注，无需导出")
        return

    topic_types = project.get("topic_types", [])
    out_dir = PIPELINE_ROOT / "data" / project_id / "analyze_batches"
    out_dir.mkdir(parents=True, exist_ok=True)

    # Prompt 模板（给对话模型看的指令）
    prompt_header = f"""请对以下帖子逐条标注三个维度，用 JSON 数组输出（每条一个对象）：
- sentiment: 正面/负面/中性
- topic_type: 从以下选一个 → {topic_types}
- viewpoint: 一句话概括该帖的核心观点/在说什么（15字以内）

项目背景：奥星热浪是腾讯光子研发的休闲派对+搜打撤手游，核心玩法"来财行动"，梗文化运营。

输出格式示例：
[
  {{"id": 0, "sentiment": "正面", "topic_type": "游戏玩法", "viewpoint": "称赞搜打撤玩法有趣"}},
  ...
]

以下是本批 {{count}} 条帖子：
"""

    batch_num = 0
    for i in range(0, len(pending), BATCH_SIZE):
        batch = pending[i:i + BATCH_SIZE]
        batch_num += 1
        lines = []
        for j, x in enumerate(batch):
            text = item_text(x)[:200]
            plat = x.get("platform", x.get("_platform_file", ""))
            author = x.get("userName") or x.get("author") or ""
            lines.append(f"[{j}] [{plat}] @{author}: {text}")

        content = prompt_header.replace("{{count}}", str(len(batch))) + "\n".join(lines)
        batch_file = out_dir / f"batch_{batch_num:03d}.txt"
        batch_file.write_text(content, encoding="utf-8")

    print(f"导出 {batch_num} 个批次（每批≤{BATCH_SIZE}条），共 {len(pending)} 条待标注")
    print(f"批次文件: {out_dir}/batch_001.txt ~ batch_{batch_num:03d}.txt")
    print(f"\n使用方式：把每个 batch_xxx.txt 的内容粘贴给 WorkBuddy，它会返回 JSON 数组。")
    print(f"然后用 --import-file 导入结果。")


def import_results(project_id: str, result_file: str):
    """导入标注结果，写入 analyzed/ 目录。"""
    results = json.loads(Path(result_file).read_text(encoding="utf-8"))
    if not isinstance(results, list):
        raise SystemExit("导入文件应为 JSON 数组")

    # 加载所有 clean 数据并写入标注
    clean_dir = PIPELINE_ROOT / "data" / project_id / "clean"
    analyzed_dir = PIPELINE_ROOT / "data" / project_id / "analyzed"
    analyzed_dir.mkdir(parents=True, exist_ok=True)

    # 按平台分组加载
    all_items = []
    platform_data = {}
    for f in sorted(clean_dir.glob("*.json")):
        if f.name.startswith("_"):
            continue
        data = json.loads(f.read_text(encoding="utf-8"))
        platform_data[f.stem] = data
        all_items.extend(data)

    # 按顺序对应写入标注
    for r in results:
        idx = r.get("id")
        if idx is not None and idx < len(all_items):
            item = all_items[idx]
            item["_sentiment"] = r.get("sentiment", "中性")
            item["_topic_type"] = r.get("topic_type", "")
            item["_viewpoint"] = r.get("viewpoint", "")
            item["_category"] = "手游"  # 奥星热浪固定

    # 写入 analyzed/
    offset = 0
    for plat, data in platform_data.items():
        (analyzed_dir / f"{plat}.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"✓ 导入 {len(results)} 条标注 → {analyzed_dir}")


def show_stats(project_id: str):
    """显示标注进度。"""
    items = get_all_clean_items(project_id)
    done = sum(1 for x in items if x.get("_sentiment"))
    print(f"标注进度: {done}/{len(items)} ({round(done/len(items)*100) if items else 0}%)")
    if done < len(items):
        print(f"待标注: {len(items) - done} 条")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True)
    ap.add_argument("--export", action="store_true", help="导出待标注批次")
    ap.add_argument("--import-file", help="导入标注结果JSON")
    ap.add_argument("--stats", action="store_true")
    args = ap.parse_args()

    project = load_project(args.project)

    if args.export:
        export_batches(args.project, project)
    elif args.import_file:
        import_results(args.project, args.import_file)
    elif args.stats:
        show_stats(args.project)
    else:
        print("请指定 --export / --import-file / --stats")


if __name__ == "__main__":
    main()
