#!/bin/bash
# MLNF-Mem 一键启动脚本

echo "=========================================="
echo "  MLNF-Mem 记忆中枢 V2.3"
echo "  最小闭环验证"
echo "=========================================="

cd "$(dirname "$0")"

echo ""
echo "[1/2] 验证模块注册表..."
python3 -m src.module_registry
if [ $? -ne 0 ]; then
    echo "❌ 模块注册表验证失败"
    exit 1
fi

echo ""
echo "[2/2] 运行最小闭环..."
python3 -m src.main
if [ $? -eq 0 ]; then
    echo ""
    echo "✅ MLNF-Mem 最小闭环验证通过"
else
    echo "❌ 最小闭环运行失败"
    exit 1
fi