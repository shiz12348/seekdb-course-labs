"""SeekDB 智能检索层：文本抽取、分块、向量化、入库、带权限过滤的检索、答案生成。"""
import json
import os
import re
import time
import urllib.error
import urllib.request
from typing import Iterable

import pyseekdb
from pyseekdb import HNSWConfiguration

from config import Config

# ----------------------------------------------------------------------------
# 惰性单例：模型与向量库客户端只在第一次使用时初始化，避免导入即加载 100MB 模型
# ----------------------------------------------------------------------------
_model = None
_collection = None


def get_model():
    global _model
    if _model is None:
        from sentence_transformers import SentenceTransformer

        model_path = os.path.abspath(Config.EMBED_MODEL)
        if not os.path.isdir(model_path):
            raise RuntimeError(
                f"未找到向量化模型目录：{model_path}\n"
                f"请把 bge-small-zh-v1.5 放到该路径，或设置环境变量 EMBED_MODEL 指向模型目录。"
            )
        _model = SentenceTransformer(model_path, device="cpu")
    return _model


def get_collection():
    global _collection
    if _collection is None:
        os.makedirs(Config.SEEKDB_PATH, exist_ok=True)
        client = pyseekdb.Client(path=Config.SEEKDB_PATH)
        _collection = client.get_or_create_collection(
            name=Config.COLLECTION,
            configuration=HNSWConfiguration(dimension=Config.EMBED_DIM, distance="l2"),
            embedding_function=None,  # 向量由本地 BGE 模型显式计算
        )
    return _collection


def embed(texts: Iterable[str]) -> list[list[float]]:
    model = get_model()
    vectors = model.encode(
        list(texts), normalize_embeddings=True, batch_size=16, show_progress_bar=False
    )
    return [v.tolist() for v in vectors]


# ----------------------------------------------------------------------------
# 文本抽取
# ----------------------------------------------------------------------------
def extract_text(path: str, ext: str) -> str:
    ext = ext.lower()
    if ext in (".txt", ".md"):
        for enc in ("utf-8", "gbk", "utf-16"):
            try:
                with open(path, "r", encoding=enc) as f:
                    return f.read()
            except UnicodeDecodeError:
                continue
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read()

    if ext == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(path)
        return "\n".join((page.extract_text() or "") for page in reader.pages)

    if ext == ".docx":
        import docx

        doc = docx.Document(path)
        parts = [p.text for p in doc.paragraphs]
        for table in doc.tables:
            for row in table.rows:
                parts.append(" | ".join(cell.text.strip() for cell in row.cells))
        return "\n".join(parts)

    raise ValueError(f"不支持的文件类型：{ext}")


def clean_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def split_chunks(text: str, size: int = None, overlap: int = None) -> list[str]:
    """按字符窗口切块，窗口之间保留重叠，避免语义被硬切断。"""
    size = size or Config.CHUNK_SIZE
    overlap = overlap or Config.CHUNK_OVERLAP
    text = clean_text(text)
    if not text:
        return []
    chunks, start = [], 0
    while start < len(text):
        piece = text[start:start + size].strip()
        if len(piece) >= 10 or not chunks:
            if piece:
                chunks.append(piece)
        if start + size >= len(text):
            break
        start += size - overlap
    return chunks


# ----------------------------------------------------------------------------
# 向量库写入 / 删除
# ----------------------------------------------------------------------------
def index_chunks(rows: list[dict]) -> int:
    """rows: [{chunk_id, material_id, course_id, owner_id, visibility, content}]"""
    if not rows:
        return 0
    col = get_collection()
    vectors = embed([r["content"] for r in rows])
    col.upsert(
        ids=[str(r["chunk_id"]) for r in rows],
        embeddings=vectors,
        documents=[r["content"] for r in rows],
        metadatas=[
            {
                "material_id": int(r["material_id"]),
                "course_id": int(r["course_id"]),
                "owner_id": int(r["owner_id"]),
                "visibility": r["visibility"],
                "chunk_index": int(r["chunk_index"]),
            }
            for r in rows
        ],
    )
    return len(rows)


def delete_material_vectors(material_id: int) -> None:
    col = get_collection()
    col.delete(where={"material_id": int(material_id)})


def delete_course_vectors(course_id: int) -> None:
    """删除某门课程在向量库中的全部向量（课程删除时使用）。"""
    col = get_collection()
    col.delete(where={"course_id": int(course_id)})


# ----------------------------------------------------------------------------
# 权限过滤 + 检索
# ----------------------------------------------------------------------------
def build_permission_filter(course_id: int, user_id: int) -> dict:
    """
    检索条件在向量库这一层就限定死（教师与学生使用同一规则）：
    - 本课程公开资料；
    - 自己上传的资料（含自己的私有资料）。
    因此教师不会检索到学生的私有资料，学生也不会检索到其他学生的私有资料。
    """
    return {
        "$and": [
            {"course_id": int(course_id)},
            {"$or": [{"visibility": "public"}, {"owner_id": int(user_id)}]},
        ]
    }


