# SeekDB 课程实验

数据库系统课程「数智系统综合应用实验」的代码与文档仓库。

- 课程：数据库系统（计算机科学与技术学院）
- 小组成员：张添富（组长，202400130229）、于振尧（202400130142）、苑博为（202400130078）
- 综合应用选题：基于 SeekDB 的智能课程管理与学习知识库系统（阶段二配套实验 1：RAG）

## 实验进度

| 阶段 | 内容 | 状态 |
| --- | --- | --- |
| 实验 0 | 环境配置与认识向量：建库、建集合、增删改查、向量 Top-K | 已完成 |
| 阶段二 | 三选一，选定实验 1：RAG 检索增强生成 | 已完成（代码 + 实测记录） |
| 阶段三 | 综合应用开发：智能课程管理与学习知识库系统 | 已完成（代码 + 云端实测通过） |
| 实验 3 | 中文语义查询与语义检索（BGE + SeekDB 召回与评测，20 Query / 100 Passage / 40 Gold） | 已完成（10 个脚本 + 全流程实测） |

## 运行环境

| 组件 | 版本 |
| --- | --- |
| 操作系统 | Ubuntu 24.04 LTS（VMware 虚拟机） |
| Python | 3.12.x |
| 虚拟环境 | venv（`.venv`） |
| pyseekdb | 1.4.0.post1 |
| sentence-transformers | 6.1.0 及以上（实验 1 与阶段三使用） |
| Embedding | bge-small-zh-v1.5，512 维，CPU |
| 业务库 | MySQL 8.0（阶段三） |

初始化环境：

```bash
cd ~/seekdb-labs/lab0
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## 目录结构

```
seekdb-course-labs/
├── README.md
├── requirements.txt
├── lab0_basics/               # 实验 0：环境配置与认识向量
│   ├── 00_check_env.py        # 环境检查：操作系统、Python、pyseekdb
│   ├── 01_seekdb_basics.py    # 建库建集合、插入、查询、更新、删除
│   └── reference_output.txt   # 参考输出（本机实测）
├── lab1_rag/                  # 实验 1：RAG（00~09 十个脚本 + 实测记录）
├── lab3_semantic/             # 实验 3：中文语义查询与语义检索（00~09 + model_path.py）
│   ├── 00_check_env.py        # 环境检查：Python/pyseekdb/BGE/设备
│   ├── 01_semantic_similarity_demo.py   # 4 句相似度演示（Cosine 与 L2 等价）
│   ├── 02_prepare_semantic_dataset.py   # 生成 20 Query / 100 Passage / 40 Gold
│   ├── 03_build_semantic_seekdb.py      # BGE 编码 100 条并写入 SeekDB
│   ├── 04_single_semantic_query.py      # q001 单条查询
│   ├── 05_evaluate_semantic_retrieval.py# Recall/Hit/MRR 批量评价
│   ├── 06_paraphrase_query_test.py      # Original/Colloquial/SemanticRewrite 对比
│   ├── 07_error_analysis.py             # 错误案例分析
│   ├── 08_keyword_vs_semantic.py        # 词面 TF-IDF 与语义检索对比
│   ├── 09_final_summary.py              # 汇总输出 output/experiment3_final_summary.*
│   └── README.md              # 实验 3 运行说明
├── course_kb/                 # 阶段三：智能课程管理与学习知识库系统（题目二）
│   ├── app.py                 # Flask 应用：路由、权限、业务逻辑、异常处理
│   ├── db.py                  # MySQL 连接与事务
│   ├── rag.py                 # 切块 / BGE 向量化 / SeekDB 读写 / 权限过滤检索
│   ├── schema.sql             # 6 张业务表 + 外键 + 索引
│   ├── seed.py                # 演示数据与向量初始化
│   ├── check_consistency.py   # 两库一致性自检
│   ├── run.sh                 # 建表 + 灌数据 + 启动
│   ├── templates/ static/     # 页面模板与样式
│   └── README.md              # 题目二的详细说明（需求对照、索引设计、演示脚本）
└── docs/                      # 实验报告与验收文档
    ├── 实验0_实验报告.docx
    ├── 实验3_语义查询实验报告.docx
    ├── 题目二_智能课程管理与学习知识库实验报告.docx
    ├── 阶段性实验报告.docx
    └── 实验1_RAG实验报告.md
```

## 实验 0 运行方式

```bash
cd lab0_basics
python 00_check_env.py
python 01_seekdb_basics.py
```

三个任务通过对 `01_seekdb_basics.py` 做单点修改完成，不需要新建文件：

1. 任务 1：`query_vector` 改为 `[0.00, 1.00, 0.00]`，预期 database 排第一（距离 0.0）。
2. 任务 2：`query_vector` 改为 `[0.95, 0.05, 0.00]`，预期 banana 排第一（距离约 0.0）。
3. 任务 3：`where` 改为 `{"score": {"$gte": 95}}`，预期只剩 apple（95）与 database（98）。

## 实验 3 运行方式

```bash
cd lab3_semantic
source ../course_kb/.venv/bin/activate
export BGE_MODEL_PATH=$HOME/Desktop/seekdb-labs/models/bge-small-zh-v1.5
for s in 00 01 02 03 04 05 06 07 08 09; do python ${s}_*.py || break; done
```

完整说明见 `lab3_semantic/README.md`。

## 阶段三：题目二运行方式

详见 `course_kb/README.md`，最短路径：

```bash
cd course_kb
pip install -r requirements.txt
export MYSQL_USER=seekdb MYSQL_PASSWORD='Seekdb@2026' MYSQL_DB=course_kb
export SEEKDB_PATH=/tmp/seekdb_course_kb
export EMBED_MODEL=~/seekdb-labs/models/bge-small-zh-v1.5
bash run.sh          # 建表 → 灌演示数据 → http://127.0.0.1:5000
```

测试账号（密码 `123456`）：教师 `t_zhang`（张启明）、`t_li`（李文博）；学生 `s_zhangtf`（张添富）、`s_yuzy`（于振尧）、`s_yuanbw`（苑博为）、`s_linxy`（林小雨）。

## 注意事项

- 数据目录必须放在本地磁盘（如 `~/seekdb-labs/`、`/tmp/`），不要放在 VMware 共享文件夹、`/mnt/*` 或网络盘，否则会报 `seekdb_open failed: code=-1`。
- `pyseekdb 1.4.0.post1` 的 `AdminClient` 没有 `close()`；程序结束前用 `del` + `gc.collect()` 释放对象，避免解释器退出时打印清理警告。
- Ubuntu 24.04 默认没有 `gedit`，需要图形编辑器时用 `gnome-text-editor`。
- 向量维度与集合定义必须一致，集合声明 3 维时写入 4 维会报 `Invalid argument code=1210`。
- Ubuntu 的 MySQL 8.0 里 root 默认走 `auth_socket`，应用连接请另建业务账号（见 `course_kb/README.md` 第三节）。

## 后续计划

- 补齐 `lab1_rag/`：BGE 编码、CMRC 切块、SeekDB 建库、Recall@K 评价、RAG Prompt 与模型调用。
- 阶段三系统在虚拟机内联调，补运行截图与验收演示记录。

