#!/usr/bin/env python3
"""生成第2节清洗结果审阅页（单个 HTML，离线可看）。

汇总 clean/*.json + raw/*.json，对比展示：
- 每平台清洗后保留的条目（内容/作者/互动/来源关键词/保留原因）
- 被淘汰的样本（按原因分组），供人工核验过滤准不准
输出：pipeline/data/<project>/clean_review.html
"""
from __future__ import annotations
import argparse
import html
import json
from pathlib import Path

PIPELINE_ROOT = Path(__file__).resolve().parent
TEXT = ["title", "content", "summary", "threadTitle", "forumName", "userName", "author", "desc"]
ID_FIELDS = ["awemeId", "photoId", "noteId", "postUrl", "videoUrl", "threadUrl"]

PLAT_NAME = {"weibo": "微博", "douyin": "抖音", "bilibili": "B站",
             "kuaishou": "快手", "xiaohongshu": "小红书", "tieba": "贴吧"}


def load_project(pid):
    return json.loads((PIPELINE_ROOT / "projects" / f"{pid}.project.json").read_text(encoding="utf-8"))


def text_of(x):
    return " ".join(str(x.get(k, "") or "") for k in TEXT)


def dedup_key(item):
    for k in ID_FIELDS:
        if item.get(k):
            return f"{item.get('platform','')}::{item[k]}"
    return f"{item.get('platform','')}::" + text_of(item)[:80]


def item_text(x):
    return (x.get("title") or x.get("content") or x.get("threadTitle") or x.get("summary") or "").strip()


def item_author(x):
    return (x.get("userName") or x.get("author") or "").strip()


def item_stats(x):
    parts = []
    for label, keys in [("赞", ["likeCount", "like"]), ("评", ["commentCount", "comment"]),
                        ("播", ["playCount", "viewCount", "readCount"]), ("藏", ["collectCount"])]:
        for k in keys:
            v = x.get(k)
            if v:
                parts.append(f"{label}{v}")
                break
    return " · ".join(parts)


def item_url(x):
    return x.get("postUrl") or x.get("noteUrl") or x.get("videoUrl") or x.get("threadUrl") or ""


def _has_anchor_hit(blob, rules):
    """与 pipeline_clean 同逻辑：纯锚点 或 组合锚点+主IP词同现。"""
    if any(a in blob for a in rules["anchors"]):
        return True
    if rules.get("combo_terms") and rules.get("combo_with"):
        if any(c in blob for c in rules["combo_terms"]) and any(w in blob for w in rules["combo_with"]):
            return True
    return False


def classify_dropped(raw_items, kept_keys, rules):
    """复算被淘汰项及原因（与 pipeline_clean 同逻辑），用于展示。"""
    hard, spam = rules["hard"], rules["spam"]
    require_anchor = rules["require_anchor"]
    dropped = {"hard排除": [], "spam广告": [], "歧义词无锚点": [], "不相关": []}
    for x in raw_items:
        if not isinstance(x, dict):
            continue
        blob = text_of(x)
        low = blob.lower()
        if any(h and h in low for h in hard):
            dropped["hard排除"].append(x); continue
        if any(s and s in low for s in spam):
            dropped["spam广告"].append(x); continue
        has_anchor = _has_anchor_hit(blob, rules)
        if any(r in blob for r in require_anchor) and not has_anchor:
            dropped["歧义词无锚点"].append(x); continue
        if has_anchor:
            continue  # 保留项
        dropped["不相关"].append(x)
    return dropped


