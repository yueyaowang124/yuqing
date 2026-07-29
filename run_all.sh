#!/usr/bin/env bash
# 舆情监控管道 · 一键运行脚本
# 用法: ./run_all.sh <project_id> [起始节]
#   ./run_all.sh aoxing          # 从头跑完整管道
#   ./run_all.sh aoxing analyze  # 只从第3节(分析)开始跑
#
# 节点: collect(采集) → comments(评论) → clean(清洗) → analyze(分析) → dashboard(看板数据)

set -e

PROJECT="${1:-aoxing}"
START="${2:-collect}"
PIPELINE_DIR="$(cd "$(dirname "$0")" && pwd)"
PYTHON="${PYTHON:-python3}"

cd "$PIPELINE_DIR"

echo "════════════════════════════════════════"
echo "  舆情监控管道 · 项目: $PROJECT"
echo "  起始节点: $START"
echo "════════════════════════════════════════"

# 检查 project.json 是否存在
if [ ! -f "projects/${PROJECT}.project.json" ]; then
  echo "❌ 找不到 projects/${PROJECT}.project.json"
  echo "   请先完成第0节建档（参考 schemas/project.schema.md）"
  exit 1
fi

should_run() {
  local order=("collect" "comments" "clean" "analyze" "dashboard")
  local start_idx=0 cur_idx=0 i=0
  for s in "${order[@]}"; do
    [ "$s" == "$START" ] && start_idx=$i
    [ "$s" == "$1" ] && cur_idx=$i
    i=$((i+1))
  done
  [ $cur_idx -ge $start_idx ]
}

# 第1节 采集
if should_run collect; then
  echo ""; echo "▶ [1/5] 采集 (collect)"
  $PYTHON pipeline_collect.py --project "$PROJECT" || echo "  ⚠️ 采集节报错（可能需要人工介入浏览器采集）"
fi

# 第1.5节 评论采集
if should_run comments; then
  echo ""; echo "▶ [2/5] 评论采集 (comments)"
  $PYTHON pipeline_comments.py --project "$PROJECT" || echo "  ⚠️ 评论采集节报错"
fi

# 第2节 清洗
if should_run clean; then
  echo ""; echo "▶ [3/5] 清洗 (clean)"
  $PYTHON pipeline_clean.py --project "$PROJECT"
fi

# 第3节 分析
if should_run analyze; then
  echo ""; echo "▶ [4/5] 情感分析 (analyze)"
  $PYTHON pipeline_analyze_auto.py --project "$PROJECT"
fi

# 第4节 看板数据生成
if should_run dashboard; then
  echo ""; echo "▶ [5/5] 看板数据生成 (dashboard)"
  $PYTHON build_dashboard_data.py --project "$PROJECT"
  echo ""
  echo "✓ 管道执行完毕。启动看板预览："
  echo "  cd dashboard && $PYTHON -m http.server 8765"
  echo "  然后访问 http://127.0.0.1:8765"
fi
