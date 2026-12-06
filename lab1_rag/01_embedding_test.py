import os
from pathlib import Path

import numpy as np
from sentence_transformers import SentenceTransformer

MODEL_PATH = Path(
    os.environ.get(
        "BGE_MODEL_PATH",
        Path.home() / "seekdb-labs" / "models" / "bge-small-zh-v1.5",
    )
)

print("=" * 60)
print("实验1：BGE 中文 Embedding 基础测试")
print("=" * 60)

print("模型路径：")
print(MODEL_PATH)

if not MODEL_PATH.exists():
    raise FileNotFoundError(
        "\n找不到本地模型目录：\n"
        f"{MODEL_PATH}\n"
    )

print("本地模型目录检查成功")

print("\n① 正在从本地加载模型")
model = SentenceTransformer(
    str(MODEL_PATH),
    device="cpu",
    local_files_only=True,
)
print("模型加载成功")

documents = [
    "学校图书馆工作日开放时间为8:00至22:00。",
    "实验室内禁止饮食，离开实验室前必须关闭设备电源。",
    "本科生应当在学校规定的选课时间内完成课程选择。",
]

print("\n② 正在生成文档向量")
document_embeddings = model.encode(
    documents,
    normalize_embeddings=True,
    convert_to_numpy=True,
)

print("文档向量矩阵形状：", document_embeddings.shape)
print("单条向量维度：", document_embeddings.shape[1])

question = "图书馆工作日几点关门？"
query_instruction = "为这个句子生成表示以用于检索相关文章："
query_text = query_instruction + question

print("\n③ 用户问题：")
print(question)

query_embedding = model.encode(
    [query_text],
    normalize_embeddings=True,
    convert_to_numpy=True,
)
print("问题向量矩阵形状：", query_embedding.shape)

scores = (query_embedding @ document_embeddings.T)[0]
best_index = int(np.argmax(scores))

print("\n④ 与三条文档的相似度")
for i, score in enumerate(scores):
    print(f"文档{i + 1}：{score:.6f} | {documents[i]}")

print("\n⑤ 最相似文档")
print(documents[best_index])

print("\n" + "=" * 60)
print("Embedding 基础测试完成")
print("=" * 60)
