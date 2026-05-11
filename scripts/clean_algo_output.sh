#!/usr/bin/env bash
# 清理算法生成的所有输出文件，恢复到初始状态（无数据）
# 用法: bash scripts/clean_algo_output.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT_DIR="$(dirname "$SCRIPT_DIR")"
BM4_DIR="$ROOT_DIR/bm4"

dirs=(
  "$BM4_DIR/BM4Output"
  "$BM4_DIR/ParamIdentificationOutput"
  "$BM4_DIR/HomoAggOutput"
  "$BM4_DIR/HeterAggOutput"
  "$BM4_DIR/PFoutput"
)

echo "清理算法生成目录..."
for dir in "${dirs[@]}"; do
  if [ -d "$dir" ]; then
    rm -rf "$dir"
    echo "  已删除: ${dir#$ROOT_DIR/}"
  fi
done

echo "清理完成。重新启动 Web 服务后所有页面将显示空状态。"
