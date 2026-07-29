#!/usr/bin/env python3
"""管道第2节 · 清洗过滤

输入契约：pipeline/data/<project>/raw/<platform>.json  (第1节产出) + project.json
处理：四道关 —— ① hard 排除  ② require_anchor 保护  ③ 相关性判断  ④ 去重 + spam
输出契约：pipeline/data/<project>/clean/<platform>.json + _clean_report.json

设计原则（与管道契约一致）：不硬编码任何项目信息，全部规则从 project.json 读。
用法：
  python3 pipeline_clean.py --project aoxing
  python3 pipeline_clean.py --project aoxing --platform tieba   # 单平台
"""
from __future__ import annotations

import argparse
import json
import re
import re
from datetime import datetime
from pathlib import Path

PIPELINE_ROOT = Path(__file__).resolve().parent

# 各平台用于「相关性/噪声判断」的文本字段（合并成一个 blob）
TEXT_FIELDS = ["title", "content", "summary", "threadTitle", "forumName", "userName", "author", "desc"]
# 统一去重键：优先各平台的原生 id，其次 postUrl
ID_FIELDS = ["awemeId", "photoId", "noteId", "postUrl", "videoUrl", "threadUrl"]


def load_project(project_id: str) -> dict:
    path = PIPELINE_ROOT / "projects" / f"{project_id}.project.json"
    if not path.exists():
        raise SystemExit(f"[错误] 找不到项目画像: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def text_of(item: dict) -> str:
    return " ".join(str(item.get(k, "") or "") for k in TEXT_FIELDS)


def dedup_key(item: dict) -> str:
    for k in ID_FIELDS:
        v = item.get(k)
        if v:
            return f"{item.get('platform','')}::{v}"
    # 兜底：内容指纹
    return f"{item.get('platform','')}::" + text_of(item)[:80]


def build_rules(project: dict):
    """把 project.json 的相关性规则编译成判定函数用的结构。"""
    excludes = project.get("excludes", {})
    hard = [h.lower() for h in excludes.get("hard", [])]
    spam = [s.lower() for s in excludes.get("spam", [])]
    require_anchor = [x["term"] for x in excludes.get("require_anchor", [])]
    anchors = project.get("anchors", [])
    # 组合锚点：这些词单独不算锚点，必须与 combo_with 中任一词同现才算命中
    combo = project.get("anchors_combo", {})
    combo_with = combo.get("combo_with", [])
    combo_terms = [x["term"] for x in combo.get("terms", [])]
    return {
        "hard": hard, "spam": spam, "require_anchor": require_anchor,
        "anchors": anchors, "combo_with": combo_with, "combo_terms": combo_terms,
    }


def has_anchor_hit(blob: str, rules: dict) -> bool:
    """相关性核心判定：命中纯锚点，或命中「组合锚点 + 主IP词同现」。"""
    if any(a in blob for a in rules["anchors"]):
        return True
    if rules.get("combo_terms") and rules.get("combo_with"):
        if any(c in blob for c in rules["combo_terms"]) and any(w in blob for w in rules["combo_with"]):
            return True
    return False


def classify(item: dict, rules: dict) -> tuple[bool, str]:
    """返回 (是否保留, 原因)。原因用于统计各关卡淘汰量。

    相关性只认锚点（纯锚点 + 组合锚点），不再用宽泛 keyword term 兜底——
    因为 term 兜底恰是噪声来源（如'股东品鉴''哈基高测试'会放行白酒/趣味测试帖）。
    """
    # 关⓪：数据质量关 —— 标题/内容为纯数字、乱码、采集器UI残留的直接剔除
    title = (item.get("title") or item.get("content") or item.get("threadTitle") or "").strip()
    if not title or len(title) < 4:
        return False, "quality:too_short"
    if re.match(r'^[\d.:/ 万]+$', title):
        return False, "quality:numeric_only"
    if "稍后再看" in title or "反馈成功平台" in title:
        return False, "quality:ui_noise"

    blob = text_of(item)
    low = blob.lower()

    # 关①：hard 排除（无条件剔除）
    for h in rules["hard"]:
        if h and h in low:
            return False, f"hard:{h}"

    # 关②：spam 广告特征
    for s in rules["spam"]:
        if s and s in low:
            return False, f"spam:{s}"

    has_anchor = has_anchor_hit(blob, rules)

    # 关③：require_anchor 保护 —— 命中歧义词但无任何锚点 → 剔除
    for r in rules["require_anchor"]:
        if r in blob and not has_anchor:
            return False, f"require_anchor:{r}"

    # 关④：相关性 —— 必须命中锚点（纯锚点或组合锚点）
    if has_anchor:
        return True, "anchor"
    return False, "irrelevant"


def clean_platform(project_id: str, platform: str, rules: dict, raw_dir: Path, clean_dir: Path) -> dict:
    raw_file = raw_dir / f"{platform}.json"
    if not raw_file.exists():
        return {"platform": platform, "raw": 0, "kept": 0, "note": "无raw文件"}
    data = json.loads(raw_file.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        data = []

    kept, drops = [], {}
    seen = set()
    dup = 0
    for item in data:
        if not isinstance(item, dict):
            continue
        keep, reason = classify(item, rules)
        if not keep:
            drops[reason] = drops.get(reason, 0) + 1
            continue
        # 去重（保留先出现的）
        k = dedup_key(item)
        if k in seen:
            dup += 1
            continue
        seen.add(k)
        item["_clean_reason"] = reason
        kept.append(item)

    clean_dir.mkdir(parents=True, exist_ok=True)
    (clean_dir / f"{platform}.json").write_text(
        json.dumps(kept, ensure_ascii=False, indent=2), encoding="utf-8")

    # 统计淘汰归因
    drop_summary = {"去重": dup}
    hard_n = sum(v for k, v in drops.items() if k.startswith("hard"))
    spam_n = sum(v for k, v in drops.items() if k.startswith("spam"))
    ra_n = sum(v for k, v in drops.items() if k.startswith("require_anchor"))
    irr_n = drops.get("irrelevant", 0)
    return {
        "platform": platform,
        "raw": len(data),
        "kept": len(kept),
        "dropped": len(data) - len(kept),
        "drop_detail": {
            "hard排除": hard_n, "spam广告": spam_n,
            "歧义词无锚点": ra_n, "不相关": irr_n, "去重": dup,
        },
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True)
    ap.add_argument("--platform", help="只清洗单个平台（默认全部）")
    args = ap.parse_args()

    project = load_project(args.project)
    rules = build_rules(project)
    project_id = project["meta"]["project_id"]
    platforms = [args.platform] if args.platform else project.get("platforms", [])

    data_root = PIPELINE_ROOT / "data" / project_id
    raw_dir = data_root / "raw"
    clean_dir = data_root / "clean"

    print(f"项目: {project['meta'].get('name', project_id)} ({project_id})")
    print(f"清洗平台: {platforms}")
    print(f"规则: hard={len(rules['hard'])}词 anchors={len(rules['anchors'])} "
          f"combo_terms={len(rules.get('combo_terms',[]))} require_anchor={rules['require_anchor']}")
    print("=" * 60)

    reports = []
    total_raw = total_kept = 0
    for p in platforms:
        r = clean_platform(project_id, p, rules, raw_dir, clean_dir)
        reports.append(r)
        total_raw += r.get("raw", 0)
        total_kept += r.get("kept", 0)
        rate = round(r["kept"] / r["raw"] * 100) if r.get("raw") else 0
        print(f"  {p:<12} {r.get('raw',0):>4} → {r.get('kept',0):>4} 条 (保留{rate}%)  "
              f"淘汰明细: {r.get('drop_detail', {})}")

    print("=" * 60)
    rate = round(total_kept / total_raw * 100) if total_raw else 0
    print(f"  合计 {total_raw} → {total_kept} 条 (整体保留 {rate}%)")

    report = {
        "project": project_id,
        "generatedAt": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "total_raw": total_raw,
        "total_kept": total_kept,
        "keep_rate": rate,
        "platforms": reports,
    }
    (clean_dir / "_clean_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n报告: {clean_dir / '_clean_report.json'}")


if __name__ == "__main__":
    main()
