"""全局配置：全部通过环境变量覆盖，便于在不同机器上复现运行。

优先级：真实环境变量 > 同目录下的 .env 文件 > 本文件里的默认值。
.env 已写入 .gitignore，用于放 DEEPSEEK_API_KEY 这类不该进仓库的东西。
"""
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def _load_dotenv(path: str) -> None:
    """极简 .env 解析：每行 KEY=VALUE，支持 # 注释与引号，不覆盖已有环境变量。"""
    if not os.path.isfile(path):
        return
    with open(path, "r", encoding="utf-8-sig") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key:
                os.environ.setdefault(key, value)


_load_dotenv(os.path.join(BASE_DIR, ".env"))


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "seekdb-course-kb-dev-secret")

    # ---- MySQL 业务库 ----
    MYSQL_HOST = os.environ.get("MYSQL_HOST", "127.0.0.1")
    MYSQL_PORT = int(os.environ.get("MYSQL_PORT", "3306"))
    MYSQL_USER = os.environ.get("MYSQL_USER", "root")
    MYSQL_PASSWORD = os.environ.get("MYSQL_PASSWORD", "Seekdb@2026")
    MYSQL_DB = os.environ.get("MYSQL_DB", "course_kb")

    # ---- SeekDB 向量库 ----
    # 注意：数据目录必须放在本地磁盘，不能放在网络盘/共享目录，否则 seekdb_open failed
    SEEKDB_PATH = os.environ.get("SEEKDB_PATH", "/tmp/seekdb_course_kb")
    COLLECTION = os.environ.get("SEEKDB_COLLECTION", "course_chunks")

    # ---- 向量化模型 ----
    EMBED_MODEL = os.environ.get(
        "EMBED_MODEL",
        os.path.join(BASE_DIR, "..", "models", "bge-small-zh-v1.5"),
    )
    EMBED_DIM = 512

    # ---- 检索与生成 ----
    TOP_K = int(os.environ.get("RAG_TOP_K", "5"))
    LLM_API_KEY = os.environ.get("DEEPSEEK_API_KEY", "")
    LLM_BASE_URL = os.environ.get("DEEPSEEK_BASE_URL", "https://open.bigmodel.cn/api/paas/v4")
    LLM_MODEL = os.environ.get("DEEPSEEK_MODEL", "glm-4-flash")
    # 主模型 429 限流时依次尝试的备用模型；智谱平台默认带同平台免费模型，
    # 可用 DEEPSEEK_FALLBACK_MODELS=model1,model2 覆盖（留空则关闭回退）。
    _default_fallbacks = "glm-4-flash-250414,glm-4-air" if "bigmodel.cn" in LLM_BASE_URL else ""
    LLM_FALLBACK_MODELS = [
        m.strip()
        for m in os.environ.get("DEEPSEEK_FALLBACK_MODELS", _default_fallbacks).split(",")
        if m.strip()
    ]

    # ---- 上传限制 ----
    MAX_UPLOAD_MB = 10
    ALLOWED_EXT = {".txt", ".md", ".pdf", ".docx"}
    UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")

    # ---- 分块参数 ----
    CHUNK_SIZE = 300
    CHUNK_OVERLAP = 50
