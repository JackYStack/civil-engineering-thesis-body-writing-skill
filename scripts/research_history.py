"""单向加载的候选包络与回程规律。区间参数作集合处理，未用作真实材料标定。"""
from fractions import Fraction as Q
from itertools import combinations

from research_io import text, interval


def q(x):
    if type(x) not in (float, int):
        raise ValueError("路径和包络须为有限数")
    return Q(str(x))


def validate(spec):
    for key in ("名称", "单位", "响应量"):
        text(spec[key])
    peaks = spec.get("试探峰", [])
    rows = spec["包络"]
    if (
        not isinstance(rows, list)
        or len(rows) < 3
        or rows[0] != [0, 0, 0]
        or not isinstance(peaks, list)
        or len(peaks) > 32
    ):
        raise ValueError("给出从零起的分段包络和不超过 32 个候选转折点")
    last = None
    peak = q(spec["峰位"])
    for row in rows:
        x, low, high = map(q, row)
        if low < 0 or high < low:
            raise ValueError("响应上下界非负且有序")
        if last:
            if x <= last[0] or any(
                (b - a) * (1 if x <= peak else -1) < 0 for a, b in zip(last[1:], (low, high))
            ):
                raise ValueError("包络应按控制量递增，峰前不降、峰后不增")
        last = x, low, high
    if peak not in [q(r[0]) for r in rows[1:-1]] or any(not peak < q(h) <= last[0] for h in peaks):
        raise ValueError("峰位须为内节点，试探转折点须在峰后已知范围")
    labels = spec["候选"]
    if len(labels) < 2:
        raise ValueError("至少提出两个候选规律")
    for name, law in labels.items():
        text(name)
        if law == "沿包络":
            continue
        if not isinstance(law, dict) or set(law) != {"残余系数"}:
            raise ValueError("使用沿包络或给出回程直线的残余系数范围")
        lo, hi = interval(law["残余系数"])
        if not 0 <= lo <= hi <= 1:
            raise ValueError("残余系数须在零与一之间")


def envelope(spec, x):
    rows = spec["包络"]
    for a, b in zip(rows, rows[1:]):
        if q(a[0]) <= x <= q(b[0]):
            t = (x - q(a[0])) / (q(b[0]) - q(a[0]))
            return tuple(q(y) * (1 - t) + q(z) * t for y, z in zip(a[1:], b[1:]))
    raise ValueError("路径越出已给包络，不外推")


def residual(spec, law, h):
    over = max(Q(0), h - q(spec["峰位"]))
    return tuple(q(k) * over for k in law["残余系数"])


def bounds(spec, law, h, x):
    if law == "沿包络" or h <= q(spec["峰位"]) or h == x:
        return envelope(spec, x)

    # y=F(h)·(x-r)₊/(h-r)，给定 x≤h，y 随 r 不增。
    def scale(r):
        return max(Q(0), x - r) / (h - r)

    low, high = envelope(spec, h)
    r0, r1 = residual(spec, law, h)
    return low * scale(r1), high * scale(r0)


def predict(spec, history, expose):
    if not isinstance(history, list) or len(history) < 2 or history[0] != 0:
        raise ValueError("完整控制路径须从零开始")
    path = [q(x) for x in history]
    if min(path) < 0 or max(path) > q(spec["包络"][-1][0]):
        raise ValueError("单向历程越出包络")
    return {
        name: [expose(lo, -1), expose(hi, 1)]
        for name, law in spec["候选"].items()
        for lo, hi in [bounds(spec, law, max(path), path[-1])]
    }


def proposals(spec, paths, sensors):
    """给定一组峰后转折点，按每对解释推导严格分开的回程区间和最大间隔。

    分段线性上下界的有向差在端点取最大值。保守地采用可反演通道的最小误差。
    可实施性另由干预设计按具体通道、资源、误差重查。
    """
    from research_model import scalar

    usable = [p for p in paths if p["量"] == spec["响应量"] and all("误差" in sensors[k] for k in p["权重"])]
    if not usable:
        return dict(候选=[], 待核="缺有误差界的反演测法")
    least = min(usable, key=lambda p: p["最坏误差半宽"])
    error = q(least["最坏误差半宽"])
    laws = spec["候选"]
    results = []
    for raw in spec.get("试探峰", []):
        h = q(raw)
        points = {q(row[0]) for row in spec["包络"] if q(row[0]) < h} | {h}
        for law in laws.values():
            if law != "沿包络":
                points.update(residual(spec, law, h))
        grid = sorted(points)
        curves = [{k: bounds(spec, law, h, x) for k, law in laws.items()} for x in grid]
        for first, second in combinations(laws, 2):
            cuts, choices = [], []
            for high, low in [(first, second), (second, first)]:
                gaps = [v[high][0] - v[low][1] - 2 * error for v in curves]
                choices.extend((g, x, high) for g, x in zip(gaps, grid) if g > 0)
                for a, b, u, v in zip(grid, grid[1:], gaps, gaps[1:]):
                    if max(u, v) <= 0:
                        continue
                    left = a if u > 0 else a - u * (b - a) / (v - u)
                    right = b if v > 0 else a - u * (b - a) / (v - u)
                    cuts.append(dict(较高=high, 范围=[scalar(left), scalar(right)], 包含端点=[u > 0, v > 0]))
            row = dict(解释=[first, second], 转折=raw, 分段可分区间=cuts)
            if choices:
                gap, x, high = max(choices)
                row.update(建议路径=[0, raw, float(x)], 较高=high, 最大净间隔=scalar(gap))
            results.append(row)
    return dict(测法=least, 候选=results, 控制单位=spec["单位"], 输出=spec["响应量"])


def integrate(plan, report, paths):
    m = plan["模型"]
    if "历程" not in m:
        return
    spec = m["历程"]
    result = proposals(spec, paths, m["通道"])
    report["回程推导"] = result
    if "干预" in plan:
        return
    options = {}
    for row in result["候选"]:
        p = row.get("建议路径")
        if not p or any(v["水平"] == p for v in options.values()) or p == spec["基准"]:
            continue
        name = "回程" + str(len(options) + 1)
        options[name] = dict(水平=p, 可布置=list(m["通道"]), 复核工况=name + " " + str(p) + " " + spec["单位"])
    if options:
        plan["干预"] = options
