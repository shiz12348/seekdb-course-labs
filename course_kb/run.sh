#!/usr/bin/env bash
# 一键：建表 → 灌演示数据 → 启动 Web 服务
# 用法：bash run.sh            （默认 http://127.0.0.1:5000）
set -e

cd "$(dirname "$0")"

# 1) 依赖（如已装可注释掉）
# python3 -m pip install -r requirements.txt

# 2) 环境变量：数据库账号、向量库目录、模型路径
export MYSQL_HOST="${MYSQL_HOST:-127.0.0.1}"
export MYSQL_PORT="${MYSQL_PORT:-3306}"
export MYSQL_USER="${MYSQL_USER:-root}"
export MYSQL_PASSWORD="${MYSQL_PASSWORD:-Seekdb@2026}"
export MYSQL_DB="${MYSQL_DB:-course_kb}"
# 注意：SeekDB 数据目录必须放本地磁盘（/tmp 可以），不能放网络盘或共享文件夹
export SEEKDB_PATH="${SEEKDB_PATH:-/tmp/seekdb_course_kb}"
export EMBED_MODEL="${EMBED_MODEL:-$(cd .. && pwd)/models/bge-small-zh-v1.5}"
# 可选：配置后问答走大模型，不配则降级为检索片段摘要
# export DEEPSEEK_API_KEY=sk-xxxx

python3 - <<'PY'
import db
print("建表：执行 schema.sql ...")
n = db.init_schema()
print(f"完成，共执行 {n} 条语句")
PY

python3 seed.py

echo
echo "启动 Web 服务： http://127.0.0.1:5000"
python3 app.py
