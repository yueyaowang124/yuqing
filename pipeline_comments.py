#!/usr/bin/env python3
"""管道第1.5节 · 评论采集

从帖子数据中选高互动帖，调API获取评论，输出到 data/<project>/comments/<platform>.json
"""
from __future__ import annotations
import json, time, urllib.request, urllib.error, urllib.parse
from datetime import datetime
from pathlib import Path

PIPELINE_ROOT = Path(__file__).resolve().parent
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"


def read_key(env_file: str, key_name: str) -> str:
    path = PIPELINE_ROOT / env_file
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith(key_name + "="):
            return line.split("=", 1)[1].strip()
    return ""


def fetch_douyin_comments(aweme_id: str, key: str, max_comments: int = 50) -> list[dict]:
    """获取抖音单条视频的评论（翻页）。"""
    url = "https://api.tikhub.io/api/v1/douyin/app/v3/fetch_video_comments"
    comments = []
    cursor = 0
    while len(comments) < max_comments:
        params = {"aweme_id": aweme_id, "cursor": str(cursor), "count": "20"}
        req = urllib.request.Request(
            f"{url}?{urllib.parse.urlencode(params)}",
            headers={"Authorization": f"Bearer {key}", "User-Agent": UA, "Accept": "application/json"}
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                d = json.loads(r.read().decode())
        except Exception:
            break
        data = d.get("data", {})
        raw_comments = data.get("comments") or []
        if not raw_comments:
            break
        for c in raw_comments:
            if len(comments) >= max_comments:
                break
            user = c.get("user", {})
            comments.append({
                "commentId": c.get("cid", ""),
                "text": c.get("text", ""),
                "author": user.get("nickname", ""),
                "authorId": str(user.get("uid", "")),
                "likeCount": c.get("digg_count", 0),
                "replyCount": c.get("reply_comment_total", 0),
                "createTime": c.get("create_time", 0),
                "sourcePostId": aweme_id,
            })
        if not data.get("has_more"):
            break
        cursor = data.get("cursor", cursor + 20)
        time.sleep(0.8)
    return comments


def collect_douyin(project_id: str, max_posts: int = 30, max_comments: int = 50):
    key = read_key(".tikhub_douyin_env", "TIKHUB_DOUYIN_KEY")
    if not key:
        print("[错误] 缺少抖音Key"); return

    targets_file = PIPELINE_ROOT / "data" / project_id / "comment_targets_douyin.json"
    if not targets_file.exists():
        print("[错误] 未找到 comment_targets_douyin.json"); return
    ids = json.loads(targets_file.read_text())[:max_posts]

    out_dir = PIPELINE_ROOT / "data" / project_id / "comments"
    out_dir.mkdir(parents=True, exist_ok=True)

    all_comments = []
    print(f"抖音评论采集: {len(ids)} 篇帖子, 每篇≤{max_comments}条")
    for i, aid in enumerate(ids):
        comments = fetch_douyin_comments(aid, key, max_comments)
        all_comments.extend(comments)
        print(f"  [{i+1}/{len(ids)}] {aid[:12]}... → {len(comments)} 条评论")
        time.sleep(1.0)

    out_file = out_dir / "douyin_comments.json"
    out_file.write_text(json.dumps(all_comments, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n✓ 共采集 {len(all_comments)} 条评论 → {out_file}")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True)
    ap.add_argument("--platform", default="douyin", choices=["douyin"])
    ap.add_argument("--max-posts", type=int, default=30)
    ap.add_argument("--max-comments", type=int, default=50)
    args = ap.parse_args()
    collect_douyin(args.project, args.max_posts, args.max_comments)
