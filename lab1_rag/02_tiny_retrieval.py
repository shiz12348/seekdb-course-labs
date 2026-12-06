import gc
import os
import shutil
from pathlib import Path

import pyseekdb
from pyseekdb import HNSWConfiguration
from sentence_transformers import SentenceTransformer

MODEL_PATH = Path(
    os.environ.get(
        "BGE_MODEL_PATH",
        Path.home() / "seekdb-labs" / "models" / "bge-small-zh-v1.5",
    )
)
VECTOR_DIM = 512
DB_PATH = Path("./seekdb_lab1_tiny.db")
DATABASE_NAME = "lab1_tiny"
COLLECTION_NAME = "tiny_rag"

print("=" * 60)
print("实验1：BGE + SeekDB 最小向量检索")
print("=" * 60)
print("模型路径：")
print(MODEL_PATH)

if not MODEL_PATH.exists():
    raise FileNotFoundError(
        "\n找不到本地模型目录：\n"
        f"{MODEL_PATH}\n"
    )
print("本地模型目录检查成功")

documents = [
    ("学校图书馆工作日开放时间为8:00至22:00，"
     "周末开放时间为9:00至18:00。"),
    ("实验室内禁止饮食。学生离开实验室之前，"
     "应关闭实验设备和个人电脑电源。"),
    ("本科生应在学校规定的选课时间内完成选课。"
     "超过退课截止日期后一般不能自行退课。"),
    ("学生借阅普通图书的借期为30天。"
     "图书到期之前可以按照图书馆规定办理续借。"),
    ("校园卡可以用于食堂消费、图书馆身份认证"
     "以及部分校园设施的身份验证。"),
]

ids = ["doc_001", "doc_002", "doc_003", "doc_004", "doc_005"]

metadatas = [
    {"topic": "library"},
    {"topic": "laboratory"},
    {"topic": "course"},
    {"topic": "library"},
    {"topic": "campus_card"},
]

print("\n① 小型知识库准备完成")
print("知识条数：", len(documents))

print("\n② 正在从本地加载 Embedding 模型")
model = SentenceTransformer(
    str(MODEL_PATH),
    device="cpu",
    local_files_only=True,
)
print("Embedding 模型加载完成")

print("\n③ 正在生成文档向量")
document_embeddings = model.encode(
    documents,
    normalize_embeddings=True,
    convert_to_numpy=True,
)
print("文档向量矩阵形状：", document_embeddings.shape)

if document_embeddings.shape[1] != VECTOR_DIM:
    raise ValueError(
        "Embedding维度不正确。"
        f"预期={VECTOR_DIM}，"
        f"实际={document_embeddings.shape[1]}"
    )
print("文档向量维度检查成功：", VECTOR_DIM)

if DB_PATH.exists():
    if DB_PATH.is_dir():
        shutil.rmtree(DB_PATH)
    else:
        DB_PATH.unlink()
print("\n④ 旧测试数据库清理完成")

admin = pyseekdb.AdminClient(path=str(DB_PATH))
admin.create_database(DATABASE_NAME)
print(f"⑤ 数据库 {DATABASE_NAME} 创建成功")

client = pyseekdb.Client(
    path=str(DB_PATH),
    database=DATABASE_NAME,
)
print("⑥ SeekDB Client 创建成功")

vector_config = HNSWConfiguration(
    dimension=VECTOR_DIM,
    distance="l2",
)
collection = client.create_collection(
    name=COLLECTION_NAME,
    configuration=vector_config,
    embedding_function=None,
)
print("⑦ Collection 创建成功")
print("Collection 向量维度：", collection.dimension)
print("Collection Embedding Function：", collection.embedding_function)

collection.add(
    ids=ids,
    documents=documents,
    metadatas=metadatas,
    embeddings=document_embeddings.tolist(),
)
collection.refresh_index()
print("\n⑧ 数据写入成功")
print("数据库记录数量：", collection.count())

question = "图书馆工作日几点关门？"
query_instruction = "为这个句子生成表示以用于检索相关文章："
query_text = query_instruction + question
print("\n⑨ 用户问题：")
print(question)

query_embedding = model.encode(
    [query_text],
    normalize_embeddings=True,
    convert_to_numpy=True,
)[0]
print("问题向量维度：", len(query_embedding))

results = collection.query(
    query_embeddings=query_embedding.tolist(),
    n_results=3,
    include=["documents", "metadatas", "distances"],
)

print("\n⑩ SeekDB Top-3 检索结果")
for i in range(len(results["ids"][0])):
    print("\n" + "-" * 60)
    print(f"第 {i + 1} 名")
    print("ID：", results["ids"][0][i])
    print("距离：", results["distances"][0][i])
    print("主题：", results["metadatas"][0][i]["topic"])
    print("文本：", results["documents"][0][i])

print("\n" + "=" * 60)
print("SeekDB 找到的最相关知识：")
print(results["documents"][0][0])
print("=" * 60)

# pyseekdb 1.4.0.post1 在解释器退出阶段可能打印清理警告。
# 在解释器结束前主动释放数据库对象。
del results
del collection
del client
del admin
gc.collect()

print("实验结束")
