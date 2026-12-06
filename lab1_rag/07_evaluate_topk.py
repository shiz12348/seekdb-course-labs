import gc
import json
import os
import time
from pathlib import Path

import argparse

import pyseekdb
from sentence_transformers import SentenceTransformer

parser = argparse.ArgumentParser(
    description="CMRC2018 批量 Recall@K 评价"
)
parser.add_argument(
    "--allow-missing-gold",
    action="store_true",
    help="允许存在没有 Gold Chunk 的问题（参数对比实验用；默认严格要求全部有标注）",
)
args = parser.parse_args()

MODEL_PATH = Path(
    os.environ.get(
        "BGE_MODEL_PATH",
        Path.home() / "seekdb-labs" / "models" / "bge-small-zh-v1.5",
    )
)
DATA_PATH = Path("./data/cmrc_chunks.json")
DB_PATH = Path("./seekdb_lab1.db")
OUTPUT_PATH = Path("./data/retrieval_evaluation.json")
DATABASE_NAME = "lab1"
COLLECTION_NAME = "cmrc_chunks"
K_VALUES = [1, 3, 5]
MAX_K = max(K_VALUES)
QUERY_INSTRUCTION = "为这个句子生成表示以用于检索相关文章："

print("=" * 60)
print("实验1：批量评价 SeekDB 检索效果")
print("=" * 60)

if not MODEL_PATH.exists():
    raise FileNotFoundError(f"\n找不到本地模型：\n{MODEL_PATH}")
if not DATA_PATH.exists():
    raise FileNotFoundError(f"\n找不到评价数据：\n{DATA_PATH}")
if not DB_PATH.exists():
    raise FileNotFoundError(
        "\n找不到 SeekDB 数据库：\n"
        f"{DB_PATH}\n\n"
        "请先运行 05_build_seekdb.py"
    )
print("① 文件检查成功")

with open(DATA_PATH, "r", encoding="utf-8") as f:
    data = json.load(f)
config = data["config"]
qa_pairs = data["qa_pairs"]

print("\n② 评价数据读取成功")
print("chunk_size：", config["chunk_size"])
print("overlap：", config["overlap"])
print("问题数量：", len(qa_pairs))

questions_without_gold = []
for qa in qa_pairs:
    if len(qa["gold_chunk_ids"]) == 0:
        questions_without_gold.append(qa["id"])

if len(questions_without_gold) > 0:
    if args.allow_missing_gold:
        print(
            "提示：有 "
            f"{len(questions_without_gold)} 个问题没有 Gold Chunk（参数对比时正常），"
            "本次按“未命中”计入评价。"
        )
    else:
        raise ValueError(
            "仍然存在没有 Gold Chunk 的问题："
            f"{len(questions_without_gold)}\n"
            "如在做参数对比实验，可加 --allow-missing-gold 参数继续统计。"
        )
else:
    print("Gold Chunk 检查成功：所有问题都有标注答案块")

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

questions = [qa["question"] for qa in qa_pairs]
query_texts = [QUERY_INSTRUCTION + question for question in questions]

print("\n④ 正在批量生成问题向量")
embedding_start = time.perf_counter()
query_embeddings = model.encode(
    query_texts,
    batch_size=32,
    show_progress_bar=True,
    normalize_embeddings=True,
    convert_to_numpy=True,
)
embedding_end = time.perf_counter()

print("\n问题向量生成完成")
print("查询向量矩阵形状：", query_embeddings.shape)
print("问题向量生成耗时：", f"{embedding_end - embedding_start:.2f}", "秒")

if query_embeddings.shape[0] != len(qa_pairs):
    raise ValueError("问题数量与查询向量数量不一致")
if query_embeddings.shape[1] != 512:
    raise ValueError(
        "查询向量维度错误。"
        f"实际={query_embeddings.shape[1]}"
    )
print("查询向量检查成功")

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
print("Collection 记录数量：", collection.count())
print("Collection 向量维度：", collection.dimension)

gold_document_hits = {k: 0 for k in K_VALUES}
answer_text_hits = {k: 0 for k in K_VALUES}
gold_chunk_hits = {k: 0 for k in K_VALUES}
question_results = []


def contains_gold_chunk(returned_ids, gold_chunk_ids, k):
    return len(set(returned_ids[:k]) & set(gold_chunk_ids)) > 0


def contains_gold_document(returned_metadatas, gold_doc_id, k):
    for metadata in returned_metadatas[:k]:
        if metadata["doc_id"] == gold_doc_id:
            return True
    return False


def contains_answer_text(returned_documents, answer_texts, k):
    for document in returned_documents[:k]:
        for answer in answer_texts:
            if answer and answer in document:
                return True
    return False


print("\n⑥ 开始批量检索")
search_start = time.perf_counter()
total_questions = len(qa_pairs)

