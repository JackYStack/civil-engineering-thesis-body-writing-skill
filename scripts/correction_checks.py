"""可复核的纠正样本。只读取当前项目内的材料，不执行样本中的代码。"""
import json
import math
from hashlib import sha256

from research_io import digest, local, text


def numbers(values):
    if not isinstance(values, list) or not values or any(
        type(v) not in (int, float) or not math.isfinite(v) for v in values
    ):
        raise ValueError("需要非空的有限数值序列")
    return values


def series(data):
    """阶段范围由实际历程和纸面可辨性确定。事件符号不充当系列符号。"""
    n = data["frames"]
    if type(n) is not int or n < 2 or data["encoding"] not in ("series", "event"):
        raise ValueError("未说明记录长度或图例含义")
    marks, events = data["markers"], data["events"]
    for ids in (marks, events):
        if not isinstance(ids, list) or any(type(i) is not int for i in ids):
            raise ValueError("标记应有可回查的原始记录号")
        if ids != sorted(set(ids)) or any(i < 0 or i >= n for i in ids):
            return "frame"
    if data["encoding"] == "event":
        return "ok" if data["line_key"] and marks == events else "legend"
    if not data["symbol"] or data["symbol"] != data["legend_symbol"]:
        return "legend"
    ordinary = set(marks) - set(events)
    if not ordinary:
        return "event-only"
    if not data["stages"]:
        raise ValueError("缺少要读的阶段")
    end = -1
    for lo, hi in data["stages"]:
        if type(lo) is not int or type(hi) is not int or not end < lo <= hi < n:
            raise ValueError("主要阶段应有序、互斥且位于原始记录内")
        if not any(lo <= i <= hi for i in ordinary):
            return "stage"
        end = hi
    return "ok" if len(ordinary) > 1 else "repeat"


def dimensions(data):
    """在纸面坐标中核查水平或竖直的建筑线性尺寸。坐标向右、向下为正。"""
    expected = numbers(data["geometry_mm"])
    labels = numbers(data["labels_mm"])
    scale, total = numbers([data["scale"], data["total_mm"]])
    if scale <= 0 or min(expected) <= 0 or data["axis"] not in ("x", "y"):
        raise ValueError("需指明比例、方向和原几何")
    if len(labels) != len(expected) or not math.isclose(sum(labels), total, abs_tol=1e-6):
        return "total"
    if any(not math.isclose(a, b, abs_tol=1e-3) for a, b in zip(expected, labels)):
        return "order"
    ticks = data["ticks"]
    if len(ticks) != len(expected) + 1:
        return "terminator"
    stations = []
    for pos, dx, dy in ticks:
        numbers([pos, dx, dy])
        if (not 1.99 <= math.hypot(dx, dy) <= 3.01 or abs(abs(dx) - abs(dy)) > .01
                or (dx * dy > 0) != (data["axis"] == "y")):
            return "direction"
        stations.append(pos)
    for a, b, mm in zip(stations, stations[1:], expected):
        if abs((b - a) - mm / scale) > .02:
            return "station"
    return "ok"


def rect(values):
    x0, y0, x1, y1 = numbers(values)
    if not (x0 < x1 and y0 < y1):
        raise ValueError("图框边界无效")
    return x0, y0, x1, y1


def curve_frame(data):
    """Match printed spine strokes to the plot rectangle in SVG points, either direction."""
    x, y, u, v = rect(data["rect"])
    sides = [(x, y, x, v), (x, v, u, v), (u, v, u, y), (u, y, x, y)]
    for stroke in data["strokes"]:
        a, b, c, d = numbers(stroke)
        for side in sides:
            if any(max(abs(i - j) for i, j in zip(side, pair)) <= .02
                   for pair in [(a, b, c, d), (c, d, a, b)]):
                sides.remove(side)
                break
    return "open-frame" if sides else "ok"


