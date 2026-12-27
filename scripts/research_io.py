"""本地研究任务共用的边界、原件版本与区间。"""
from hashlib import sha256
import math
from pathlib import Path
import re

SUMMARY = "相容解释"


def valid_id(key):
    if not isinstance(key, str) or not re.fullmatch(r"[\w-]{1,80}", key) or Path(key).is_reserved():
        raise ValueError("任务编号限文字、数字、下划线和短横线")
    return key


def local(root, name):
    if not isinstance(name, str) or not name.strip() or Path(name).is_absolute():
        raise ValueError("请给出项目内的相对文件名")
    path = (root / name).resolve()
    if not path.is_relative_to(root):
        raise ValueError("输入不在当前项目内")
    return path


def digest(path):
    with path.open("rb") as src:
        h = sha256()
        for chunk in iter(lambda: src.read(1024 * 1024), b""):
            h.update(chunk)
        return h.hexdigest()


def text(s):
    if not isinstance(s, str) or not s.strip():
        raise ValueError("原问、条件、依据与位置均应明确")
    return s


def interval(bounds):
    if (not isinstance(bounds, list) or len(bounds) != 2 or
            any(type(x) not in (int, float) or not math.isfinite(x) for x in bounds)
            or bounds[0] > bounds[1]):
        raise ValueError("区间应为两个有限且有序的数")
    return bounds


def apart(a, b):
    return a[1] < b[0] or b[1] < a[0]
