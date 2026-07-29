# 舆情监控管道 (Sentinel Pipeline)

一套「配置驱动、分节解耦」的多平台游戏舆情监控工具。覆盖 微博/抖音/B站/快手/小红书/贴吧 六平台，支持帖子+评论的采集、清洗、情感分析与可视化看板。

---

## 一、架构总览

```
第0节 建档          第1节 采集         第1.5节 评论      第2节 清洗        第3节 分析          第4节 看板
project.json  ──▶  raw/*.json   ──▶  comments/*.json ──▶ clean/*.json ──▶ analyzed/*.json ──▶ dashboard/local-data.js
（唯一配置源）      （原始抓取）        （高互动帖评论）    （四道过滤）      （四维情感标注）     （前端数据层）
```

**核心设计原则**：全管道不硬编码任何项目信息，所有规则从 `projects/<id>.project.json` 读取。换项目 = 换一份 project.json。

---

## 二、目录结构与文件契约

| 路径 | 角色 | 契约 |
|------|------|------|
| `projects/<id>.project.json` | **地基配置** | 见 `schemas/project.schema.md` |
| `schemas/project.schema.md` | 配置规范文档 | project.json 字段定义 |
| `sentiment_schema.md` | **情感分析规范** | 四维情感规则、Golden Set 样板 |
| `pipeline_collect.py` | 第1节 采集调度 | 读 project.json → 产出 `data/<id>/raw/*.json` |
| `pipeline_comments.py` | 第1.5节 评论采集 | 读 raw → 产出 `data/<id>/comments/*.json` |
| `pipeline_clean.py` | 第2节 清洗 | 读 raw + project.json → 产出 `data/<id>/clean/*.json` + `_clean_report.json` |
| `pipeline_analyze_auto.py` | 第3节 情感分析 | 读 clean + comments + project.json → 产出 `data/<id>/analyzed/**` + `_analysis_report.json` |
| `build_dashboard_data.py` | 第4节 看板数据 | 读 analyzed → 产出 `dashboard/local-data.js` |
| `dashboard/` | 本地态看板 | index.html + styles.css + app.js + local-data.js |
| `api_collectors.py` | 三方API采集器 | 抖音/快手(tikhub)、小红书(redfox) |
| `run_all.sh` | 一键运行 | 串起全部节点 |

### 每节的输入/输出契约（明确清晰）

```
第1节:  project.json          → data/<id>/raw/<platform>.json
第1.5节: raw/<platform>.json   → data/<id>/comments/<platform>_comments.json
第2节:  raw/ + project.json    → data/<id>/clean/<platform>.json  (+ _clean_report.json)
第3节:  clean/ + comments/ + project.json → data/<id>/analyzed/<platform>.json
                                            + data/<id>/analyzed/comments/<platform>_comments.json
                                            + data/<id>/analyzed/_analysis_report.json
第4节:  analyzed/**            → dashboard/local-data.js
```

每个 JSON 记录都带 `_sentiment`（正面/负面/疑问/中性）、`_topic_type`、`_category` 标注字段，字段命名跨节一致。

---

## 三、快速运行

```bash
# 一键跑完整管道
./run_all.sh aoxing

# 只从某节开始（数据已存在时）
./run_all.sh aoxing analyze      # 从第3节分析开始
./run_all.sh aoxing dashboard    # 只重新生成看板数据

# 启动本地看板
cd dashboard && python3 -m http.server 8765
# 浏览器访问 http://127.0.0.1:8765
```

单节手动运行：
```bash
python3 pipeline_clean.py --project aoxing
python3 pipeline_analyze_auto.py --project aoxing
python3 build_dashboard_data.py --project aoxing
```

---

## 四、接入新项目（通用流程）

假设要监控新游戏「XX手游」：

### 步骤1：建档（第0节）
复制 `projects/aoxing.project.json` 为 `projects/xx.project.json`，改写以下字段：

| 字段 | 说明 | 必改 |
|------|------|------|
| `meta.project_id` | 唯一标识（=目录名） | ✅ |
| `meta.project_name` | 显示名 | ✅ |
| `meta.product_type` | 品类（手游/动漫/电视剧/小说） | ✅ |
| `keywords.core/longtail` | 核心词+长尾词 | ✅ |
| `anchors` | 锚点词（IP名、玩法名、专属梗） | ✅ |
| `anchors_combo` | 需与IP同现的歧义词 | 视情况 |
| `excludes.hard` | 硬排除（同名竞品/歧义IP） | ✅ |
| `excludes.require_anchor` | 强歧义词（需配合锚点） | 视情况 |
| `sentiment_rules.official_authors` | 官方运营号列表 | ✅ |
| `sentiment_rules.negative_patterns` | 项目专属负面词（竞品名等） | 部分 |
| `sentiment_rules.positive_patterns` | 项目专属正面词 | 部分 |
| `topic_types` | 话题维度 | ✅ |

