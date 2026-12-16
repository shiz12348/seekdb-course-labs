"""定位本地 BGE 模型目录：优先环境变量 BGE_MODEL_PATH，其次 ~/seekdb-labs 与桌面实验目录。"""
import os
from pathlib import Path


def resolve_model_path() -> Path:
    name = "bge-small-zh-v1.5"
    candidates = []
    env = os.environ.get("BGE_MODEL_PATH")
    if env:
        candidates.append(Path(env).expanduser())
    candidates += [
        Path.home() / "seekdb-labs" / "models" / name,
        Path.home() / "Desktop" / "seekdb-labs" / "models" / name,
    ]
    for p in candidates:
        if p.is_dir() and (p / "config.json").exists():
            return p
    raise FileNotFoundError(
        "找不到本地 BGE 模型 bge-small-zh-v1.5，请设置环境变量 BGE_MODEL_PATH 指向模型目录"
    )
