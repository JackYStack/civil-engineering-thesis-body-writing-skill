"""原始归档仅按明确的项目路径读取，方法决定从当前工作项目继承。"""
from pathlib import Path
import sys

# 兼容直接导入内置科研程序的旧脚本。
if str(Path(__file__).resolve().parents[1]) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import research_methods

project: Path | None = None
methods: Path | None = None


def permissions(scope):
    path = methods if methods is not None else research_methods.default_path(project)
    return research_methods.status(path, research_methods.FIRST_PAIR, scope)


def require_project():
    if project is None:
        raise ValueError("此操作依赖项目归档。请在子命令之前加 --project 项目根目录")
    return project
