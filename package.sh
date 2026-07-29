#!/usr/bin/env bash
# 舆情监控管道 · 打包脚本
# 用法:
#   ./package.sh source     打包源码（供二次开发，排除数据和密钥）
#   ./package.sh dashboard  打包看板静态快照（供分享结果）
#   ./package.sh            默认打包源码

set -e
PIPELINE_DIR="$(cd "$(dirname "$0")" && pwd)"
PARENT_DIR="$(dirname "$PIPELINE_DIR")"
MODE="${1:-source}"
STAMP="$(date +%Y%m%d_%H%M)"

cd "$PARENT_DIR"

case "$MODE" in
  source)
    OUT="sentinel_pipeline_${STAMP}.tar.gz"
    echo "打包源码 → $OUT"
    tar --exclude='pipeline/data' \
        --exclude='pipeline/__pycache__' \
        --exclude='pipeline/.venv' \
        --exclude='pipeline/*.env' \
        --exclude='pipeline/.redfox_env' \
        --exclude='pipeline/.tikhub_env' \
        --exclude='pipeline/.tikhub_douyin_env' \
        --exclude='pipeline/.tikhub_xhs_env' \
        --exclude='pipeline/.DS_Store' \
        --exclude='pipeline/dashboard/local-data.js' \
        -czf "$OUT" pipeline/
    echo "✓ 已生成 $PARENT_DIR/$OUT"
    echo "  含: 脚本 + schema + 看板前端 + 样例project.json"
    echo "  排除: data/ 数据、*.env 密钥、缓存"
    ;;
  dashboard)
    OUT="dashboard_snapshot_${STAMP}.tar.gz"
    echo "打包看板快照 → $OUT"
    tar --exclude='.DS_Store' -czf "$OUT" -C pipeline dashboard/
    echo "✓ 已生成 $PARENT_DIR/$OUT"
    echo "  接收方解压后: cd dashboard && python3 -m http.server，或直接浏览器打开 index.html"
    ;;
  *)
    echo "未知模式: $MODE（可选 source / dashboard）"
    exit 1
    ;;
esac
