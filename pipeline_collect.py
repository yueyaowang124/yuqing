#!/usr/bin/env python3
"""管道第1节 · 采集调度器（通用）

读 project.json（第0节产出），按画像里的关键词/参数/平台，驱动各平台采集器，
把结果统一输出到 pipeline/data/<project_id>/raw/<platform>.json。

设计原则（对齐管道契约）：
- 不硬编码任何项目信息，全部从 project.json 读取
- 不修改现有采集器，只按其 CLI 接口组装调用
- 输出遵循 raw/*.json 契约，供第2节（清洗）消费
- 采集器实现仍复用各 dashboard_source/collectors/ 下的脚本（本地态外壳）

用法：
  python3 pipeline_collect.py --project aoxing                    # 采集全部平台
  python3 pipeline_collect.py --project aoxing --platform weibo   # 只采一个平台
  python3 pipeline_collect.py --project aoxing --dry-run          # 只打印计划不执行
  python3 pipeline_collect.py --project aoxing --headed           # 有头模式（登录态）
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

PIPELINE_ROOT = Path(__file__).resolve().parent
WORKSPACE_ROOT = PIPELINE_ROOT.parent

# 各项目采集器实现所在目录（本地态：复用现有 dashboard 的 collectors）
# 将来 Terminal 态：换成平台提供的采集服务，这里改一处即可
COLLECTOR_SOURCE = {
    "aoxing": WORKSPACE_ROOT / "aoxing_dashboard_source",
    "xuezhong": WORKSPACE_ROOT / "xuezhong_dashboard_source",
}

# 平台 -> 采集器脚本名（浏览器采集器，跑在 dashboard_source/collectors 下）
PLATFORM_COLLECTORS = {
    "weibo": "browser_weibo.py",
    "bilibili": "browser_bilibili.py",
    "tieba": "browser_tieba.py",
}

# 走三方托管 API 的平台（跑 pipeline/api_collectors.py，无浏览器、无封号风险）
# 小红书=红狐 redfox / 快手=tikhub / 抖音=tikhub（Web端反爬激进，改走API）
API_PLATFORMS = {"xiaohongshu", "kuaishou", "douyin"}


def load_project(project_id: str) -> dict:
    path = PIPELINE_ROOT / "projects" / f"{project_id}.project.json"
    if not path.exists():
        sys.exit(f"[错误] 找不到项目画像: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def collect_keywords(project: dict) -> list[str]:
    """从画像里汇总实际用于搜索的关键词（core + longtail + feedback 的 term）。"""
    kw = project.get("keywords", {})
    terms = []
    for entry in kw.get("core", []) + kw.get("longtail", []) + kw.get("feedback", []):
        term = entry.get("term") if isinstance(entry, dict) else entry
        if term:
            terms.append(term)
    return terms


def build_command(project: dict, platform: str, out_dir: Path, headed: bool) -> tuple[list[str], Path, Path]:
    """返回 (命令行, 输出文件, 执行目录cwd)。"""
    project_id = project["meta"]["project_id"]
    keywords = collect_keywords(project)
    ps = project.get("keywords", {}).get("platform_specific", {}).get(platform, [])
    keywords = keywords + list(ps)

    collect_cfg = project.get("collect", {})
    scroll = collect_cfg.get("scroll_rounds", 12)
    limit = collect_cfg.get("platform_target", 120)
    out_file = out_dir / f"{platform}.json"

    if platform in API_PLATFORMS:
        # 三方 API 采集器：跑 pipeline/api_collectors.py，cwd=pipeline
        cmd = [
            "python3", str(PIPELINE_ROOT / "api_collectors.py"),
            "--platform", platform,
            "--keywords", ",".join(keywords),
            "--limit", str(limit),
            "--output", str(out_file),
        ]
        return cmd, out_file, PIPELINE_ROOT

    # 浏览器采集器：跑 dashboard_source/collectors 下，用其 venv
    src = COLLECTOR_SOURCE[project_id]
    venv_py = src / ".venv" / "bin" / "python"
    script = PLATFORM_COLLECTORS[platform]
    cmd = [
        str(venv_py), f"collectors/{script}",
        "--keywords", ",".join(keywords),
        "--limit", str(limit),
        "--output", str(out_file),
        "--scroll-rounds", str(scroll),
    ]
    cmd += ["--headed"] if headed else ["--headless"]
    return cmd, out_file, src


def run_platform(project: dict, platform: str, out_dir: Path, headed: bool, dry_run: bool) -> dict:
    cmd, out_file, cwd = build_command(project, platform, out_dir, headed)

    kind = "API" if platform in API_PLATFORMS else "浏览器"
    print(f"\n=== [{platform}] ({kind}) ===")
    print("  cmd:", " ".join(cmd[:3]), "... (关键词", len(collect_keywords(project)), "个)")

    if dry_run:
        print("  [dry-run] 跳过执行")
        return {"platform": platform, "status": "dry-run", "output": str(out_file)}

    try:
        result = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=1800)
        tail = result.stdout.strip().splitlines()[-3:] if result.stdout else []
        for line in tail:
            print("  ", line[:120])
        # 统计产出条数
        count = 0
        if out_file.exists():
            data = json.loads(out_file.read_text(encoding="utf-8"))
            count = len(data) if isinstance(data, list) else data.get("count", 0)
        print(f"  → 采集 {count} 条 → {out_file.name}")
        return {"platform": platform, "status": "ok", "count": count, "output": str(out_file)}
    except subprocess.TimeoutExpired:
        print("  [超时] 30分钟未完成")
        return {"platform": platform, "status": "timeout"}
    except Exception as exc:
        print(f"  [错误] {exc}")
        return {"platform": platform, "status": "error", "error": str(exc)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True, help="项目 id，对应 projects/<id>.project.json")
    ap.add_argument("--platform", default="", help="只采指定平台，留空=全部启用平台")
    ap.add_argument("--headed", action="store_true", help="有头浏览器模式（用于需要登录态的平台）")
    ap.add_argument("--dry-run", action="store_true", help="只打印采集计划，不实际执行")
    args = ap.parse_args()

    project = load_project(args.project)
    project_id = project["meta"]["project_id"]
    platforms = [args.platform] if args.platform else project.get("platforms", [])

    out_dir = PIPELINE_ROOT / "data" / project_id / "raw"
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"项目: {project['meta']['project_name']} ({project_id})")
    print(f"关键词: {len(collect_keywords(project))} 个 | 平台: {platforms}")
    print(f"输出目录: {out_dir}")

    known = set(PLATFORM_COLLECTORS) | API_PLATFORMS
    results = []
    for platform in platforms:
        if platform not in known:
            print(f"[跳过] 未知平台: {platform}")
            continue
        results.append(run_platform(project, platform, out_dir, args.headed, args.dry_run))

    # 写采集报告
    report = {
        "project_id": project_id,
        "collected_at": datetime.now().isoformat(timespec="seconds"),
        "platforms": results,
    }
    report_path = out_dir / "_collect_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n=== 采集汇总 ===")
    for r in results:
        print(f"  {r['platform']}: {r['status']} {r.get('count', '')}")
    print(f"报告: {report_path}")


if __name__ == "__main__":
    main()
