import gc
import json
import os
import time
from pathlib import Path

import pyseekdb
from openai import OpenAI
from sentence_transformers import SentenceTransformer

MODEL_PATH = Path(
    os.environ.get(
        "BGE_MODEL_PATH",
        Path.home() / "seekdb-labs" / "models" / "bge-small-zh-v1.5",
    )
)
DATA_PATH = Path("./data/cmrc_chunks.json")
DB_PATH = Path("./seekdb_lab1.db")
OUTPUT_PATH = Path("./data/rag_with_llm_result.json")
DATABASE_NAME = "lab1"
COLLECTION_NAME = "cmrc_chunks"
TOP_K = 3
QUERY_INSTRUCTION = "为这个句子生成表示以用于检索相关文章："
DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEEPSEEK_MODEL = "deepseek-flash"

print("=" * 60)
print("实验1：完整 RAG + DeepSeek API")
print("=" * 60)

if not MODEL_PATH.exists():
    raise FileNotFoundError(f"\n找不到本地 BGE 模型：\n{MODEL_PATH}")
if not DATA_PATH.exists():
    raise FileNotFoundError(f"\n找不到 CMRC 数据文件：\n{DATA_PATH}")
if not DB_PATH.exists():
    raise FileNotFoundError(
        "\n找不到 SeekDB 数据库：\n"
        f"{DB_PATH}\n\n"
        "请先运行 05_build_seekdb.py"
    )
print("① 本地文件检查成功")

deepseek_api_key = os.getenv("DEEPSEEK_API_KEY")
if not deepseek_api_key:
    raise RuntimeError(
        "\n没有检测到 DEEPSEEK_API_KEY。\n\n"
        "请先在 VS Code Terminal 中运行：\n\n"
        "read -s -p \"请输入 DeepSeek API Key: \" "
        "DEEPSEEK_API_KEY; echo; export DEEPSEEK_API_KEY"
    )
print("② DeepSeek API Key 检查成功")

with open(DATA_PATH, "r", encoding="utf-8") as f:
    data = json.load(f)
qa_pairs = data["qa_pairs"]
qa = qa_pairs[0]
question = qa["question"]
answer_texts = qa["answer_texts"]
gold_chunk_ids = qa["gold_chunk_ids"]

print("\n③ 测试问题")
print("问题ID：", qa["id"])
print("问题：", question)
print("CMRC 标准答案：", answer_texts)
print("Gold Chunk：", gold_chunk_ids)

print("\n④ 正在从本地加载 BGE 模型")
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
print("\n⑤ 正在生成问题向量")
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

print("\n⑥ 正在打开 SeekDB")
seekdb_client = pyseekdb.Client(
    path=str(DB_PATH),
    database=DATABASE_NAME,
)
collection = seekdb_client.get_collection(
    name=COLLECTION_NAME,
    embedding_function=None,
)
print("SeekDB 打开成功")
print("Collection 记录数量：", collection.count())
print("Collection 向量维度：", collection.dimension)

print(f"\n⑦ 执行 SeekDB Top-{TOP_K} 检索")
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

print("\n" + "=" * 60)
print(f"SeekDB Top-{TOP_K} 检索结果")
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
    context_parts.append(
        f"[资料 {rank}]\n"
        f"标题：{title}\n"
        f"Chunk ID：{chunk_id}\n"
        f"内容：{document}"
    )
context = "\n\n".join(context_parts)

context_contains_answer = False
for answer in answer_texts:
    if answer and answer in context:
        context_contains_answer = True
        break

print("\n⑧ RAG Context 构造完成")
print("Top-3 Context 是否包含标准答案文字：", context_contains_answer)

rag_prompt = f"""请根据下面提供的参考资料回答问题。

要求：
1. 只能根据参考资料回答。
2. 不要使用参考资料之外的信息。
3. 如果参考资料不足以回答，请明确回答：
   “根据提供的资料无法回答。”
4. 回答尽量简洁。
5. 不需要解释检索过程。

==================== 参考资料 ====================
{context}

==================== 问题 ====================
{question}
"""

print("\n" + "=" * 60)
print("发送给 DeepSeek 的 RAG Prompt")
print("=" * 60)
print(rag_prompt)

print("\n⑨ 正在创建 DeepSeek API Client")
llm_client = OpenAI(
    api_key=deepseek_api_key,
    base_url=DEEPSEEK_BASE_URL,
)
print("DeepSeek API Client 创建成功")
print("Base URL：", DEEPSEEK_BASE_URL)
print("模型：", DEEPSEEK_MODEL)

print("\n⑩ 正在调用 DeepSeek API")
llm_start = time.perf_counter()

try:
    response = llm_client.chat.completions.create(
        model=DEEPSEEK_MODEL,
        messages=[
            {
                "role": "system",
                "content": (
                    "你是一个严格基于给定参考资料回答问题的中文问答助手。"
                ),
            },
            {
                "role": "user",
                "content": rag_prompt,
            },
        ],
        max_tokens=128,
        stream=False,
        extra_body={
            "thinking": {
                "type": "disabled"
            }
        },
    )
except Exception as exc:
    print("\nDeepSeek API 调用失败")
    print("错误类型：", type(exc).__name__)
    print("错误信息：", str(exc))
    del results
    del collection
    del seekdb_client
    gc.collect()
    raise

llm_end = time.perf_counter()
final_answer = response.choices[0].message.content
if final_answer is None:
    final_answer = ""
final_answer = final_answer.strip()

print("DeepSeek API 调用成功")
print("API 调用耗时：", f"{llm_end - llm_start:.2f}", "秒")

print("\n" + "=" * 60)
print("DeepSeek RAG 最终回答")
print("=" * 60)
print(final_answer)

answer_match = False
for answer in answer_texts:
    if answer and answer in final_answer:
        answer_match = True
        break

print("\n" + "=" * 60)
print("RAG 实验评价")
print("=" * 60)
print("问题：", question)
print("CMRC 标准答案：", answer_texts)
print("Top-3 Context 包含标准答案：", context_contains_answer)
print("DeepSeek 回答：", final_answer)
print("标准答案文字是否出现在 DeepSeek 回答中：", answer_match)

usage = response.usage
prompt_tokens = getattr(usage, "prompt_tokens", None)
completion_tokens = getattr(usage, "completion_tokens", None)
total_tokens = getattr(usage, "total_tokens", None)

print("\nToken 使用情况：")
print("输入 Token：", prompt_tokens)
print("输出 Token：", completion_tokens)
print("总 Token：", total_tokens)

output_data = {
    "question_id": qa["id"],
    "question": question,
    "standard_answers": answer_texts,
    "gold_chunk_ids": gold_chunk_ids,
    "retrieval": {
        "top_k": TOP_K,
        "returned_ids": returned_ids,
        "returned_distances": returned_distances,
        "context_contains_answer": context_contains_answer,
    },
    "llm": {
        "provider": "DeepSeek",
        "model": DEEPSEEK_MODEL,
        "base_url": DEEPSEEK_BASE_URL,
        "thinking": "disabled",
        "answer": final_answer,
        "answer_text_match": answer_match,
        "api_time_seconds": round(llm_end - llm_start, 4),
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": total_tokens,
    },
    "rag_prompt": rag_prompt,
}

OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
    json.dump(output_data, f, ensure_ascii=False, indent=2)

print("\n实验结果已保存到：")
print(OUTPUT_PATH)

del results
del collection
del seekdb_client
gc.collect()

print("\n" + "=" * 60)
print("完整 RAG + DeepSeek 实验完成")
print("=" * 60)
