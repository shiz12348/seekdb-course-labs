# 实验 1：RAG —— 从文本切块、向量检索到大模型回答

本目录是阶段二配套实验 1 的完整代码与实测记录。RAG = Retrieval-Augmented Generation：SeekDB 负责"找资料"，BGE 负责把文本变成可比较的向量，大模型只在最后一步根据检索到的资料生成答案。

## 一、脚本与运行顺序

| 序号 | 文件 | 做什么 | 关键产出 |
| --- | --- | --- | --- |
| 00 | `00_check_env.py` | 检查 Python 位置、包版本、CUDA | 环境自检输出 |
| 01 | `01_embedding_test.py` | 脱离数据库理解"文本→向量→相似度" | 文档矩阵 (3, 512)、问题向量 (1, 512) |
| 02 | `02_tiny_retrieval.py` | BGE 显式向量写入 SeekDB，最小语义检索闭环 | Top-1 命中图书馆开放时间 |
| 03 | `03_prepare_cmrc.py` | CMRC2018 清洗：取 300 篇文档、校验 answer_start | `data/cmrc_small.json` |
| 04 | `04_chunk_cmrc.py` | 固定长度切块 + 重叠，生成 Gold Chunk | `data/cmrc_chunks.json` |
| 05 | `05_build_seekdb.py` | 740 个 Chunk 向量化并写入 HNSW Collection | `seekdb_lab1.db` |
| 06 | `06_retrieve.py` | 单问题 Top-5 检索，看 Gold Chunk 排名 | 排名与 Recall@1/3/5 |
| 07 | `07_evaluate_topk.py` | 1104 个问题批量评价三类 Recall | `data/retrieval_evaluation.json` |
| 08 | `08_rag_without_llm.py` | Top-3 拼 Context，构造 Prompt（不调用模型） | `data/rag_prompt_example.txt` |
| 09 | `09_rag_with_llm.py` | 把 Prompt 发给 DeepSeek 生成答案（可选） | `data/rag_with_llm_result.json` |

按顺序执行：

```bash
python 00_check_env.py
python 01_embedding_test.py
python 02_tiny_retrieval.py
python 03_prepare_cmrc.py
python 04_chunk_cmrc.py --chunk-size 300 --overlap 100     # 基准组
python 05_build_seekdb.py
python 06_retrieve.py
python 07_evaluate_topk.py
python 08_rag_without_llm.py
# python 09_rag_with_llm.py     # 需要 DEEPSEEK_API_KEY
```

## 二、环境与数据准备

```bash
mkdir -p ~/seekdb-labs/lab1/data && cd ~/seekdb-labs/lab1
python3 -m venv .venv && source .venv/bin/activate
pip install "pyseekdb==1.4.0.post1" "sentence-transformers==6.1.0" "datasets==5.0.1" "openai==3.17.0"

# 模型：~/seekdb-labs/models/bge-small-zh-v1.5（离线目录）
# 数据：CMRC2018 训练集，放在 data/cmrc2018_train.json
curl -L -o data/cmrc2018_train.json \
  https://raw.githubusercontent.com/ymcui/cmrc2018/master/squad-style-data/cmrc2018_train.json
```

模型路径默认是 `~/seekdb-labs/models/bge-small-zh-v1.5`；放在别处时用环境变量覆盖，不必改代码：

```bash
export BGE_MODEL_PATH=/path/to/bge-small-zh-v1.5
```

## 三、基准组实测结果（chunk_size=300，overlap=100）

| 项目 | 实测值 |
| --- | --- |
| CMRC 原始 article 数 | 2403 |
| 保留文档数 / 有效问题数 | 300 / 1104 |
| 剔除异常问答 | 2（answer_start 与答案文字错位） |
| Chunk 数 | 740（平均每篇 2.47） |
| Gold Chunk 覆盖率 | 1.0000（1104/1104） |
| Embedding 矩阵 | (740, 512) |
| Embedding 生成耗时 | 28.28 秒（CPU） |
| 写入 SeekDB + 刷新索引 | 1.18 秒 + 0.02 秒 |
| SeekDB 记录数 | 740，与 Chunk 数一致 |

三类 Recall@K：

| 指标 | Recall@1 | Recall@3 | Recall@5 |
| --- | --- | --- | --- |
| Gold Document | 0.9303 | 0.9574 | 0.9683 |
| Answer Text | 0.7699 | 0.9239 | 0.9475 |
| Gold Chunk | 0.7591 | 0.9212 | 0.9438 |

**为什么三类指标差这么多**：Gold Document 只要求"命中正确的那篇文章"，一篇文档有 2~3 个 Chunk，只要命中任意一个就算成功；Answer Text 要求"检索文本里出现标准答案那几个字"，受答案是否被切断影响；Gold Chunk 最严格，必须命中官方 answer_start 圈定的那一个块，所以最低。三者依次收紧，符合"越严格命中越难"的直觉。

## 四、参数对比实验（学生实测）

