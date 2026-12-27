"""比较完整、同步、同单位的两通道首次达限记录。时间坐标可用单调加载参数代替。"""
from math import isfinite
from typing import NamedTuple


class Order(NamedTuple):
    first_a: float | None
    first_b: float | None
    earlier: str


def first_pair(frames, limit):
    """frames 按原始顺序给出 (坐标, A, B)。先后仅指记录帧，不作跨帧插值。"""
    def number(x):
        return type(x) in (int, float) and isfinite(x)

    if not number(limit) or limit <= 0:
        raise ValueError("阈值应为同一单位的有限正数")
    previous = a = b = None
    for x, u, v in frames:
        if not all(map(number, (x, u, v))):
            raise ValueError("非有限数值或通道缺测")
        if previous is None:
            if max(u, v) >= limit:
                raise ValueError("首帧已经达限，缺少两通道均未达限的起点")
        elif x <= previous:
            raise ValueError("两通道须同步并按坐标严格递增")
        if a is None and u >= limit:
            a = x
        if b is None and v >= limit:
            b = x
        previous = x
    if previous is None:
        raise ValueError("缺少加载记录")
    if a is None or b is None:
        return Order(a, b, "未齐")
    return Order(a, b, "A" if a < b else "B" if b < a else "同帧")
