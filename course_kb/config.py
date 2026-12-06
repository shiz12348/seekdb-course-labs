"""全局配置：全部通过环境变量覆盖，便于在不同机器上复现运行。"""
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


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
    LLM_BASE_URL = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
    LLM_MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")

    # ---- 上传限制 ----
    MAX_UPLOAD_MB = 10
    ALLOWED_EXT = {".txt", ".md", ".pdf", ".docx"}
    UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")

    # ---- 分块参数 ----
    CHUNK_SIZE = 300
    CHUNK_OVERLAP = 50