def legend_position(data):
    """All rectangles in print mm from the bottom left. Compare against measured trials."""
    x, y, u, v = rect(data["edges"])
    left, bottom, right, top = rect(data["legend"])
    inset, = numbers([data["edge_mm"]])
    trials = [c["blocked_by"] for c in data["candidates"] if c["key"].startswith("lower right/")]
    if (inset < 0 or not trials or not isinstance(data["conflicts"], list)
            or not all(isinstance(hit, list) for hit in trials)):
        raise ValueError("缺少图例试排记录或边距无效")
    if data["conflicts"]:
        return "collision"
    if any(not hit for hit in trials):
        if (left < x or top > v or abs(u - right - inset) > .05 or abs(bottom - y - inset) > .05):
            return "preference"
    return "ok"


def check(kind, data, options):
    if kind == "curve_frame":
        return curve_frame(data)
    if kind == "legend_position":
        return legend_position(data)
    if kind == "series":
        return series(data)
    if kind == "dimensions":
        return dimensions(data)
    if kind == "text":
        need, avoid = options.get("require", []), options.get("avoid", [])
        if not isinstance(data, str) or not (need or avoid) or not all(
                isinstance(v, list) for v in (need, avoid)):
            raise ValueError("文字核查需要原文和具体应见或应改的内容")
        if any(text(s) not in data for s in need):
            return "missing"
        return "unwanted" if any(text(s) in data for s in avoid) else "ok"
    if kind == "value":
        actual, expected, tol = numbers([data["actual"], data["expected"], data["tolerance"]])
        if tol < 0:
            raise ValueError("无效误差限")
        return "ok" if abs(actual - expected) <= tol else "value"
    if kind == "paired":
        left, right, reported = data["left"], data["right"], data["common"]
        if any(not isinstance(x, list) or not x or len(x) != len(set(x)) for x in (left, right)):
            raise ValueError("需要两组逐项可追溯的对象编号")
        return "ok" if sorted(set(left) & set(right)) == sorted(reported) else "pairing"
    raise ValueError("未知核查方法，先登记待验证，补充可复算的判据后重验")


def verify(root, item):
    """原错与反例必须按预期原因失败。原例修正和异源应用必须实际通过。"""
    cases = item["cases"]
    required = {"fixed"} if item["scope"] == "project" else {"before", "fixed", "counter", "transfer"}
    if not required <= cases.keys() or cases.keys() - {"before", "fixed", "counter", "transfer"}:
        raise ValueError("缺少规定的核查样本或存在未知样本")
    sources, results, hashes, seen = {}, {}, {}, set()
    for name, case in cases.items():
        file = text(case["file"])
        path = local(root, file)
        raw = path.read_bytes()
        hashes[file] = sha256(raw).hexdigest()
        content = raw.decode("utf-8-sig")
        if path.suffix.lower() == ".json":
            content = json.loads(content)
        for field in case.get("at", []):
            content = content[field]
        fingerprint = json.dumps(content, sort_keys=True, ensure_ascii=False)
        if fingerprint in seen:
            raise ValueError("不能重复使用同一份观察值充当不同样本")
        seen.add(fingerprint)
        if item["scope"] == "global" or "source" in case:
            src = text(case["source"])
            sources[name] = hashes[src] = digest(local(root, src))
        if name in ("before", "counter"):
            expected = text(case["fails"])
            if expected == "ok":
                raise ValueError("应给出可识别的原错或反例")
        else:
            expected = "ok"
        actual = check(item["check"], content, item.get("options", {}))
        results[name] = actual
        if actual != expected:
            raise ValueError(f"{name} 实得 {actual}，预期 {expected}")
    if item["scope"] == "global":
        if sources["before"] != sources["fixed"] or sources["fixed"] == sources["transfer"]:
            raise ValueError("原错与改正应来自同一原件，迁移需独立来源")
    for ref in item.get("watch", []):
        hashes[text(ref)] = digest(local(root, ref))
    for ref, expected in item.get("measured_from", {}).items():
        if ref not in hashes or hashes[ref] != expected:
            raise ValueError("测量依据已变，需从新原件重新取数")
    return results, hashes
