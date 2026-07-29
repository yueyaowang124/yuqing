#!/usr/bin/env python3
"""管道第4节 · 看板数据生成器

输入契约：pipeline/data/<project>/analyzed/<platform>.json (第3节帖子产出)
          pipeline/data/<project>/analyzed/comments/<platform>_comments.json (第3节评论产出)
          projects/<project_id>.project.json
输出契约：pipeline/dashboard/local-data.js  (看板数据层，window.__LOCAL_DASHBOARD_DATA__)

设计原则：不硬编码项目信息，评论100%关联父帖，字段精简供前端消费。
"""
from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from pathlib import Path

PIPELINE_ROOT = Path(__file__).resolve().parent
PLATFORMS = ["bilibili", "douyin", "kuaishou", "weibo", "xiaohongshu", "tieba"]


def load_project(project_id: str) -> dict:
    path = PIPELINE_ROOT / "projects" / f"{project_id}.project.json"
    return json.loads(path.read_text(encoding="utf-8"))


def extract_post_id(post: dict) -> str:
    """从帖子中提取用于评论关联的ID"""
    if post.get("awemeId"):
        return str(post["awemeId"])
    if post.get("photoId"):
        return str(post["photoId"])
    if post.get("noteId"):
        return str(post["noteId"])
    url = post.get("postUrl") or post.get("noteUrl") or ""
    bv = re.search(r"(BV\w+)", url)
    if bv:
        return bv.group(1)
    wb = re.search(r"weibo\.com/\d+/(\w+)", url)
    if wb:
        return wb.group(1)
    return ""


def build(project_id: str):
    project = load_project(project_id)
    analyzed_dir = PIPELINE_ROOT / "data" / project_id / "analyzed"
    comments_dir = analyzed_dir / "comments"

    # 加载帖子
    all_posts = {}
    for plat in PLATFORMS:
        f = analyzed_dir / f"{plat}.json"
        if f.exists():
            all_posts[plat] = json.loads(f.read_text(encoding="utf-8"))
        else:
            all_posts[plat] = []

    # 加载评论
    all_comments = {}
    if comments_dir.exists():
        for plat in PLATFORMS:
            f = comments_dir / f"{plat}_comments.json"
            if f.exists():
                all_comments[plat] = json.loads(f.read_text(encoding="utf-8"))
            else:
                all_comments[plat] = []

    # 构建帖子ID→帖子映射（评论关联父帖用）
    post_map = {}
    for plat, posts in all_posts.items():
        for p in posts:
            pid = extract_post_id(p)
            if pid:
                post_map[pid] = {
                    "title": (p.get("title") or p.get("content") or p.get("threadTitle") or p.get("summary") or "")[:80],
                    "url": p.get("postUrl") or p.get("noteUrl") or "",
                    "author": p.get("userName") or p.get("author") or "",
                }

    output = {
        "meta": {
            "project": project["meta"]["project_name"],
            "product_type": project["meta"].get("product_type", ""),
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "platforms": project.get("platforms", PLATFORMS),
        },
        "posts": {},
        "comments": {},
    }

    for plat, posts in all_posts.items():
        output["posts"][plat] = []
        for p in posts:
            output["posts"][plat].append({
                "title": (p.get("title") or p.get("content") or p.get("threadTitle") or "")[:200],
                "content": (p.get("content") or p.get("summary") or "")[:300],
                "author": p.get("userName") or p.get("author") or "",
                "postTime": p.get("postTime") or p.get("collectedAt") or "",
                "url": p.get("postUrl") or p.get("noteUrl") or "",
                "likeCount": p.get("likeCount") or p.get("like") or 0,
                "commentCount": p.get("commentCount") or p.get("comment") or 0,
                "playCount": p.get("playCount") or p.get("readCount") or 0,
                "shareCount": p.get("shareCount") or p.get("repost") or 0,
                "sentiment": p.get("_sentiment", "中性"),
                "topic": p.get("_topic_type", ""),
                "viewpoint": p.get("_viewpoint", ""),
                "category": p.get("_category", project["meta"].get("product_type", "")),
                "id": extract_post_id(p),
            })

    for plat, comments in all_comments.items():
        output["comments"][plat] = []
        for c in comments:
            source_id = str(c.get("sourcePostId", ""))
            parent = post_map.get(source_id, {})
            item = {
                "text": c.get("text", "")[:200],
                "author": (c.get("author") or "")[:30],
                "likeCount": c.get("likeCount") or 0,
                "createTime": c.get("createTime", ""),
                "sentiment": c.get("_sentiment", "中性"),
                "topic": c.get("_topic_type", ""),
                "sourcePostId": source_id,
            }
            if parent:
                item["parentTitle"] = parent["title"][:60]
                item["parentUrl"] = parent["url"]
                item["parentAuthor"] = parent["author"]
            output["comments"][plat].append(item)

    # 写出 local-data.js
    js = "window.__LOCAL_DASHBOARD_DATA__ = " + json.dumps(output, ensure_ascii=False) + ";\n"
    out_path = PIPELINE_ROOT / "dashboard" / "local-data.js"
    out_path.write_text(js, encoding="utf-8")

    total_posts = sum(len(v) for v in output["posts"].values())
    total_comments = sum(len(v) for v in output["comments"].values())
    linked = sum(1 for plat in output["comments"].values() for c in plat if c.get("parentTitle"))
    print(f"  ✓ local-data.js: {total_posts}帖子 + {total_comments}评论")
    print(f"  📎 评论关联父帖: {linked}/{total_comments}")
    print(f"  → {out_path}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True)
    args = ap.parse_args()
    build(args.project)


if __name__ == "__main__":
    main()
