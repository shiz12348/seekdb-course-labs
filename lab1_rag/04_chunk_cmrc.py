from pathlib import Path
import argparse
import json

parser = argparse.ArgumentParser(
    description="CMRC2018 RAG 文本切块程序"
)
parser.add_argument(
    "--chunk-size",
    type=int,
    default=300,
    help="每个 Chunk 最多包含多少个字符",
)
parser.add_argument(
    "--overlap",
    type=int,
    default=50,
    help="相邻 Chunk 重叠多少个字符",
)
args = parser.parse_args()

CHUNK_SIZE = args.chunk_size
CHUNK_OVERLAP = args.overlap

if CHUNK_SIZE <= 0:
    raise ValueError("chunk_size 必须大于 0")
if CHUNK_OVERLAP < 0:
    raise ValueError("overlap 不能小于 0")
if CHUNK_OVERLAP >= CHUNK_SIZE:
    raise ValueError("overlap 必须小于 chunk_size")

INPUT_PATH = Path("./data/cmrc_small.json")
OUTPUT_PATH = Path("./data/cmrc_chunks.json")


def split_text(text, chunk_size, overlap):
    chunks = []
    start = 0
    chunk_index = 0

    while start < len(text):
        end = min(start + chunk_size, len(text))
        chunk_text = text[start:end]
        chunks.append({
            "chunk_index": chunk_index,
            "start_char": start,
            "end_char": end,
            "text": chunk_text,
        })

        if end >= len(text):
            break

        start = end - overlap
        chunk_index += 1

    return chunks


print("=" * 60)
print("实验1：CMRC2018 文本切块")
print("=" * 60)
print("chunk_size：", CHUNK_SIZE)
print("overlap：", CHUNK_OVERLAP)
print("输入文件：", INPUT_PATH)

if not INPUT_PATH.exists():
    raise FileNotFoundError(
        "\n找不到输入文件：\n"
        f"{INPUT_PATH}\n\n"
        "请先运行 03_prepare_cmrc.py"
    )

with open(INPUT_PATH, "r", encoding="utf-8") as f:
    data = json.load(f)

documents = data["documents"]
qa_pairs = data["qa_pairs"]

print("\n① 数据读取成功")
print("原始文档数量：", len(documents))
print("有效问题数量：", len(qa_pairs))

all_chunks = []
document_chunk_map = {}

for document in documents:
    doc_id = document["id"]
    title = document.get("title", "")
    text = document["text"]

    chunks = split_text(
        text=text,
        chunk_size=CHUNK_SIZE,
        overlap=CHUNK_OVERLAP,
    )

    document_chunk_map[doc_id] = []
    for chunk in chunks:
        chunk_id = f"{doc_id}_c{chunk['chunk_index']:03d}"
        chunk_record = {
            "id": chunk_id,
            "document": chunk["text"],
            "metadata": {
                "doc_id": doc_id,
                "title": title,
                "chunk_index": chunk["chunk_index"],
                "start_char": chunk["start_char"],
                "end_char": chunk["end_char"],
            },
        }
        all_chunks.append(chunk_record)
        document_chunk_map[doc_id].append(chunk_record)

print("\n② 所有文档切块完成")

processed_qa_pairs = []
questions_with_gold_chunk = 0
questions_without_gold_chunk = []

for qa in qa_pairs:
    doc_id = qa["doc_id"]
    question = qa["question"]
    answer_texts = qa["answer_texts"]
    answer_starts = qa["answer_starts"]
    gold_chunk_ids = set()

    for answer_text, answer_start in zip(answer_texts, answer_starts):
        answer_end = answer_start + len(answer_text)

        for chunk in document_chunk_map[doc_id]:
            chunk_start = chunk["metadata"]["start_char"]
            chunk_end = chunk["metadata"]["end_char"]

            if answer_start >= chunk_start and answer_end <= chunk_end:
                gold_chunk_ids.add(chunk["id"])

    gold_chunk_ids = sorted(gold_chunk_ids)

    if len(gold_chunk_ids) > 0:
        questions_with_gold_chunk += 1
    else:
        questions_without_gold_chunk.append({
            "id": qa["id"],
            "question": question,
            "doc_id": doc_id,
            "answer_texts": answer_texts,
            "answer_starts": answer_starts,
        })

    processed_qa_pairs.append({
        "id": qa["id"],
        "question": question,
        "doc_id": doc_id,
        "answer_texts": answer_texts,
        "answer_starts": answer_starts,
        "gold_chunk_ids": gold_chunk_ids,
    })

output_data = {
    "config": {
        "chunk_size": CHUNK_SIZE,
        "overlap": CHUNK_OVERLAP,
        "document_count": len(documents),
        "chunk_count": len(all_chunks),
        "qa_count": len(processed_qa_pairs),
    },
    "chunks": all_chunks,
    "qa_pairs": processed_qa_pairs,
}

OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
    json.dump(output_data, f, ensure_ascii=False, indent=2)

average_chunks = len(all_chunks) / len(documents)
coverage = questions_with_gold_chunk / len(processed_qa_pairs)

print("\n③ 切块统计")
print("原始文档数量：", len(documents))
print("Chunk 总数量：", len(all_chunks))
print("平均每篇文档 Chunk 数：", f"{average_chunks:.2f}")
print("有效问题数量：", len(processed_qa_pairs))
print("成功定位正确 Chunk 的问题数：", questions_with_gold_chunk)
print("无法定位正确 Chunk 的问题数：", len(questions_without_gold_chunk))
print("正确 Chunk 覆盖率：", f"{coverage:.4f}")
print("输出文件：", OUTPUT_PATH)

if len(questions_without_gold_chunk) > 0:
    print("\n" + "=" * 60)
    print("无法定位正确 Chunk 的问题")
    print("=" * 60)
    for item in questions_without_gold_chunk[:10]:
        print("\n" + "-" * 60)
        print("问题ID：", item["id"])
        print("问题：", item["question"])
        print("所属文档：", item["doc_id"])
        print("答案：", item["answer_texts"])
        print("答案位置：", item["answer_starts"])

first_doc_id = documents[0]["id"]
first_doc_chunks = document_chunk_map[first_doc_id]

print("\n" + "=" * 60)
print("第一篇文档的切块结果")
print("=" * 60)
print("文档ID：", first_doc_id)
print("该文档产生 Chunk 数：", len(first_doc_chunks))

for chunk in first_doc_chunks:
    print("\n" + "-" * 60)
    print("Chunk ID：", chunk["id"])
    print(
        "字符范围：",
        chunk["metadata"]["start_char"],
        "~",
        chunk["metadata"]["end_char"],
    )
    print("Chunk字符数：", len(chunk["document"]))
    print("Chunk文本前80个字符：")
    print(chunk["document"][:80])

first_qa = processed_qa_pairs[0]
print("\n" + "=" * 60)
print("第一个问题的标准 Chunk")
print("=" * 60)
print("问题ID：", first_qa["id"])
print("问题：", first_qa["question"])
print("标准答案：", first_qa["answer_texts"])
print("答案位置：", first_qa["answer_starts"])
print("正确 Chunk ID：", first_qa["gold_chunk_ids"])

gold_id_set = set(first_qa["gold_chunk_ids"])
print("\n正确 Chunk 的文本：")
for chunk in all_chunks:
    if chunk["id"] in gold_id_set:
        print("\n" + "-" * 60)
        print("Chunk ID：", chunk["id"])
        print(chunk["document"])

print("\n" + "=" * 60)
print("CMRC2018 文本切块实验完成")
print("=" * 60)