def search(course_id: int, user_id: int, question: str,
           top_k: int = None) -> list[dict]:
    top_k = top_k or Config.TOP_K
    col = get_collection()
    vector = embed([question])[0]
    result = col.query(
        query_embeddings=[vector],
        n_results=top_k,
        where=build_permission_filter(course_id, user_id),
        include=["documents", "metadatas", "distances"],
    )

    ids = result.get("ids", [[]])[0]
    docs = result.get("documents", [[]])[0]
    metas = result.get("metadatas", [[]])[0]
    dists = result.get("distances", [[]])[0]

    hits = []
    for chunk_id, doc, meta, dist in zip(ids, docs, metas, dists):
        hits.append(
            {
                "chunk_id": int(chunk_id),
                "content": doc,
                "metadata": meta or {},
                "distance": float(dist),
                "similarity": round(1.0 / (1.0 + float(dist)), 4),
            }
        )
    return hits


# ----------------------------------------------------------------------------
# 答案生成
# ----------------------------------------------------------------------------
SYSTEM_PROMPT = (
    "你是课程知识库助教。只能依据【参考资料】回答，不要编造资料之外的内容；"
    "如果资料不足以回答，就直接说明资料不足。"
    "输出要求：纯文本，不要用 Markdown 记号（**、##、- 等）和 LaTeX 公式；"
    "函数依赖一律写成 学生→教师 这种箭头形式；分点用 1. 2. 3.；"
    "每句话末尾用 [来源n] 标注依据的片段编号。"
)


def build_prompt(question: str, hits: list[dict]) -> str:
    blocks = []
    for i, hit in enumerate(hits, start=1):
        meta = hit["metadata"]
        title = meta.get("material_title", "资料")
        blocks.append(f"[来源{i}]《{title}》第{meta.get('chunk_index', 0) + 1}段：\n{hit['content']}")
    return "【参考资料】\n" + "\n\n".join(blocks) + f"\n\n【问题】\n{question}"


def call_llm(prompt: str, retries: int = 3) -> str:
    """调用 OpenAI 兼容接口（智谱 GLM / DeepSeek / 硅基流动等）。

    默认使用智谱免费模型 glm-4-flash；主模型 429 限流时立即切换到备用免费模型
    （Config.LLM_FALLBACK_MODELS），同一模型遇到 429/5xx 会重试几次，
    401、402 这类重试没用的错误直接抛出，由上层降级成检索摘要。
    """
    models = []
    for m in [Config.LLM_MODEL] + list(getattr(Config, "LLM_FALLBACK_MODELS", [])):
        if m and m not in models:
            models.append(m)

    url = Config.LLM_BASE_URL.rstrip("/") + "/chat/completions"
    last_error = None

    for model_idx, model in enumerate(models):
        payload = json.dumps(
            {
                "model": model,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0.2,
                "stream": False,
            }
        ).encode("utf-8")

        for attempt in range(1, retries + 1):
            req = urllib.request.Request(
                url,
                data=payload,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {Config.LLM_API_KEY}",
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                return data["choices"][0]["message"]["content"].strip()
            except urllib.error.HTTPError as exc:
                body = exc.read().decode("utf-8", "ignore")[:200]
                last_error = RuntimeError(f"{model} HTTP {exc.code}：{body}")
                # 当前模型 429 限流且还有备用模型：不再空等重试，直接换下一个
                if exc.code == 429 and model_idx < len(models) - 1:
                    break
                # 429 限流 / 5xx 服务端抖动可以重试，401、402 这类重试也没用
                if exc.code in (429, 500, 502, 503, 504) and attempt < retries:
                    time.sleep(1.5 * attempt)
                    continue
                raise last_error from exc
            except Exception as exc:  # 超时、连接重置
                last_error = exc
                if attempt < retries:
                    time.sleep(1.5 * attempt)
                    continue
                if model_idx < len(models) - 1:
                    break
                raise

    raise last_error if last_error else RuntimeError("大模型调用失败")


def generate_answer(question: str, hits: list[dict]) -> tuple[str, bool]:
    """有 Key 走大模型，没有 Key 或调用失败则降级为检索片段摘要。"""
    if not hits:
        return "课程资料中没有检索到相关内容，换一个问法或先上传相关资料再试。", False

    prompt = build_prompt(question, hits)

    if not Config.LLM_API_KEY:
        lines = ["未配置大模型 API Key，已降级为检索结果摘要：\n"]
        for i, hit in enumerate(hits[:3], start=1):
            snippet = hit["content"][:160].replace("\n", " ")
            lines.append(f"[来源{i}]《{hit['metadata'].get('material_title', '资料')}》：{snippet}...")
        return "\n".join(lines), False

    try:
        return call_llm(prompt), True
    except Exception as exc:  # 网络/额度/超时统一降级
        reason = str(exc)[:160] or type(exc).__name__
        lines = [f"大模型调用失败（{type(exc).__name__}：{reason}），已降级为检索结果摘要：\n"]
        for i, hit in enumerate(hits[:3], start=1):
            snippet = hit["content"][:160].replace("\n", " ")
            lines.append(f"[来源{i}]《{hit['metadata'].get('material_title', '资料')}》：{snippet}...")
        return "\n".join(lines), False


def timed(fn, *args, **kwargs):
    start = time.time()
    out = fn(*args, **kwargs)
    return out, int((time.time() - start) * 1000)