def esc(s):
    return html.escape(str(s or ""))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True)
    args = ap.parse_args()

    project = load_project(args.project)
    pid = project["meta"]["project_id"]
    excludes = project.get("excludes", {})
    kw = project.get("keywords", {})
    combo = project.get("anchors_combo", {})
    rules = {
        "hard": [h.lower() for h in excludes.get("hard", [])],
        "spam": [s.lower() for s in excludes.get("spam", [])],
        "require_anchor": [x["term"] for x in excludes.get("require_anchor", [])],
        "anchors": project.get("anchors", []),
        "combo_with": combo.get("combo_with", []),
        "combo_terms": [x["term"] for x in combo.get("terms", [])],
    }

    data_root = PIPELINE_ROOT / "data" / pid
    clean_dir, raw_dir = data_root / "clean", data_root / "raw"
    report = json.loads((clean_dir / "_clean_report.json").read_text(encoding="utf-8"))

    platforms = project.get("platforms", [])

    # 组装每平台数据
    tabs_html, panels_html = [], []
    for i, p in enumerate(platforms):
        cf = clean_dir / f"{p}.json"
        rf = raw_dir / f"{p}.json"
        kept = json.loads(cf.read_text(encoding="utf-8")) if cf.exists() else []
        raw = json.loads(rf.read_text(encoding="utf-8")) if rf.exists() else []
        pr = next((x for x in report["platforms"] if x["platform"] == p), {})

        tabs_html.append(
            f'<button class="tab{" active" if i == 0 else ""}" onclick="showTab(\'{p}\')">'
            f'{PLAT_NAME.get(p,p)} <span class="cnt">{len(kept)}</span></button>')

        # 保留条目表格
        rows = []
        for x in kept:
            rows.append(f'''<tr>
              <td class="reason r-{esc(x.get("_clean_reason"))}">{esc(x.get("_clean_reason"))}</td>
              <td class="au">{esc(item_author(x))}</td>
              <td class="txt">{esc(item_text(x)[:200])}</td>
              <td class="st">{esc(item_stats(x))}</td>
              <td class="kw">{esc(x.get("_keyword",""))}</td>
              <td>{f'<a href="{esc(item_url(x))}" target="_blank">原文</a>' if item_url(x) else ''}</td>
            </tr>''')
        kept_table = "".join(rows) or '<tr><td colspan="6" class="empty">无数据</td></tr>'

        # 被淘汰样本（每类最多展示 12 条）
        dropped = classify_dropped(raw, set(), rules)
        drop_blocks = []
        for reason, items in dropped.items():
            if not items:
                continue
            lis = "".join(
                f'<li><span class="dkw">[{esc(x.get("_keyword",""))}]</span> {esc(item_text(x)[:90])}</li>'
                for x in items[:12])
            more = f'<li class="more">… 共 {len(items)} 条</li>' if len(items) > 12 else ''
            drop_blocks.append(
                f'<div class="drop-group"><h4>{reason} <span class="dn">{len(items)}</span></h4><ul>{lis}{more}</ul></div>')
        drop_html = "".join(drop_blocks) or '<p class="empty">无淘汰项</p>'

        rate = round(pr.get("kept", 0) / pr.get("raw", 1) * 100) if pr.get("raw") else 0
        panels_html.append(f'''<div class="panel{" active" if i == 0 else ""}" id="panel-{p}">
          <div class="summary">
            原始 <b>{pr.get("raw",0)}</b> 条 → 清洗后保留 <b class="keep">{pr.get("kept",0)}</b> 条
            （保留率 <b>{rate}%</b>）　淘汰明细：{esc(pr.get("drop_detail",{}))}
          </div>
          <h3>✓ 保留的 {len(kept)} 条（这些将进入第3节分析）</h3>
          <table class="dt">
            <thead><tr><th>保留原因</th><th>作者</th><th>内容</th><th>互动</th><th>来源词</th><th></th></tr></thead>
            <tbody>{kept_table}</tbody>
          </table>
          <h3 class="drop-title">✗ 被淘汰样本（人工核验过滤是否准确）</h3>
          <div class="drops">{drop_html}</div>
        </div>''')

    total = report["total_kept"]
    total_raw = report["total_raw"]

    doc = f'''<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>清洗结果审阅 · {esc(project["meta"].get("name",pid))}</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ font-family: -apple-system,"PingFang SC",sans-serif; margin:0; background:#f5f6f8; color:#1a1a2e; }}
  .hd {{ background:#fff; padding:20px 28px; border-bottom:1px solid #e5e7eb; position:sticky; top:0; z-index:10; }}
  .hd h1 {{ margin:0 0 6px; font-size:20px; }}
  .hd .big {{ font-size:15px; color:#555; }}
  .hd .big b {{ color:#e63946; font-size:22px; }}
  .hd .big .keep {{ color:#2a9d8f; }}
  .tabs {{ padding:12px 28px 0; background:#fff; display:flex; gap:8px; flex-wrap:wrap; border-bottom:1px solid #e5e7eb; }}
  .tab {{ border:1px solid #d1d5db; background:#fff; padding:8px 16px; border-radius:8px 8px 0 0; cursor:pointer; font-size:14px; }}
  .tab.active {{ background:#1a1a2e; color:#fff; border-color:#1a1a2e; }}
  .tab .cnt {{ background:rgba(255,255,255,.2); padding:1px 7px; border-radius:10px; margin-left:4px; font-size:12px; }}
  .tab:not(.active) .cnt {{ background:#eef; color:#33a; }}
  .panel {{ display:none; padding:20px 28px; }}
  .panel.active {{ display:block; }}
  .summary {{ background:#fff; padding:12px 16px; border-radius:8px; margin-bottom:16px; font-size:14px; border-left:4px solid #2a9d8f; }}
  .summary b {{ color:#e63946; }} .summary .keep {{ color:#2a9d8f; }}
  h3 {{ font-size:16px; margin:18px 0 10px; }}
  h3.drop-title {{ color:#c1121f; }}
  table.dt {{ width:100%; border-collapse:collapse; background:#fff; border-radius:8px; overflow:hidden; font-size:13px; }}
  .dt th {{ background:#f0f1f4; padding:8px 10px; text-align:left; font-weight:600; position:sticky; top:118px; }}
  .dt td {{ padding:8px 10px; border-top:1px solid #eef0f3; vertical-align:top; }}
  .dt .reason {{ white-space:nowrap; font-size:12px; color:#2a9d8f; font-weight:600; }}
  .dt .au {{ white-space:nowrap; color:#4361ee; max-width:120px; overflow:hidden; text-overflow:ellipsis; }}
  .dt .txt {{ max-width:460px; line-height:1.5; }}
  .dt .st {{ white-space:nowrap; color:#888; font-size:12px; }}
  .dt .kw {{ white-space:nowrap; color:#e07b00; font-size:12px; }}
  .dt a {{ color:#4361ee; text-decoration:none; }}
  .empty {{ color:#aaa; text-align:center; padding:20px; }}
  .drops {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(320px,1fr)); gap:14px; }}
  .drop-group {{ background:#fff5f5; border:1px solid #ffd6d6; border-radius:8px; padding:12px 14px; }}
  .drop-group h4 {{ margin:0 0 8px; font-size:14px; color:#c1121f; }}
  .drop-group .dn {{ background:#c1121f; color:#fff; padding:1px 8px; border-radius:10px; font-size:12px; }}
  .drop-group ul {{ margin:0; padding-left:0; list-style:none; }}
  .drop-group li {{ font-size:12.5px; line-height:1.7; color:#555; border-bottom:1px dashed #f0dede; padding:2px 0; }}
  .drop-group li.more {{ color:#c1121f; font-weight:600; border:none; }}
  .dkw {{ color:#e07b00; }}
</style></head><body>
  <div class="hd">
    <h1>清洗结果审阅 · {esc(project["meta"].get("name",pid))}</h1>
    <div class="big">6 平台原始 <b>{total_raw}</b> 条 → 清洗后保留 <b class="keep">{total}</b> 条（整体保留 {report["keep_rate"]}%）。
    下方左侧是<b class="keep">保留</b>进入第3节的内容，右侧是<b>被淘汰</b>样本，请核验过滤是否准确。</div>
  </div>
  <div class="tabs">{"".join(tabs_html)}</div>
  {"".join(panels_html)}
  <script>
    function showTab(p) {{
      document.querySelectorAll('.panel').forEach(x=>x.classList.remove('active'));
      document.querySelectorAll('.tab').forEach(x=>x.classList.remove('active'));
      document.getElementById('panel-'+p).classList.add('active');
      event.target.closest('.tab').classList.add('active');
    }}
  </script>
</body></html>'''

    out = data_root / "clean_review.html"
    out.write_text(doc, encoding="utf-8")
    print(f"审阅页已生成: {out}")


if __name__ == "__main__":
    main()