| chunk_size | overlap | Chunk 数 | Gold 覆盖率 | Gold Chunk R@1 | R@3 | R@5 |
| --- | --- | --- | --- | --- | --- | --- |
| 300 | 100（基准） | 740 | 1.0000 | 0.7591 | 0.9212 | 0.9438 |
| 300 | 50 | 692 | 0.9946（6 题缺失） | 0.7418 | 0.9121 | 0.9321 |
| 300 | 0 | 651 | 0.9674（36 题缺失） | 0.7545 | 0.8841 | 0.9058 |
| 150 | 50 | 1460 | 0.9755（27 题缺失） | 0.6576 | 0.8705 | 0.9149 |
| 500 | 100 | 421 | 1.0000 | 0.8514 | 0.9293 | 0.9457 |

对应 Gold Document 的 Recall@1/3/5：300/100 为 0.9303/0.9574/0.9683，300/50 为 0.9139/0.9493/0.9647，300/0 为 0.9049/0.9384/0.9529，150/50 为 0.9457/0.9665/0.9810，500/100 为 0.9022/0.9366/0.9520。

**趋势分析**（这是实验报告要写的部分）：

1. **overlap 决定"答案会不会被切断"**。overlap=0 时覆盖率掉到 0.9674，36 个问题的答案正好跨在两个块的交界处，谁也装不下完整答案；overlap=50 还剩 6 个；overlap=100 覆盖率 1.0000。这是最直接的一条因果。
2. **chunk 变小，块数变多，检索更难却也更容易"沾到"正确文档**。150/50 切出 1460 块，Gold Chunk Recall@1 从 0.7591 掉到 0.6576——候选池翻倍，语义相近的小块互相挤占 Top-1；但 Gold Document Recall 反而升到 0.9457，因为同一篇文章现在有更多块被召回，命中同一篇的概率上升。
3. **chunk 变大，单块信息更完整，Top-1 更准但成本更高**。500/100 只有 421 块，Gold Chunk R@1 升到 0.8514，因为答案更容易和上下文待在同一个块里；代价是单块 500 字、上下文更长，喂给大模型的 token 成本上升，噪声也更多。
4. **Recall@3 和 @5 普遍比 @1 高 10~18 个百分点**，说明 BGE 常把正确块放在第 2~5 名；但 Top-K 不是越大越好，K 增大意味着上下文变长、token 变贵、无关片段干扰大模型。

结论：本数据集上 `300/100` 是覆盖率与精度的平衡点；若更在意 Top-1 精度且能接受更长上下文，可用 `500/100`。

## 五、失败案例分析

- **语义相关 ≠ 含答案**：问题"范廷颂是什么时候被任为主教的？"，Gold Chunk 是 `doc_0000_c000`，但它排第 3。前两名是同一篇文章的其它段落，语义上都在讲"范廷颂生平"，很像，却缺少"1963 年被任为主教"这句。这说明向量相似度衡量的是"主题接近"，不是"是否包含答案"。
- **答案跨块直接丢失**：`TRAIN_54_QUERY_2`（安雅·罗素合作过的香港杂志）在 300/100 下 Top-5 里完全没有 Gold Chunk，原因是答案"《Jet》、《东方日报》、《Elle》"被切块边界截断，任何单块都不完整。
- **Top-1 未命中 266 题**（占 24.1%），但 R@5 已达 0.9438，说明主要瓶颈在排序而非召回——这正是引入 reranker 或混合检索（BM25 + 向量）的动机。

## 六、RAG Prompt 与 09 的边界

08 的 Prompt 结构：`要求（只依据资料、不许编造、不足则拒答） + [资料1..3]（标题 / Chunk ID / 内容） + 用户问题`。标准答案只用于事后评价，绝不会写进 Prompt。实测 Top-3 Context 已包含"1963年"，所以 09 阶段模型只需抽取。

09 需要 `DEEPSEEK_API_KEY`，Key 只放环境变量，不写进源码与截图；无 Key 时跳过 09 不影响主实验分。

## 七、常见问题

- **`seekdb_open failed: code=-1`**：数据库目录落在了网络盘或共享文件夹。`seekdb_lab1.db` 必须放在本地磁盘（虚拟机内的 `~/seekdb-labs/lab1` 可以，`/mnt/hgfs` 不行）。
- **07 报"仍然存在没有 Gold Chunk 的问题"**：这是严格模式的设计。做参数对比（overlap 变小）时加 `--allow-missing-gold`，缺失的问题按未命中计入。
- **`datasets` 装完 `transformers` 报 huggingface-hub 版本冲突**：本实验只在 00 里读取 `datasets` 的版本号，不实际使用该库；若冲突，先 `pip install -U "huggingface-hub>=2.4" scikit-learn`，或直接卸载 `datasets` 不影响 01–09。
- **程序访问 huggingface.co**：说明没有 `local_files_only=True` 或模型目录不完整，按本目录代码执行即可离线加载。