for index, qa in enumerate(qa_pairs):
    query_embedding = query_embeddings[index]
    results = collection.query(
        query_embeddings=query_embedding.tolist(),
        n_results=MAX_K,
        include=["documents", "metadatas", "distances"],
    )

    returned_ids = results["ids"][0]
    returned_documents = results["documents"][0]
    returned_metadatas = results["metadatas"][0]
    returned_distances = results["distances"][0]

    gold_doc_id = qa["doc_id"]
    gold_chunk_ids = qa["gold_chunk_ids"]
    answer_texts = qa["answer_texts"]
    per_question_metrics = {}

    for k in K_VALUES:
        document_hit = contains_gold_document(
            returned_metadatas, gold_doc_id, k
        )
        if document_hit:
            gold_document_hits[k] += 1

        answer_hit = contains_answer_text(
            returned_documents, answer_texts, k
        )
        if answer_hit:
            answer_text_hits[k] += 1

        chunk_hit = contains_gold_chunk(
            returned_ids, gold_chunk_ids, k
        )
        if chunk_hit:
            gold_chunk_hits[k] += 1

        per_question_metrics[f"top_{k}"] = {
            "gold_document_hit": document_hit,
            "answer_text_hit": answer_hit,
            "gold_chunk_hit": chunk_hit,
        }

    first_gold_chunk_rank = None
    gold_chunk_id_set = set(gold_chunk_ids)
    for rank, chunk_id in enumerate(returned_ids, start=1):
        if chunk_id in gold_chunk_id_set:
            first_gold_chunk_rank = rank
            break

    first_answer_rank = None
    for rank, document in enumerate(returned_documents, start=1):
        answer_found = False
        for answer in answer_texts:
            if answer and answer in document:
                answer_found = True
                break
        if answer_found:
            first_answer_rank = rank
            break

    question_results.append({
        "id": qa["id"],
        "question": qa["question"],
        "gold_doc_id": gold_doc_id,
        "answer_texts": answer_texts,
        "gold_chunk_ids": gold_chunk_ids,
        "returned_ids": returned_ids,
        "returned_distances": returned_distances,
        "first_gold_chunk_rank": first_gold_chunk_rank,
        "first_answer_rank": first_answer_rank,
        "metrics": per_question_metrics,
    })

    completed = index + 1
    if completed % 100 == 0 or completed == total_questions:
        print(f"已完成：{completed}/{total_questions}")

search_end = time.perf_counter()
print("\n批量检索完成")
print("全部 SeekDB 查询耗时：", f"{search_end - search_start:.2f}", "秒")

summary = {}
for k in K_VALUES:
    document_recall = gold_document_hits[k] / total_questions
    answer_recall = answer_text_hits[k] / total_questions
    chunk_recall = gold_chunk_hits[k] / total_questions
    summary[f"top_{k}"] = {
        "gold_document_hits": gold_document_hits[k],
        "gold_document_recall": document_recall,
        "answer_text_hits": answer_text_hits[k],
        "answer_text_recall": answer_recall,
        "gold_chunk_hits": gold_chunk_hits[k],
        "gold_chunk_recall": chunk_recall,
    }

print("\n" + "=" * 60)
print("批量检索评价结果")
print("=" * 60)
print("评价问题数量：", total_questions)
print("chunk_size：", config["chunk_size"])
print("overlap：", config["overlap"])

for k in K_VALUES:
    current = summary[f"top_{k}"]
    print("\n" + "-" * 60)
    print(f"Recall@{k}")
    print("Gold Document：")
    print("  命中数：", current["gold_document_hits"])
    print("  Recall：", f"{current['gold_document_recall']:.4f}")
    print("Answer Text：")
    print("  命中数：", current["answer_text_hits"])
    print("  Recall：", f"{current['answer_text_recall']:.4f}")
    print("Gold Chunk：")
    print("  命中数：", current["gold_chunk_hits"])
    print("  Recall：", f"{current['gold_chunk_recall']:.4f}")

gold_chunk_top1_failures = []
for item in question_results:
    if not item["metrics"]["top_1"]["gold_chunk_hit"]:
        gold_chunk_top1_failures.append(item)

print("\n" + "=" * 60)
print("Gold Chunk Top-1 失败案例")
print("=" * 60)
print("Top-1 未命中 Gold Chunk 的问题数：", len(gold_chunk_top1_failures))

for item in gold_chunk_top1_failures[:5]:
    print("\n" + "-" * 60)
    print("问题ID：", item["id"])
    print("问题：", item["question"])
    print("标准答案：", item["answer_texts"])
    print("Gold Chunk：", item["gold_chunk_ids"])
    print("Top-5返回：", item["returned_ids"])
    print("Gold Chunk首次出现排名：", item["first_gold_chunk_rank"])
    print("答案文字首次出现排名：", item["first_answer_rank"])

output_data = {
    "config": {
        "chunk_size": config["chunk_size"],
        "overlap": config["overlap"],
        "question_count": total_questions,
        "k_values": K_VALUES,
    },
    "summary": summary,
    "questions": question_results,
}

OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
    json.dump(output_data, f, ensure_ascii=False, indent=2)

print("\n评价结果已经保存到：")
print(OUTPUT_PATH)

del collection
del client
gc.collect()

print("\n" + "=" * 60)
print("CMRC2018 批量检索评价完成")
print("=" * 60)
