"""本次调用的数据位置。未指定时不搜索当前目录或其他项目。"""
from pathlib import Path

project: Path | None = None


def require_project():
    if project is None:
        raise ValueError("此操作依赖项目归档。请在子命令之前加 --project 项目根目录")
    return project
