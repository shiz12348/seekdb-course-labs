from pathlib import Path
import json

INPUT_PATH = Path("./data/cmrc2018_train.json")
OUTPUT_PATH = Path("./data/cmrc_small.json")
MAX_DOCUMENTS = 300

print("=" * 60)
print("实验1：准备 CMRC2018 小型数据集")
print("=" * 60)
print("原始数据文件：")
print(INPUT_PATH)

if not INPUT_PATH.exists():
    raise FileNotFoundError(
        "\n找不到 CMRC2018 原始数据文件：\n"
        f"{INPUT_PATH}\n\n"
        "请先准备 data/cmrc2018_train.json"
    )
print("原始数据文件检查成功")

print("\n① 正在读取 CMRC2018")
with open(INPUT_PATH, "r", encoding="utf-8") as f:
    raw_data = json.load(f)

if "data" not in raw_data:
    raise ValueError("数据格式不正确：最外层没有 data 字段")

articles = raw_data["data"]
print("原始 article 数量：", len(articles))

documents = []
qa_pairs = []
invalid_qa_pairs = []

for article in articles:
    title = article.get("title", "")
    paragraphs = article.get("paragraphs", [])

    for paragraph in paragraphs:
        if len(documents) >= MAX_DOCUMENTS:
            break

        # 不能 strip()，否则 answer_start 可能失效。
        context = paragraph.get("context", "")
        if not context:
            continue

        doc_id = f"doc_{len(documents):04d}"
        documents.append({
            "id": doc_id,
            "title": title,
            "text": context,
        })

        qas = paragraph.get("qas", [])
        for qa in qas:
            question_id = qa.get("id", "")
            question = qa.get("question", "")
            answers = qa.get("answers", [])

            answer_texts = []
            answer_starts = []
            qa_is_valid = True
            qa_errors = []

            for answer in answers:
                answer_text = answer.get("text", "")
                answer_start = answer.get("answer_start", None)

                if answer_start is None:
                    qa_is_valid = False
                    qa_errors.append({
                        "reason": "answer_start 为空",
                        "answer_text": answer_text,
                        "answer_start": None,
                    })
                    continue

                answer_end = answer_start + len(answer_text)
                if answer_start < 0 or answer_end > len(context):
                    qa_is_valid = False
                    qa_errors.append({
                        "reason": "答案位置超出 context 范围",
                        "answer_text": answer_text,
                        "answer_start": answer_start,
                        "context_length": len(context),
                    })
                    continue

                text_from_context = context[answer_start:answer_end]
                if text_from_context != answer_text:
                    qa_is_valid = False
                    preview_start = max(0, answer_start - 30)
                    preview_end = min(len(context), answer_end + 30)
                    qa_errors.append({
                        "reason": "answer_start 与答案文字不匹配",
                        "answer_text": answer_text,
                        "answer_start": answer_start,
                        "text_from_context": text_from_context,
                        "context_preview": context[preview_start:preview_end],
                    })

                answer_texts.append(answer_text)
                answer_starts.append(answer_start)

            if not qa_is_valid:
                invalid_qa_pairs.append({
                    "id": question_id,
                    "question": question,
                    "doc_id": doc_id,
                    "title": title,
                    "errors": qa_errors,
                })
                continue

            if len(answer_texts) == 0:
                invalid_qa_pairs.append({
                    "id": question_id,
                    "question": question,
                    "doc_id": doc_id,
                    "title": title,
                    "errors": [{"reason": "没有可用的标准答案"}],
                })
                continue

            qa_pairs.append({
                "id": question_id,
                "question": question,
                "doc_id": doc_id,
                "answer_texts": answer_texts,
                "answer_starts": answer_starts,
            })

    if len(documents) >= MAX_DOCUMENTS:
        break

if len(documents) == 0:
    raise ValueError("没有成功提取任何文档")
if len(qa_pairs) == 0:
    raise ValueError("没有成功提取任何有效问题")

output_data = {
    "source": "CMRC2018 SQuAD-style training data",
    "config": {
        "max_documents": MAX_DOCUMENTS,
        "invalid_qa_removed": len(invalid_qa_pairs),
    },
    "documents": documents,
    "qa_pairs": qa_pairs,
}

OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
    json.dump(output_data, f, ensure_ascii=False, indent=2)

print("\n② 数据提取完成")
print("保留文档数量：", len(documents))
print("有效问题数量：", len(qa_pairs))
print("剔除异常问题数量：", len(invalid_qa_pairs))
print("输出文件：", OUTPUT_PATH)

if len(invalid_qa_pairs) > 0:
    print("\n" + "=" * 60)
    print("检测到的异常问答")
    print("=" * 60)
    for index, item in enumerate(invalid_qa_pairs, start=1):
        print("\n" + "-" * 60)
        print(f"异常 {index}")
        print("问题ID：", item["id"])
        print("标题：", item["title"])
        print("所属文档：", item["doc_id"])
        print("问题：", item["question"])
        for error in item["errors"]:
            print("异常原因：", error.get("reason"))
            print("标准答案：", error.get("answer_text"))
            print("answer_start：", error.get("answer_start"))
            if "text_from_context" in error:
                print("根据位置切出的文字：", repr(error["text_from_context"]))
            if "context_preview" in error:
                print("答案附近原文：", repr(error["context_preview"]))

first_document = documents[0]
print("\n" + "=" * 60)
print("第一篇知识文档")
print("=" * 60)
print("文档ID：", first_document["id"])
print("标题：", first_document["title"])
print("正文长度：", len(first_document["text"]))
print("正文前200个字符：")
print(first_document["text"][:200])

first_qa = qa_pairs[0]
print("\n" + "=" * 60)
print("第一个有效问题")
print("=" * 60)
print("问题ID：", first_qa["id"])
print("问题：", first_qa["question"])
print("所属文档：", first_qa["doc_id"])
print("标准答案：", first_qa["answer_texts"])
print("答案位置：", first_qa["answer_starts"])

print("\n" + "=" * 60)
print("CMRC2018 小型教学数据集准备完成")
print("=" * 60)
