#!/usr/bin/env python3
"""管道第3节 · 自动规则式情感分析

对 clean/ 帖子和 comments/ 评论进行自动标注。
规则来源：projects/<project_id>.project.json → sentiment_rules

输出：
  - pipeline/data/<project>/analyzed/<platform>.json  (帖子)
  - pipeline/data/<project>/analyzed/comments/<platform>_comments.json  (评论)
  - pipeline/data/<project>/analyzed/_analysis_report.json  (汇总统计)
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from collections import Counter, defaultdict

PIPELINE_ROOT = Path(__file__).resolve().parent


def load_project(project_id: str) -> dict:
    path = PIPELINE_ROOT / "projects" / f"{project_id}.project.json"
    return json.loads(path.read_text(encoding="utf-8"))


def compile_patterns(pattern_list: list[str]) -> list[re.Pattern]:
    """编译正则列表"""
    compiled = []
    for p in pattern_list:
        try:
            compiled.append(re.compile(p, re.IGNORECASE))
        except re.error as e:
            print(f"  ⚠️ 正则编译失败: {p} → {e}", file=sys.stderr)
    return compiled


def analyze_sentiment(text: str, author: str, rules: dict,
                      neg_patterns: list[re.Pattern],
                      pos_patterns: list[re.Pattern],
                      qst_patterns: list[re.Pattern] = None) -> str:
    """规则式情感判定：正面/负面/疑问/中性"""
    if not text:
        return "中性"

    # 1. 官方号默认中性
    official_authors = rules.get("official_authors", [])
    if author in official_authors:
        return rules.get("official_default", "中性")

    # 2. 负面规则匹配
    # 排除条件：
    # a) 品质分级梗（青铜/黄铜/银色/金色+垃圾）不算负面
    is_tier_meme = bool(re.search(r'(青铜|黄铜|银色|金色|钻石).{0,10}(垃圾|还行|一般)', text))
    # b) 表情包序列（[xxx][xxx]连续出现≥5个）中的"垃圾"是表情名不是骂人
    is_emoji_seq = text.count('[') >= 5 and text.count('[') / max(len(text), 1) > 0.15
    # c) 否定+负面词 = 正面（如"不是骗流量""居然不是抄袭"）
    NEG_BEFORE_NEG = re.compile(r'(不是|并非|并不是|居然不是|真不是)')
    for pat in neg_patterns:
        m = pat.search(text)
        if m:
            matched = m.group(0)
            start = m.start()
            # 如果命中的是"垃圾"且属于梗/表情序列，跳过
            if "垃圾" in matched and (is_tier_meme or is_emoji_seq):
                continue
            # 检查负面词前面是否有否定（不是X → 排除负面）
            prefix = text[max(0, start - 8):start]
            if NEG_BEFORE_NEG.search(prefix):
                continue
            return "负面"

    # 3. 正面规则匹配
    # 否定前缀列表 — 如果正面词前面紧跟否定词，不算正面
    NEG_PREFIXES = re.compile(r'(不|没|不太|不够|不是很|别太|就不|没那么|一[看点]就不)')
    for pat in pos_patterns:
        m = pat.search(text)
        if m:
            start = m.start()
            # 检查匹配位置前面是否有否定前缀
            prefix_text = text[max(0, start - 6):start]
            if NEG_PREFIXES.search(prefix_text):
                continue  # 否定+正面词 → 跳过，不判为正面
            return "正面"

    # 4. 疑问分类 — 玩家提问/建议
    if qst_patterns:
        for pat in qst_patterns:
            if pat.search(text):
                return "疑问"

    # 5. 默认中性
    return "中性"


def guess_topic(text: str, topic_types: list[str]) -> str:
    """简单关键词匹配话题类型"""
    text_lower = text.lower()

    # 话题关键词映射
    topic_keywords = {
        "游戏玩法": ["玩法", "搜打撤", "来财行动", "操作", "手感", "射击", "枪", "近战", "技能",
                  "模式", "对战", "竞技", "匹配", "排位", "组队"],
        "游戏画面CG": ["画面", "画质", "建模", "特效", "CG", "PV", "渲染", "美术", "UI",
                    "动画", "场景", "地图"],
        "游戏测试开测": ["测试", "公测", "内测", "删档", "开测", "上线", "预约", "下载",
                    "股东品鉴", "哈基高", "体验服", "安装包"],
        "游戏运营付费": ["氪", "付费", "充值", "皮肤", "抽卡", "商城", "价格", "礼包",
                    "月卡", "通行证", "限定"],
        "游戏活动福利": ["活动", "福利", "奖励", "兑换码", "签到", "抽奖", "送",
                    "免费", "返利"],
        "梗文化二创": ["梗", "整活", "抽象", "二创", "鬼畜", "哈基", "笑发财",
                   "表情包", "玩梗", "meme", "烂活"],
        "竞品对比": ["吃鸡", "和平精英", "荒野", "堡垒之夜", "fortnite", "永劫",
                 "暗区突围", "三角洲", "对比", "像", "类似", "抄"],
        "官方推广": ["官方", "官号", "预告", "爆料", "公告", "更新", "版本"],
    }

    scores = Counter()
    for topic, keywords in topic_keywords.items():
        for kw in keywords:
            if kw in text_lower:
                scores[topic] += 1

    if scores:
        return scores.most_common(1)[0][0]
    return "无关内容"


def extract_viewpoint(text: str) -> str:
    """提取核心观点（取前15个有意义字符）"""
    # 去掉hashtag和@
    clean = re.sub(r'[#@]\S+', '', text)
    clean = re.sub(r'\s+', ' ', clean).strip()
    if len(clean) <= 15:
        return clean
    return clean[:15] + "…"


def analyze_posts(project_id: str, project: dict) -> dict:
    """分析帖子"""
    rules = project.get("sentiment_rules", {})
    topic_types = project.get("topic_types", [])
    neg_patterns = compile_patterns(rules.get("negative_patterns", []))
    pos_patterns = compile_patterns(rules.get("positive_patterns", []))
    qst_patterns = compile_patterns(rules.get("question_patterns", []))

    clean_dir = PIPELINE_ROOT / "data" / project_id / "clean"
    analyzed_dir = PIPELINE_ROOT / "data" / project_id / "analyzed"
    analyzed_dir.mkdir(parents=True, exist_ok=True)

    stats = defaultdict(lambda: Counter())
    total = 0

    for f in sorted(clean_dir.glob("*.json")):
        if f.name.startswith("_"):
            continue

        data = json.loads(f.read_text(encoding="utf-8"))
        platform = f.stem

        for item in data:
            text = (item.get("title") or item.get("content") or
                    item.get("threadTitle") or item.get("summary") or "")
            author = item.get("userName") or item.get("author") or ""

            sentiment = analyze_sentiment(text, author, rules, neg_patterns, pos_patterns, qst_patterns)
            topic = guess_topic(text, topic_types)
            viewpoint = extract_viewpoint(text)

            item["_sentiment"] = sentiment
            item["_topic_type"] = topic
            item["_viewpoint"] = viewpoint
            item["_category"] = "手游"

            stats[platform][sentiment] += 1
            total += 1

        # 写入 analyzed/
        (analyzed_dir / f.name).write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"  ✓ {platform}: {len(data)}条 → {dict(stats[platform])}")

    return {"posts": dict(stats), "posts_total": total}


def build_post_topic_map(project_id: str) -> dict[str, str]:
    """构建帖子ID→话题类型的映射，用于评论继承父帖话题"""
    analyzed_dir = PIPELINE_ROOT / "data" / project_id / "analyzed"
    post_topics = {}
    for f in sorted(analyzed_dir.glob("*.json")):
        if f.name.startswith("_") or f.is_dir():
            continue
        data = json.loads(f.read_text(encoding="utf-8"))
        for item in data:
            topic = item.get("_topic_type", "")
            if not topic:
                continue
            # 抖音: awemeId
            if item.get("awemeId"):
                post_topics[str(item["awemeId"])] = topic
            # 快手: photoId
            if item.get("photoId"):
                post_topics[str(item["photoId"])] = topic
            # 小红书: noteId
            if item.get("noteId"):
                post_topics[str(item["noteId"])] = topic
            # B站: 从postUrl提取BV号
            post_url = item.get("postUrl") or ""
            bv_match = re.search(r'(BV\w+)', post_url)
            if bv_match:
                post_topics[bv_match.group(1)] = topic
            # 微博: 从postUrl提取微博ID（最后一段路径）
            wb_match = re.search(r'weibo\.com/\d+/(\w+)', post_url)
            if wb_match:
                post_topics[wb_match.group(1)] = topic
    return post_topics


def analyze_comments(project_id: str, project: dict) -> dict:
    """分析评论"""
    rules = project.get("sentiment_rules", {})
    neg_patterns = compile_patterns(rules.get("negative_patterns", []))
    pos_patterns = compile_patterns(rules.get("positive_patterns", []))
    qst_patterns = compile_patterns(rules.get("question_patterns", []))
    topic_types = project.get("topic_types", [])

    comments_dir = PIPELINE_ROOT / "data" / project_id / "comments"
    analyzed_comments_dir = PIPELINE_ROOT / "data" / project_id / "analyzed" / "comments"
    analyzed_comments_dir.mkdir(parents=True, exist_ok=True)

    # 构建父帖话题映射（评论无法判断话题时继承父帖）
    post_topic_map = build_post_topic_map(project_id)

    stats = defaultdict(lambda: Counter())
    total = 0
    inherited_topic = 0
    dedup_count = 0
    filtered_empty = 0

    # 空评论/纯@回复 过滤正则
    EMPTY_REPLY_RE = re.compile(r'^(回复@[^:：]+[:：]\s*)$')

    for f in sorted(comments_dir.glob("*.json")):
        data = json.loads(f.read_text(encoding="utf-8"))
        platform = f.stem.replace("_comments", "")

        # 去重：同一帖子下完全相同文本只保留一条
        seen = set()
        deduped = []
        for item in data:
            text = item.get("text", "").strip()
            source_post_id = str(item.get("sourcePostId", ""))

            # 过滤：纯"回复@xxx:"无内容的评论
            if not text or EMPTY_REPLY_RE.match(text):
                filtered_empty += 1
                continue

            key = (text, source_post_id)
            if key in seen:
                dedup_count += 1
                continue
            seen.add(key)
            deduped.append(item)
        data = deduped

        for item in data:
            text = item.get("text", "")
            author = item.get("author", "")
            source_post_id = str(item.get("sourcePostId", ""))

            # 重新标注所有评论
            sentiment = analyze_sentiment(text, author, rules, neg_patterns, pos_patterns, qst_patterns)
            topic = guess_topic(text, topic_types)

            # 话题继承：如果评论自身判为"无关内容"，尝试从父帖继承
            if topic == "无关内容" and source_post_id in post_topic_map:
                topic = post_topic_map[source_post_id]
                inherited_topic += 1

            item["_sentiment"] = sentiment
            item["_topic_type"] = topic

            stats[platform][sentiment] += 1
            total += 1

        # 写入 analyzed/comments/（去重后的数据）
        (analyzed_comments_dir / f.name).write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"  ✓ {platform}: {len(data)}条 → {dict(stats[platform])}")

    print(f"  📎 话题继承: {inherited_topic}条评论从父帖继承话题类型")
    print(f"  🗑️  去重: 移除{dedup_count}条重复评论")
    print(f"  🚫 过滤: 移除{filtered_empty}条空/纯回复评论")
    return {"comments": dict(stats), "comments_total": total, "inherited_topic": inherited_topic, "dedup": dedup_count, "filtered": filtered_empty}


def find_negative_highlights(project_id: str) -> list[dict]:
    """提取负面高亮（按点赞排序的负面内容）"""
    analyzed_dir = PIPELINE_ROOT / "data" / project_id / "analyzed"
    highlights = []

    # 帖子中的负面
    for f in sorted(analyzed_dir.glob("*.json")):
        if f.name.startswith("_"):
            continue
        data = json.loads(f.read_text(encoding="utf-8"))
        for item in data:
            if item.get("_sentiment") == "负面":
                highlights.append({
                    "type": "帖子",
                    "platform": item.get("platform", f.stem),
                    "text": (item.get("title") or item.get("content") or "")[:100],
                    "author": item.get("userName") or item.get("author") or "",
                    "likes": item.get("likeCount", 0) or 0,
                    "topic": item.get("_topic_type", ""),
                    "viewpoint": item.get("_viewpoint", "")
                })

    # 评论中的负面
    comments_dir = analyzed_dir / "comments"
    if comments_dir.exists():
        for f in sorted(comments_dir.glob("*.json")):
            data = json.loads(f.read_text(encoding="utf-8"))
            platform = f.stem.replace("_comments", "")
            for item in data:
                if item.get("_sentiment") == "负面":
                    highlights.append({
                        "type": "评论",
                        "platform": platform,
                        "text": item.get("text", "")[:100],
                        "author": item.get("author", ""),
                        "likes": item.get("likeCount", 0) or 0,
                        "topic": item.get("_topic_type", "")
                    })

    # 按点赞数排序
    highlights.sort(key=lambda x: x["likes"], reverse=True)
    return highlights[:50]  # Top 50


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True)
    ap.add_argument("--posts-only", action="store_true", help="只分析帖子")
    ap.add_argument("--comments-only", action="store_true", help="只分析评论")
    args = ap.parse_args()

    project = load_project(args.project)
    print(f"🔍 第3节 · 情感分析 [{args.project}]")
    print(f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")

    report = {"project": args.project, "timestamp": None}

    if not args.comments_only:
        print("\n📊 帖子分析:")
        post_stats = analyze_posts(args.project, project)
        report.update(post_stats)

    if not args.posts_only:
        print("\n💬 评论分析:")
        comment_stats = analyze_comments(args.project, project)
        report.update(comment_stats)

    # 负面高亮
    print("\n⚠️  负面舆情高亮 (Top 20):")
    highlights = find_negative_highlights(args.project)
    report["negative_highlights"] = highlights

    for i, h in enumerate(highlights[:20], 1):
        likes_str = f"👍{h['likes']}" if h['likes'] else ""
        print(f"  {i:2d}. [{h['type']}][{h['platform']}] {likes_str} {h['text'][:60]}")

    # 写报告
    from datetime import datetime
    report["timestamp"] = datetime.now().isoformat()
    analyzed_dir = PIPELINE_ROOT / "data" / args.project / "analyzed"
    report_path = analyzed_dir / "_analysis_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n✓ 分析报告 → {report_path}")

    # 总计
    print(f"\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    print(f"📈 总计:")
    if "posts" in report:
        total_pos = sum(v.get("正面", 0) for v in report["posts"].values())
        total_neg = sum(v.get("负面", 0) for v in report["posts"].values())
        total_neu = sum(v.get("中性", 0) for v in report["posts"].values())
        print(f"   帖子: 正面{total_pos} / 负面{total_neg} / 中性{total_neu} (共{report['posts_total']})")
    if "comments" in report:
        total_pos = sum(v.get("正面", 0) for v in report["comments"].values())
        total_neg = sum(v.get("负面", 0) for v in report["comments"].values())
        total_neu = sum(v.get("中性", 0) for v in report["comments"].values())
        print(f"   评论: 正面{total_pos} / 负面{total_neg} / 中性{total_neu} (共{report['comments_total']})")


if __name__ == "__main__":
    main()
