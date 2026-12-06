import platform
import sys
from importlib.metadata import version

import torch

print("=" * 60)
print("SeekDB 实验1：环境检查")
print("=" * 60)

print("操作系统：", platform.system())
print("Python版本：", sys.version)
print("Python位置：", sys.executable)

print("\nPython包版本：")
packages = [
    "pyseekdb",
    "sentence-transformers",
    "datasets",
    "openai",
]

for package in packages:
    try:
        print(f"{package}: {version(package)}")
    except Exception as e:
        print(f"{package}: 未正确安装")
        print("错误信息：", e)

print("\nPyTorch版本：", torch.__version__)
print("CUDA是否可用：", torch.cuda.is_available())

print("=" * 60)
print("环境检查结束")
