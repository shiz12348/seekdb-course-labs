import gc
import json
import os
import time
from pathlib import Path

import pyseekdb
from sentence_transformers import SentenceTransformer

MODEL_PATH = Path(
    os.environ.get(
        "BGE_MODEL_PATH",
        Path.home() / "seekdb-labs" / "models" / "bge-small-zh-v1.5",
    )
)
DATA_PATH = Path("./data/cmrc_chunks.json")
DB_PATH = Path("./seekdb_lab1.db")
DATABASE_NAME = "lab1"
COLLECTION_NAME = "cmrc_chunks"
TOP_K = 5
QUERY_INSTRUCTION = "为这个句子生成表示以用于检索相关文章："

print("=" * 60)
print("实验1：CMRC2018 单问题真实检索")
print("=" * 60)

if not MODEL_PATH.exists():
    raise FileNotFoundError(f"\n找不到本地模型：\n{MODEL_PATH}")
if not DATA_PATH.exists():
    raise FileNotFoundError(f"\n找不到数据文件：\n{DATA_PATH}")
if not DB_PATH.exists():
    raise FileNotFoundError(
        "\n找不到 SeekDB 数据库：\n"
        f"{DB_PATH}\n\n"
        "请先运行 05_build_seekdb.py"
    )
print("① 文件检查成功")

with open(DATA_PATH, "r", encoding="utf-8") as f:
    data = json.load(f)
qa_pairs = data["qa_pairs"]
print("问题总数：", len(qa_pairs))

qa = qa_pairs[0]
question = qa["question"]
answer_texts = qa["answer_texts"]
gold_chunk_ids = qa["gold_chunk_ids"]

print("\n② 选择测试问题")
print("问题ID：", qa["id"])
print("问题：", question)
print("标准答案：", answer_texts)
print("Gold Chunk ID：", gold_chunk_ids)

print("\n③ 正在从本地加载 BGE 模型")
model_start = time.perf_counter()
model = SentenceTransformer(
    str(MODEL_PATH),
    device="cpu",
    local_files_only=True,
)
model_end = time.perf_counter()
print("模型加载成功")
print("模型加载耗时：", f"{model_end - model_start:.4f}", "秒")

query_text = QUERY_INSTRUCTION + question
print("\n④ 正在生成查询向量")
embedding_start = time.perf_counter()
query_embedding = model.encode(
    [query_text],
    normalize_embeddings=True,
    convert_to_numpy=True,
)[0]
embedding_end = time.perf_counter()
print("查询向量维度：", len(query_embedding))
print("查询向量生成耗时：", f"{embedding_end - embedding_start:.4f}", "秒")

if len(query_embedding) != 512:
    raise ValueError(
        "查询向量维度异常。"
        f"预期=512，实际={len(query_embedding)}"
    )

print("\n⑤ 正在打开已有 SeekDB")
client = pyseekdb.Client(
    path=str(DB_PATH),
    database=DATABASE_NAME,
)
collection = client.get_collection(
    name=COLLECTION_NAME,
    embedding_function=None,
)
print("SeekDB 打开成功")
print("Collection 名称：", COLLECTION_NAME)
print("Collection 向量维度：", collection.dimension)
print("Collection 记录数量：", collection.count())

print(f"\n⑥ 执行 Top-{TOP_K} 向量检索")
search_start = time.perf_counter()
results = collection.query(
    query_embeddings=query_embedding.tolist(),
    n_results=TOP_K,
    include=["documents", "metadatas", "distances"],
)
search_end = time.perf_counter()
print("检索完成")
print("SeekDB 检索耗时：", f"{search_end - search_start:.6f}", "秒")

returned_ids = results["ids"][0]
returned_documents = results["documents"][0]
returned_metadatas = results["metadatas"][0]
returned_distances = results["distances"][0]

gold_chunk_id_set = set(gold_chunk_ids)
first_gold_rank = None

print("\n" + "=" * 60)
print(f"Top-{TOP_K} 检索结果")
print("=" * 60)

for i in range(len(returned_ids)):
    rank = i + 1
    chunk_id = returned_ids[i]
    is_gold = chunk_id in gold_chunk_id_set
    if is_gold and first_gold_rank is None:
        first_gold_rank = rank

    print("\n" + "-" * 60)
    print(f"第 {rank} 名")
    print("Chunk ID：", chunk_id)
    print("是否 Gold Chunk：", is_gold)
    print("距离：", returned_distances[i])
    print("所属原始文档：", returned_metadatas[i]["doc_id"])
    print("标题：", returned_metadatas[i].get("title", ""))
    print(
        "字符范围：",
        returned_metadatas[i]["start_char"],
        "~",
        returned_metadatas[i]["end_char"],
    )
    print("文本：")
    print(returned_documents[i])


def hit_at_k(returned_ids, gold_ids, k):
    return len(set(returned_ids[:k]) & set(gold_ids)) > 0


recall_at_1 = hit_at_k(returned_ids, gold_chunk_ids, 1)
recall_at_3 = hit_at_k(returned_ids, gold_chunk_ids, 3)
recall_at_5 = hit_at_k(returned_ids, gold_chunk_ids, 5)

answer_found_rank = None
for i, document in enumerate(returned_documents):
    found = False
    for answer in answer_texts:
        if answer and answer in document:
            found = True
            break
    if found:
        answer_found_rank = i + 1
        break

print("\n" + "=" * 60)
print("检索评价")
print("=" * 60)
print("问题：", question)
print("标准答案：", answer_texts)
print("Gold Chunk：", gold_chunk_ids)
print("Gold Chunk 首次出现排名：", first_gold_rank)
print("Recall@1：", recall_at_1)
print("Recall@3：", recall_at_3)
print("Recall@5：", recall_at_5)
print("标准答案文字首次出现排名：", answer_found_rank)

if recall_at_1:
    print("\n结果：正确 Chunk 排在第 1 名。")
elif recall_at_3:
    print("\n结果：正确 Chunk 没有排第 1，但进入了 Top-3。")
elif recall_at_5:
    print("\n结果：正确 Chunk 没有进入 Top-3，但进入了 Top-5。")
else:
    print("\n结果：正确 Chunk 没有进入 Top-5。")

del results
del collection
del client
gc.collect()

print("\n" + "=" * 60)
print("CMRC2018 单问题检索实验完成")
print("=" * 60)
