# SeekDB 实验3：中文语义查询与语义检索

本目录是实验 3 的 00~09 十个脚本（内容取自课程指导书，仅做了两处工程化调整）：

- 新增 `model_path.py`：自动在 `BGE_MODEL_PATH`、`~/seekdb-labs/models/bge-small-zh-v1.5`、`~/Desktop/seekdb-labs/models/bge-small-zh-v1.5` 中查找模型，找不到再报错。
- 修复 `06_paraphrase_query_test.py` 的结果缺少 `query_text` 字段的问题（原参考代码在 07/08 读取该字段时会 KeyError）。

## 运行方式（Ubuntu 24.04 虚拟机）

```bash
cd ~/Desktop/seekdb-labs/seekdb-course-labs/lab3_semantic
source ../course_kb/.venv/bin/activate      # 复用题目二的环境即可，已含 pyseekdb / sentence-transformers
export BGE_MODEL_PATH=$HOME/Desktop/seekdb-labs/models/bge-small-zh-v1.5   # 可选，自动查找也支持

python 00_check_env.py
python 01_semantic_similarity_demo.py
python 02_prepare_semantic_dataset.py
python 03_build_semantic_seekdb.py
python 04_single_semantic_query.py
python 05_evaluate_semantic_retrieval.py
python 06_paraphrase_query_test.py
python 07_error_analysis.py
python 08_keyword_vs_semantic.py
python 09_final_summary.py
```

说明：

- `02` 生成 `data/`，`03` 生成 `seekdb_lab3.db/`，`04~09` 生成 `output/`；这些都在当前目录，属本地磁盘。
- `09` 不重新跑模型，只汇总 05~08 的 JSON；最终结果在 `output/experiment3_final_summary.json` 与 `.md`。
- 想从头重跑：`rm -rf data output seekdb_lab3.db` 后再按 02 → 09 执行。

## 实测结果（Ubuntu 云主机，Python 3.12，CPU）

| 指标 | Original | Colloquial | Semantic Rewrite |
|---|---|---|---|
| Recall@1 | 0.5000 | 0.5000 | 0.4000 |
| Recall@3 | 0.9750 | 0.9500 | 0.9500 |
| Recall@5 | 1.0000 | 0.9750 | 1.0000 |
| Hit@1 | 1.0000 | 1.0000 | 0.8000 |
| Hit@3 | 1.0000 | 1.0000 | 1.0000 |
| MRR@10 | 1.0000 | 1.0000 | 0.9000 |

- 数据集：20 Query / 100 Passage / 40 条 Gold 关系，五种 role 各 20 条。
- Hard Negative：19/20 进入 Top-10，平均排名 4.63，没有一个排在首个 Gold 之前。
- 词面 TF-IDF 基线（Character 2/3-gram）：Original 的 R@3=0.6750、H@1=0.6000、MRR=0.7458；60 个 Query 变体中 Semantic 的首个 Gold 排名更好 19 次、Lexical 更好 1 次、相同 40 次。
- 详见 `docs/实验3_实验报告.docx`。