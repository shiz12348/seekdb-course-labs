import gc
import json
import os
import shutil
import time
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
INPUT_PATH = Path("./data/cmrc_chunks.json")
DB_PATH = Path("./seekdb_lab1.db")
DATABASE_NAME = "lab1"
COLLECTION_NAME = "cmrc_chunks"
VECTOR_DIM = 512
EMBEDDING_BATCH_SIZE = 32
DATABASE_BATCH_SIZE = 100

print("=" * 60)
print("实验1：构建 CMRC2018 SeekDB 向量知识库")
print("=" * 60)
print("本地模型路径：")
print(MODEL_PATH)
print("\nChunk 数据文件：")
print(INPUT_PATH)
print("\nSeekDB 数据库目录：")
print(DB_PATH)

if not MODEL_PATH.exists():
    raise FileNotFoundError(
        "\n找不到本地 BGE 模型：\n"
        f"{MODEL_PATH}"
    )
print("\n① 本地模型目录检查成功")

if not INPUT_PATH.exists():
    raise FileNotFoundError(
        "\n找不到 Chunk 数据：\n"
        f"{INPUT_PATH}\n\n"
        "请先运行：\n"
        "python 04_chunk_cmrc.py "
        "--chunk-size 300 --overlap 100"
    )
print("② Chunk 数据文件检查成功")

with open(INPUT_PATH, "r", encoding="utf-8") as f:
    data = json.load(f)

config = data["config"]
chunks = data["chunks"]
qa_pairs = data["qa_pairs"]

print("\n③ Chunk 数据读取成功")
print("chunk_size：", config["chunk_size"])
print("overlap：", config["overlap"])
print("Chunk 数量：", len(chunks))
print("问题数量：", len(qa_pairs))

if config["chunk_size"] != 300:
    print("\n警告：当前 chunk_size 不是基准值 300")
if config["overlap"] != 100:
    print("\n警告：当前 overlap 不是基准值 100")

chunk_ids = [item["id"] for item in chunks]
unique_chunk_ids = set(chunk_ids)
if len(chunk_ids) != len(unique_chunk_ids):
    raise ValueError("检测到重复的 Chunk ID")
print("Chunk ID 唯一性检查成功")

documents = [item["document"] for item in chunks]
print("待向量化文本数量：", len(documents))

print("\n④ 正在从本地加载 BGE-small-zh-v1.5")
model_load_start = time.perf_counter()
model = SentenceTransformer(
    str(MODEL_PATH),
    device="cpu",
    local_files_only=True,
)
model_load_end = time.perf_counter()
print("Embedding 模型加载成功")
print("模型加载耗时：", f"{model_load_end - model_load_start:.2f}", "秒")

print("\n⑤ 开始生成全部 Chunk 向量")
embedding_start = time.perf_counter()
embeddings = model.encode(
    documents,
    batch_size=EMBEDDING_BATCH_SIZE,
    show_progress_bar=True,
    normalize_embeddings=True,
    convert_to_numpy=True,
)
embedding_end = time.perf_counter()

print("\nEmbedding 生成完成")
print("Embedding 矩阵形状：", embeddings.shape)
print("Embedding 生成耗时：", f"{embedding_end - embedding_start:.2f}", "秒")

if embeddings.shape[0] != len(chunks):
    raise ValueError(
        "Embedding 数量与 Chunk 数量不一致。"
        f"Chunk={len(chunks)}，"
        f"Embedding={embeddings.shape[0]}"
    )
print("Embedding 数量检查成功")

if embeddings.shape[1] != VECTOR_DIM:
    raise ValueError(
        "Embedding 维度不正确。"
        f"预期={VECTOR_DIM}，"
        f"实际={embeddings.shape[1]}"
    )
print("Embedding 维度检查成功：", VECTOR_DIM)

print("\n第一条 Chunk 向量前 10 个数字：")
print(embeddings[0][:10])

print("\n⑥ 准备 SeekDB 数据库")
if DB_PATH.exists():
    print("发现旧数据库，正在删除……")
    if DB_PATH.is_dir():
        shutil.rmtree(DB_PATH)
    else:
        DB_PATH.unlink()
print("旧数据库清理完成")

admin = pyseekdb.AdminClient(path=str(DB_PATH))
admin.create_database(DATABASE_NAME)
print(f"数据库 {DATABASE_NAME} 创建成功")

client = pyseekdb.Client(
    path=str(DB_PATH),
    database=DATABASE_NAME,
)
print("SeekDB Client 创建成功")

vector_config = HNSWConfiguration(
    dimension=VECTOR_DIM,
    distance="l2",
)
collection = client.create_collection(
    name=COLLECTION_NAME,
    configuration=vector_config,
    embedding_function=None,
)
print("Collection 创建成功")
print("Collection 名称：", COLLECTION_NAME)
print("Collection 向量维度：", collection.dimension)
print("Collection Embedding Function：", collection.embedding_function)

print("\n⑦ 开始分批写入 SeekDB")
database_write_start = time.perf_counter()
total_chunks = len(chunks)

for start in range(0, total_chunks, DATABASE_BATCH_SIZE):
    end = min(start + DATABASE_BATCH_SIZE, total_chunks)
    batch_chunks = chunks[start:end]
    batch_ids = [item["id"] for item in batch_chunks]
    batch_documents = [item["document"] for item in batch_chunks]
    batch_metadatas = [item["metadata"] for item in batch_chunks]
    batch_embeddings = embeddings[start:end].tolist()

    collection.add(
        ids=batch_ids,
        documents=batch_documents,
        metadatas=batch_metadatas,
        embeddings=batch_embeddings,
    )
    print(f"已写入：{end}/{total_chunks}")

database_write_end = time.perf_counter()
print("\n全部 Chunk 写入完成")
print("数据写入耗时：", f"{database_write_end - database_write_start:.2f}", "秒")

print("\n⑧ 正在刷新向量索引")
index_start = time.perf_counter()
collection.refresh_index()
index_end = time.perf_counter()
print("向量索引刷新完成")
print("索引刷新耗时：", f"{index_end - index_start:.2f}", "秒")

database_count = collection.count()
print("\n⑨ 检查数据库记录数量")
print("Chunk 数量：", total_chunks)
print("SeekDB 记录数量：", database_count)
if database_count != total_chunks:
    raise ValueError(
        "SeekDB 数据数量与 Chunk 数量不一致。"
        f"Chunk={total_chunks}，"
        f"SeekDB={database_count}"
    )
print("数据库记录数量检查成功")

first_chunk_id = chunks[0]["id"]
first_record = collection.get(
    ids=first_chunk_id,
    include=["documents", "metadatas"],
)

print("\n⑩ 读取第一条 SeekDB 记录")
print("ID：", first_record["ids"])
print("metadata：", first_record["metadatas"])
print("文本前 100 个字符：")
print(first_record["documents"][0][:100])

print("\n" + "=" * 60)
print("SeekDB 知识库构建总结")
print("=" * 60)
print("文档数量：", config["document_count"])
print("Chunk 数量：", total_chunks)
print("问题数量：", len(qa_pairs))
print("向量维度：", VECTOR_DIM)
print("chunk_size：", config["chunk_size"])
print("overlap：", config["overlap"])
print("数据库目录：", DB_PATH)
print("Database：", DATABASE_NAME)
print("Collection：", COLLECTION_NAME)

del first_record
del collection
del client
del admin
gc.collect()

print("\n" + "=" * 60)
print("CMRC2018 SeekDB 向量知识库构建完成")
print("=" * 60)
