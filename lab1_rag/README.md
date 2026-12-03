# 实验 1：RAG 检索增强生成

本目录用于存放实验 1 的代码，按指导书 00→09 顺序推进：

| 文件 | 作用 |
| --- | --- |
| `00_check_env.py` | 检查 pyseekdb、sentence-transformers、datasets、openai 版本 |
| `01_embedding_test.py` | BGE 文本向量与相似度基础测试 |
| `02_tiny_retrieval.py` | BGE + SeekDB 最小语义检索 |
| `03_prepare_cmrc.py` | CMRC2018 数据清洗 |
| `04_chunk_cmrc.py` | 文本切块与 Gold Chunk |
| `05_build_seekdb.py` | 构建 SeekDB 向量知识库 |
| `06_retrieve.py` | 单问题 Top-K 检索 |
| `07_evaluate_topk.py` | 批量 Recall@K 评价 |
| `08_rag_without_llm.py` | 构造 RAG Prompt |
| `09_rag_with_llm.py` | 调用大模型完成回答（可选） |

状态：待补充。模型目录 `~/seekdb-labs/models/bge-small-zh-v1.5/` 与数据 `data/cmrc2018_train.json` 不入库。
