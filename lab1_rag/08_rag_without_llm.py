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
OUTPUT_PATH = Path("./data/rag_prompt_example.txt")
DATABASE_NAME = "lab1"
COLLECTION_NAME = "cmrc_chunks"
TOP_K = 3
QUERY_INSTRUCTION = "为这个句子生成表示以用于检索相关文章："

print("=" * 60)
print("实验1：构造 RAG Prompt（不调用 LLM）")
print("=" * 60)

if not MODEL_PATH.exists():
    raise FileNotFoundError(f"\n找不到本地 BGE 模型：\n{MODEL_PATH}")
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
qa = qa_pairs[0]
question = qa["question"]
answer_texts = qa["answer_texts"]
gold_chunk_ids = qa["gold_chunk_ids"]

print("\n② 测试问题")
print("问题ID：", qa["id"])
print("问题：", question)
print("标准答案（只用于实验评价）：", answer_texts)
print("Gold Chunk：", gold_chunk_ids)

print("\n③ 正在从本地加载 BGE 模型")
model_start = time.perf_counter()
model = SentenceTransformer(
    str(MODEL_PATH),
    device="cpu",
    local_files_only=True,
)
model_end = time.perf_counter()
print("BGE 模型加载成功")
print("模型加载耗时：", f"{model_end - model_start:.4f}", "秒")

query_text = QUERY_INSTRUCTION + question
print("\n④ 正在生成问题向量")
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
        "查询向量维度错误。"
        f"预期=512，实际={len(query_embedding)}"
    )

print("\n⑤ 正在打开 SeekDB")
client = pyseekdb.Client(
    path=str(DB_PATH),
    database=DATABASE_NAME,
)
collection = client.get_collection(
    name=COLLECTION_NAME,
    embedding_function=None,
)
print("SeekDB 打开成功")
print("Collection 记录数量：", collection.count())

print(f"\n⑥ 执行 Top-{TOP_K} 检索")
search_start = time.perf_counter()
results = collection.query(
    query_embeddings=query_embedding.tolist(),
    n_results=TOP_K,
    include=["documents", "metadatas", "distances"],
)
search_end = time.perf_counter()

returned_ids = results["ids"][0]
returned_documents = results["documents"][0]
returned_metadatas = results["metadatas"][0]
returned_distances = results["distances"][0]
print("检索完成")
print("SeekDB 检索耗时：", f"{search_end - search_start:.6f}", "秒")

print("\n" + "=" * 60)
print(f"Top-{TOP_K} 检索结果")
print("=" * 60)

gold_chunk_set = set(gold_chunk_ids)
for i in range(len(returned_ids)):
    rank = i + 1
    print("\n" + "-" * 60)
    print(f"第 {rank} 名")
    print("Chunk ID：", returned_ids[i])
    print("是否 Gold Chunk：", returned_ids[i] in gold_chunk_set)
    print("距离：", returned_distances[i])
    print("标题：", returned_metadatas[i].get("title", ""))
    print("文本：")
    print(returned_documents[i])

context_parts = []
for i in range(len(returned_ids)):
    rank = i + 1
    title = returned_metadatas[i].get("title", "")
    chunk_id = returned_ids[i]
    document = returned_documents[i]
    context_part = (
        f"[资料 {rank}]\n"
        f"标题：{title}\n"
        f"Chunk ID：{chunk_id}\n"
        f"内容：{document}"
    )
    context_parts.append(context_part)

context = "\n\n".join(context_parts)

prompt = f"""你是一个问答助手。

请严格根据下面提供的参考资料回答问题。

要求：
1. 只能使用参考资料中的信息。
2. 不要使用参考资料之外的知识。
3. 如果参考资料不足以回答问题，请回答：
   “根据提供的资料无法回答。”
4. 回答尽量简洁、准确。

==================== 参考资料 ====================
{context}

==================== 用户问题 ====================
{question}

==================== 回答 ====================
"""

print("\n" + "=" * 60)
print("最终发送给 LLM 的 RAG Prompt")
print("=" * 60)
print(prompt)

answer_supported = False
for answer in answer_texts:
    if answer and answer in context:
        answer_supported = True
        break

print("=" * 60)
print("RAG Context 检查")
print("=" * 60)
print("标准答案：", answer_texts)
print("Top-3 Context 是否包含标准答案文字：", answer_supported)

OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
    f.write(prompt)

print("\nPrompt 已保存到：")
print(OUTPUT_PATH)

del results
del collection
del client
gc.collect()

print("\n" + "=" * 60)
print("RAG Prompt 构造实验完成")
print("=" * 60)
