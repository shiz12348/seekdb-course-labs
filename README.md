# SeekDB 课程实验

数据库系统课程「数智系统综合应用实验」的代码与文档仓库。

- 课程：数据库系统（计算机科学与技术学院）
- 小组成员：张添富（组长，202400130229）、于振尧（202400130142）、苑博为（202400130078）
- 综合应用选题：基于 SeekDB 的智能课程管理与学习知识库系统（阶段二配套实验 1：RAG）

## 实验进度

| 阶段 | 内容 | 状态 |
| --- | --- | --- |
| 实验 0 | 环境配置与认识向量：建库、建集合、增删改查、向量 Top-K | 已完成 |
| 阶段二 | 三选一，选定实验 1：RAG 检索增强生成 | 进行中 |
| 阶段三 | 综合应用开发：智能课程管理与学习知识库系统 | 设计阶段 |

## 运行环境

| 组件 | 版本 |
| --- | --- |
| 操作系统 | Ubuntu 24.04 LTS（VMware 虚拟机） |
| Python | 3.12.x |
| 虚拟环境 | venv（`.venv`） |
| pyseekdb | 1.4.0.post1 |
| sentence-transformers | 6.1.0（实验 1 起使用） |
| Embedding | bge-small-zh-v1.5，512 维，CPU |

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
├── lab1_rag/                  # 实验 1：RAG（进行中）
└── docs/                      # 实验报告与阶段性材料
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

## 注意事项

- 数据目录必须放在本地磁盘（如 `~/seekdb-labs/`），不要放在 VMware 共享文件夹、`/mnt/*` 或网络盘，否则 `create_database` 会报 `seekdb_open failed: code=-1`。
- `pyseekdb 1.4.0.post1` 的 `AdminClient` 没有 `close()`；程序结束前用 `del` + `gc.collect()` 释放对象，避免解释器退出时打印清理警告。
- Ubuntu 24.04 默认没有 `gedit`，需要图形编辑器时用 `gnome-text-editor`。
- 向量维度与集合定义必须一致，集合声明 3 维时写入 4 维会报 `Invalid argument code=1210`。

## 后续计划

- 补齐 `lab1_rag/`：BGE 编码、CMRC 切块、SeekDB 建库、Recall@K 评价、RAG Prompt 与模型调用。
- 阶段三系统：MySQL 承载课程/选课/资料/分块/问答等关系表，SeekDB 承载 512 维向量，按课程号与权限做 metadata 过滤检索。
