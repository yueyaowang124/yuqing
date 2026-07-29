#!/usr/bin/env python3
"""管道第1节 · 三方 API 采集器（小红书=红狐 / 快手=tikhub）

替代原来依赖本机账号登录态的浏览器采集，走第三方托管 API，从根本消除封号风险。
输出对齐管道 raw/*.json 契约，供 pipeline_collect.py 调度 & 第2节清洗消费。

用法（一般由 pipeline_collect.py 调度，也可单独跑）：
  python3 api_collectors.py --platform xiaohongshu --keywords "奥星热浪,来财行动" --limit 120 --output raw/xiaohongshu.json
  python3 api_collectors.py --platform kuaishou    --keywords "奥星热浪" --limit 120 --output raw/kuaishou.json

Key 从 pipeline/.redfox_env / .tikhub_env 读取（chmod 600, gitignore），不硬编码。
"""
from __future__ import annotations

import argparse
import json
import time
import urllib.request
import urllib.error
import urllib.parse
from datetime import datetime
from pathlib import Path

PIPELINE_ROOT = Path(__file__).resolve().parent
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"


def read_key(env_file: str, key_name: str) -> str:
    path = PIPELINE_ROOT / env_file
    if not path.exists():
        raise SystemExit(f"[错误] 缺少密钥文件 {path}")
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith(key_name + "="):
            return line.split("=", 1)[1].strip()
    raise SystemExit(f"[错误] {env_file} 中找不到 {key_name}")


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# ── 红狐小红书 ────────────────────────────────────────────────
def collect_xiaohongshu(keywords: list[str], limit: int, delay: float = 1.5) -> list[dict]:
    key = read_key(".redfox_env", "REDFOX_API_KEY")
    url = "https://redfox.hk/story/api/xhsUser/searchArticle"
    per_kw = max(20, limit // max(1, len(keywords)))
    seen_ids: set[str] = set()
    results: list[dict] = []

    for kw in keywords:
        offset = 0
        got = 0
        while got < per_kw:
            body = json.dumps({"keyword": kw, "offset": offset, "sortType": "default"}).encode("utf-8")
            req = urllib.request.Request(url, data=body, method="POST", headers={
                "Content-Type": "application/json", "REDFOX_API_KEY": key, "User-Agent": UA,
            })
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    d = json.loads(r.read().decode("utf-8"))
            except Exception as exc:
                print(f"  [xhs][{kw}] 请求失败 offset={offset}: {str(exc)[:120]}")
                break
            if d.get("code") != 2000:
                print(f"  [xhs][{kw}] code={d.get('code')} msg={d.get('msg')}")
                break
            data = d.get("data") or {}
            lst = data.get("list") or []
            if not lst:
                break
            page_new = 0
            for x in lst:
                if not isinstance(x, dict):
                    continue
                wid = x.get("workId") or x.get("workUrl") or ""
                if wid in seen_ids:
                    continue
                seen_ids.add(wid)
                results.append({
                    "platform": "xiaohongshu",
                    "noteId": x.get("workId", ""),
                    "title": x.get("workTitle", ""),
                    "content": x.get("workDesc", ""),
                    "summary": (x.get("workDesc", "") or "")[:120],
                    "userName": x.get("accountNickname", ""),
                    "authorId": x.get("accountUserid", ""),
                    "noteUrl": x.get("workUrl", ""),
                    "postUrl": x.get("workUrl", ""),
                    "coverUrl": x.get("coverUrl", ""),
                    "postTime": x.get("workPublishTime", ""),
                    "likeCount": x.get("workLikedCount", 0),
                    "commentCount": x.get("workCommentsCount", 0),
                    "collectCount": x.get("workCollectedCount", 0),
                    "readCount": x.get("workReadedCount", 0),
                    "shareCount": x.get("workSharedCount", 0),
                    "workType": x.get("workType", ""),
                    "collectedAt": now_text(),
                    "_collector": "redfox_xhs",
                    "_keyword": kw,
                })
                got += 1
                page_new += 1
                if got >= per_kw:
                    break
            print(f"  [xhs][{kw}] offset={offset} 本页+{page_new} 累计{len(results)}")
            if not data.get("hasMore") or page_new == 0:
                break
            offset += len(lst)
            time.sleep(delay)
        time.sleep(delay)
    return results


# ── tikhub 快手 ───────────────────────────────────────────────
def collect_kuaishou(keywords: list[str], limit: int, delay: float = 1.5) -> list[dict]:
    key = read_key(".tikhub_env", "TIKHUB_API_KEY")
    base = "https://api.tikhub.io/api/v1/kuaishou/app/search_comprehensive"
    per_kw = max(20, limit // max(1, len(keywords)))
    seen_ids: set[str] = set()
    results: list[dict] = []

    for kw in keywords:
        pcursor = ""
        got = 0
        while got < per_kw:
            params = {"keyword": kw, "sort_type": "all", "publish_time": "all", "duration": "all"}
            if pcursor:
                params["pcursor"] = pcursor
            req = urllib.request.Request(f"{base}?{urllib.parse.urlencode(params)}", headers={
                "Authorization": f"Bearer {key}", "Accept": "application/json", "User-Agent": UA,
            })
            try:
                with urllib.request.urlopen(req, timeout=40) as r:
                    d = json.loads(r.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                msg = e.read().decode("utf-8", "ignore")[:200]
                print(f"  [ks][{kw}] HTTP {e.code}: {msg}")
                break
            except Exception as exc:
                print(f"  [ks][{kw}] 请求失败: {str(exc)[:120]}")
                break

            data = d.get("data") or {}
            # 快手 App 搜索返回 mixFeeds[]，其中真正的视频在 item["feed"] 里
            # （其余项是 mixKbox 广告卡 / relatedSearches 相关搜索，跳过）
            mix = data.get("mixFeeds") or []
            if not mix:
                print(f"  [ks][{kw}] 空返回，data keys={list(data.keys())[:8] if isinstance(data,dict) else type(data)}")
                break
            page_new = 0
            for item in mix:
                fd = item.get("feed") if isinstance(item, dict) else None
                if not fd:
                    continue  # 跳过广告卡/相关搜索
                pid = str(fd.get("photo_id") or "")
                if not pid or pid in seen_ids:
                    continue
                seen_ids.add(pid)
                ts = fd.get("timestamp") or 0
                post_time = ""
                if ts:
                    try:
                        post_time = datetime.fromtimestamp(int(ts) / 1000).strftime("%Y-%m-%d %H:%M:%S")
                    except Exception:
                        post_time = str(ts)
                caption = fd.get("caption", "")
                results.append({
                    "platform": "kuaishou",
                    "photoId": pid,
                    "title": caption,
                    "content": caption,
                    "summary": caption[:120],
                    "userName": fd.get("user_name", ""),
                    "authorId": str(fd.get("user_id", "")),
                    "postUrl": f"https://www.kuaishou.com/short-video/{pid}",
                    "playCount": fd.get("view_count", 0),
                    "likeCount": fd.get("like_count", 0),
                    "commentCount": fd.get("comment_count", 0),
                    "collectCount": fd.get("collect_count", 0),
                    "duration": fd.get("duration", 0),
                    "postTime": post_time,
                    "collectedAt": now_text(),
                    "_collector": "tikhub_ks",
                    "_keyword": kw,
                })
                got += 1
                page_new += 1
                if got >= per_kw:
                    break
            print(f"  [ks][{kw}] 本页+{page_new} 累计{len(results)}")
            pcursor = str(data.get("pcursor") or "")
            if not pcursor or pcursor in ("no_more", "-1") or page_new == 0:
                break
            time.sleep(delay)
        time.sleep(delay)
    return results


# ── tikhub 抖音（综合搜索）─────────────────────────────────────
def collect_douyin(keywords: list[str], limit: int, delay: float = 1.5) -> list[dict]:
    key = read_key(".tikhub_douyin_env", "TIKHUB_DOUYIN_KEY")
    url = "https://api.tikhub.io/api/v1/douyin/search/fetch_general_search_v1"
    per_kw = max(20, limit // max(1, len(keywords)))
    seen_ids: set[str] = set()
    results: list[dict] = []

    for kw in keywords:
        cursor = 0
        search_id = ""
        backtrace = ""
        got = 0
        while got < per_kw:
            payload = {
                "keyword": kw,
                "cursor": cursor,
                "sort_type": "0",       # 0综合 1最多点赞 2最新
                "publish_time": "0",     # 0不限
                "filter_duration": "0",
                "content_type": "1",     # 1=视频
                "search_id": search_id,
                "backtrace": backtrace,
            }
            body = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(url, data=body, method="POST", headers={
                "Authorization": f"Bearer {key}", "Accept": "application/json",
                "Content-Type": "application/json", "User-Agent": UA,
            })
            try:
                with urllib.request.urlopen(req, timeout=40) as r:
                    d = json.loads(r.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                # 翻页参数(backtrace/search_id)在 cursor>0 时偶发 400，首页数据已入库，停止该词翻页即可
                if cursor > 0:
                    print(f"  [dy][{kw}] 翻页到 cursor={cursor} 停止（HTTP {e.code}），已采 {got} 条")
                else:
                    msg = e.read().decode("utf-8", "ignore")[:160]
                    print(f"  [dy][{kw}] 首页 HTTP {e.code}: {msg}")
                break
            except Exception as exc:
                print(f"  [dy][{kw}] 请求失败: {str(exc)[:120]}")
                break

            if d.get("code") != 200:
                print(f"  [dy][{kw}] code={d.get('code')}")
                break
            data = d.get("data") or {}
            # 抖音综合搜索：data.data[] 是混合列表，真视频为 type==1 且含 aweme_info
            # （type=999 广告卡 / type=6 相关搜索词，跳过）
            lst = data.get("data") or []
            if not isinstance(lst, list) or not lst:
                print(f"  [dy][{kw}] 空返回")
                break
            page_new = 0
            for item in lst:
                if not isinstance(item, dict):
                    continue
                ai = item.get("aweme_info")
                if not ai:
                    continue  # 跳过广告卡/相关搜索
                aid = str(ai.get("aweme_id") or "")
                if not aid or aid in seen_ids:
                    continue
                seen_ids.add(aid)
                au = ai.get("author") or {}
                st = ai.get("statistics") or {}
                ct = ai.get("create_time") or 0
                post_time = ""
                if ct:
                    try:
                        post_time = datetime.fromtimestamp(int(ct)).strftime("%Y-%m-%d %H:%M:%S")
                    except Exception:
                        post_time = str(ct)
                desc = ai.get("desc", "") or ""
                results.append({
                    "platform": "douyin",
                    "awemeId": aid,
                    "title": desc,
                    "content": desc,
                    "summary": desc[:120],
                    "userName": au.get("nickname", ""),
                    "authorId": str(au.get("uid", "")),
                    "region": au.get("region", ""),
                    "postUrl": ai.get("share_url", "") or f"https://www.douyin.com/video/{aid}",
                    "playCount": st.get("play_count", 0),
                    "likeCount": st.get("digg_count", 0),
                    "commentCount": st.get("comment_count", 0),
                    "shareCount": st.get("share_count", 0),
                    "collectCount": st.get("collect_count", 0),
                    "postTime": post_time,
                    "collectedAt": now_text(),
                    "_collector": "tikhub_dy",
                    "_keyword": kw,
                })
                got += 1
                page_new += 1
                if got >= per_kw:
                    break
            print(f"  [dy][{kw}] cursor={cursor} 本页+{page_new} 累计{len(results)}")
            # 翻页：cursor + backtrace（search_id 本接口返回 None，翻页靠 cursor+backtrace）
            if not data.get("has_more") or page_new == 0:
                break
            cursor = data.get("cursor") or (cursor + 20)
            backtrace = data.get("backtrace") or ""
            time.sleep(delay)
        time.sleep(delay)
    return results


COLLECTORS = {
    "xiaohongshu": collect_xiaohongshu,
    "kuaishou": collect_kuaishou,
    "douyin": collect_douyin,
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--platform", required=True, choices=list(COLLECTORS.keys()))
    ap.add_argument("--keywords", required=True, help="逗号分隔关键词")
    ap.add_argument("--limit", type=int, default=120)
    ap.add_argument("--output", required=True)
    args = ap.parse_args()

    keywords = [k.strip() for k in args.keywords.split(",") if k.strip()]
    print(f"[{args.platform}] 关键词 {len(keywords)} 个，目标 {args.limit} 条")

    fn = COLLECTORS[args.platform]
    items = fn(keywords, args.limit)

    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[{args.platform}] 采集 {len(items)} 条 → {out}")


if __name__ == "__main__":
    main()