### 步骤2：情感规则复用
`sentiment_rules` 中的**通用规则**（好玩/推荐/缝合/卡顿/什么时候上线等）可直接从 aoxing 复制。只需替换：
- 竞品名（如 aoxing 的"和平精英/三角洲/光遇" → 换成新项目的竞品）
- 项目梗文化词（如"股东品鉴/来财行动"）
- 官方号列表

详见 `sentiment_schema.md` 的「项目适配指南」和「通用正则」章节。

### 步骤3：跑管道
```bash
./run_all.sh xx
```

### 步骤4：人工校验 + 迭代
参考 aoxing 的迭代经验：抽检各平台各情感的样本，把误判 case 补进 project.json 的正则，重跑第3节即可（无需重新采集）。

---

## 五、打包方式

### 方式A：源码打包（推荐，便于二次开发）
```bash
cd /Users/wangyueyao/Desktop/舆情监控
tar --exclude='pipeline/data' \
    --exclude='pipeline/__pycache__' \
    --exclude='*.env' \
    --exclude='.venv' \
    -czf sentinel_pipeline.tar.gz pipeline/
```
包含：全部脚本 + schema + 看板前端 + 一份样例 project.json。  
**排除**：data/（数据）、*.env（密钥）、缓存。

### 方式B：看板静态包（只分享结果）
```bash
# dashboard/ 目录已自包含（local-data.js 内嵌数据）
# 直接打包 dashboard/ 即可离线打开或部署到静态托管
tar -czf dashboard_snapshot.tar.gz pipeline/dashboard/
```
接收方解压后 `python3 -m http.server` 或直接用浏览器打开即可，无需管道环境。

### 密钥管理
三方API密钥存于 `.redfox_env`/`.tikhub_env` 等（已 chmod 600 + .gitignore）。打包时**务必排除**，接收方需自行配置自己的密钥。

---

## 六、升级为终局态（Terminal 托管）的准备

当前是**本地态**（脚本 + 静态HTML + localhost）。升级到 Terminal 托管需要：

### 已就绪 ✅
- **配置驱动架构**：换项目只需换 project.json，无代码改动
- **分节解耦**：每节独立可调用，输入输出契约清晰
- **数据层隔离**：看板通过 `window.__LOCAL_DASHBOARD_DATA__` 消费数据，只需把数据源从静态 js 换成 API fetch
- **情感规范固化**：sentiment_schema.md 可直接转为 LLM system prompt

### 待补 🔧
1. **数据源改造**：`dashboard/app.js` 目前读 `local-data.js`（静态注入）。Terminal 态改为：
   ```js
   fetch(`/api/dashboard?project=${projectId}`).then(r => r.json())
   ```
   数据结构完全一致，改动量小。

2. **第0节自动建档**：当前 project.json 靠人工填写。Terminal 态需要一个 AI 建档服务：输入项目名 → LLM 生成关键词/锚点/排除词草稿 → Web 确认页校准 → 落库。

3. **采集节的浏览器托管**：微博/B站/贴吧走浏览器采集，本地态需人工介入。Terminal 态需接入托管浏览器（如云端 Playwright + 登录态管理）。

4. **任务调度**：把 `run_all.sh` 的串行逻辑改为可编排的任务队列（支持定时、断点续跑、多项目并发）。

5. **多项目管理**：`data/<project_id>/` 已按项目隔离，Terminal 态加一层项目注册表 + 权限即可。

6. **持久化**：本地态用文件系统。Terminal 态建议把 analyzed 结果和标注写入数据库，便于查询和增量更新。

### 迁移路径
```
本地态(现在)  →  半托管(数据源换API, 建档仍手工)  →  全托管(AI建档+云采集+调度)
```
关键：由于架构已做到「配置驱动 + 分节解耦」，迁移是**渐进式**的，每一步都能独立验证，不需要推倒重来。

---

## 七、当前项目状态（aoxing 样板）

| 节 | 状态 | 产出 |
|----|------|------|
| 第0节 建档 | ✅ | aoxing.project.json（4维情感规则+锚点+排除） |
| 第1节 采集 | ✅ | 402条帖子（6平台） |
| 第1.5节 评论 | ✅ | 2608条原始评论 |
| 第2节 清洗 | ✅ | 四道过滤 |
| 第3节 分析 | ✅ | 帖子402 + 评论1735（去重+过滤后），四维情感 |
| 第4节 看板 | ✅ | 浅色主题，时间筛选，点击展开，评论关联父帖 |

情感分布（帖子+评论）：正面 361 / 负面 48 / 疑问 210 / 中性 1518

---

*管道版本 v1.0 | 本地态 | 基于奥星热浪项目建成并经3轮人工校验*
