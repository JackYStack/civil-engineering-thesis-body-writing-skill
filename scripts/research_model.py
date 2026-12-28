"""小型线性观测模型。只解释声明的量、系数与组界，不执行输入中的程序。"""
from fractions import Fraction
from itertools import combinations
import math

import research_history as history
from research_io import SUMMARY, interval, text


def number(x):
    if isinstance(x, Fraction):
        return x
    if type(x) not in (int, float) or not math.isfinite(x):
        raise ValueError("系数、控制量与误差须为有限数")
    return Fraction(str(x))


def expose(x, side):
    """区间端点按输入十进制运算。转回 JSON 时取外侧，接触的闭区间不能被截断。"""
    if x.denominator == 1:
        return int(x)
    out = float(x)
    if (Fraction(str(out)) - x) * side < 0:
        out = math.nextafter(out, math.inf * side)
    return out


def combine(weights, bounds):
    lo = hi = Fraction(0)
    for k, weight in weights.items():
        low, high = (v * weight for v in map(number, interval(bounds[k])))
        lo += min(low, high)
        hi += max(low, high)
    return [expose(lo, -1), expose(hi, 1)]


def scalar(x):
    return int(x) if x.denominator == 1 else str(x)


def validate(model):
    states, sensors = model["量"], model["通道"]
    if not states or not sensors or set(states) & set(sensors) or SUMMARY in set(states) | set(sensors):
        raise ValueError("分别命名待求量和原始通道，不得重名")
    if "历程" in model:
        spec = model["历程"]
        history.validate(spec)
        target = spec["响应量"]
        if ("控制" in model or target not in states or any("预测" in s for s in states.values())):
            raise ValueError("历程响应须单独定义一个已有量，预测由路径推导")
        pred = predictions(model)
        states = dict(states)
        states[target] = dict(states[target], 预测=pred[target])
    control = model.get("控制")
    if control:
        text(control["名称"])
        text(control["单位"])
        a, b = interval(control["范围"])
        if not a <= number(control["基准"]) <= b:
            raise ValueError("控制量基准在声明范围外")
    hypotheses = []
    for key, state in states.items():
        text(key)
        text(state["定义"])
        text(state["单位"])
        if "预测" not in state:
            continue
        pred = state["预测"]
        if not hypotheses:
            hypotheses = list(pred)
        if len(hypotheses) < 2 or set(pred) != set(hypotheses):
            raise ValueError("各项可预测的量须有同一组竞争解释")
        for h, spec in pred.items():
            text(h)
            if isinstance(spec, dict) and set(spec) in ({"下界"}, {"上界"}):
                number(next(iter(spec.values())))
            elif isinstance(spec, dict):
                if not control or set(spec) != {"基值", "斜率"}:
                    raise ValueError("线性响应须有控制量、基值和单位控制量变化的斜率")
                interval(spec["基值"])
                interval(spec["斜率"])
            else:
                interval(spec)
    if not hypotheses:
        raise ValueError("至少一个待求量应有两种可检验预测")
    for key, sensor in sensors.items():
        text(key)
        text(sensor["参考系"])
        text(sensor["等级"])
        interval(sensor["窗口"])
        combo = sensor["组合"]
        if not combo or set(combo) - set(states) or any(not number(k) for k in combo.values()):
            raise ValueError(key + " 须给出非零的已定义量系数")
        if any(states[k]["单位"] != sensor["单位"] for k in combo):
            raise ValueError(key + " 组合各项的单位必须一致，先按原件换算")
        if number(sensor.get("误差", 0)) < 0:
            raise ValueError("误差半宽不得为负")
        if type(sensor.get("代价", 1)) is not int or sensor.get("代价", 1) < 0:
            raise ValueError("通道代价应为非负整数")
    # 一个联合解释只能使用同一批次、同一阶段的通道。
    for field in ("等级", "窗口"):
        if any(v[field] != next(iter(sensors.values()))[field] for v in sensors.values()):
            raise ValueError("不同" + field + "的记录应分开建模，不能联立")
    return hypotheses


def predictions(model, level=None):
    if "历程" in model:
        spec = model["历程"]
        path = spec["基准"] if level is None else level
        return {spec["响应量"]: history.predict(spec, path, expose)}
    control = model.get("控制")
    delta = Fraction()
    if level is not None:
        if not control or not control["范围"][0] <= number(level) <= control["范围"][1]:
            raise ValueError("干预水平越出已声明的控制量范围")
        delta = number(level) - number(control["基准"])
    return {k: {h: combine({"基值": 1, "斜率": delta}, spec) if isinstance(spec, dict) and "斜率" in spec else spec
                for h, spec in state["预测"].items()}
            for k, state in model["量"].items() if "预测" in state}


def solve(rows, target):
    """求通道权重 w 使 Aᵀw=e。相关的冗余通道另作校核。"""
    keys = list(rows)
    axes = sorted({target} | {k for row in rows.values() for k in row})
    system = [[number(rows[k].get(axis, 0)) for k in keys] + [Fraction(axis == target)]
              for axis in axes]
    for col in range(len(keys)):
        pivot = next((i for i in range(col, len(system)) if system[i][col]), None)
        if pivot is None:
            return None
        row = system.pop(pivot)
        row = [v / row[col] for v in row]
        system.insert(col, row)
        for i, other in enumerate(system):
            if i != col and other[col]:
                system[i] = [v - other[col] * u for v, u in zip(other, row)]
    if any(row[-1] for row in system[len(keys):]):
        return None
    return {k: system[i][-1] for i, k in enumerate(keys) if system[i][-1]}


def designs(model):
    sensors = model["通道"]
    # 按状态间的连接分块。只在同一连通分量中枚举最小解。
    for target in model["量"]:
        known = {target}
        for _ in range(len(model["量"])):
            for sensor in sensors.values():
                if known.intersection(sensor["组合"]):
                    known.update(sensor["组合"])
        keys = [k for k, v in sensors.items() if known.intersection(v["组合"])]
        if len(keys) > 12:
            raise ValueError("同一连通分量超过 12 个候选通道，按测区或受力路径拆分后再穷举")
        for size in range(1, min(len(keys), len(known)) + 1):
            for group in combinations(keys, size):
                w = solve({k: sensors[k]["组合"] for k in group}, target)
                if w and len(w) == size:
                    yield target, w


def compatible(model, observations, limits, *, witness=None):
    """有理数对偶单纯形可行性检验，目标函数恒为零。找不到可行基时返回冲突。"""
    axes = list(model["量"])
    # 所有状态允许正负。用同一个 t≥0 表示 x_i=y_i−t，y_i≥0，不改可行域。
    free = list(range(len(axes) + 1))
    basis, rows, rhs = [], [], []

    def add(row, bound):
        rows.append(row + [-sum(row)])
        rhs.append(bound)
        basis.append(len(free) + len(basis))

    for key, bounds in {**observations, **limits}.items():
        terms = model["通道"][key]["组合"] if key in observations else {key: 1}
        row = [number(terms.get(k, 0)) for k in axes]
        if isinstance(bounds, dict):
            low, high = bounds.get("下界"), bounds.get("上界")
        else:
            low, high = interval(bounds)
        if high is not None:
            add(row, number(high))
        if low is not None:
            add([-x for x in row], -number(low))

    # 字典中每一行表示 basic_i = rhs_i - row_i · free。双侧按 Bland 规则选主元。
    for _ in range(10000):
        i = min((r for r, b in enumerate(rhs) if b < 0), key=basis.__getitem__, default=None)
        if i is None:
            if witness is not None:
                values = dict(zip(basis, rhs))
                offset = values.get(len(axes), Fraction())
                witness.update({k: scalar(values.get(j, Fraction())-offset) for j, k in enumerate(axes)})
            return True
        j = min((c for c, a in enumerate(rows[i]) if a < 0), key=free.__getitem__, default=None)
        if j is None:
            return False
        pivot = rows[i][j]
        rows[i][j] = Fraction(1)
        rows[i] = [a / pivot for a in rows[i]]
        rhs[i] /= pivot
        for k, row in enumerate(rows):
            if k != i and row[j]:
                factor = row[j]
                row[j] = Fraction()
                rows[k] = [v - factor*p for v, p in zip(row, rows[i])]
                rhs[k] -= factor * rhs[i]
        basis[i], free[j] = free[j], basis[i]
    return None  # 计算预算耗尽，不能据此剔除任何解释。


def endpoints(bounds):
    if isinstance(bounds, dict):
        return bounds.get("下界"), bounds.get("上界")
    return bounds


def observable_pairs(model, expected, allowed, contenders):
    """两解释可产生同一读数 iff 存在 Δx∈X_h−X_j，逐通道 |AΔx|≤2ε。

    仅适用于已声明的独立区间界。未预测的干扰分量保持自由。
    从全组删点，找到一个极小分离组后仅分支排除组内点，覆盖其余极小解。
    """
    sensors = model["通道"]
    for h, j in combinations(contenders, 2):
        limits = {}
        for key, pred in expected.items():
            a, b = endpoints(pred[h]), endpoints(pred[j])
            bounds = {}
            for end, x, y in (("下界", a[0], b[1]), ("上界", a[1], b[0])):
                if x is not None and y is not None:
                    bounds[end] = number(x)-number(y)
            if bounds:
                limits[key] = bounds
        noise = {k: 2*number(sensors[k].get("误差", 0)) for k in allowed}
        cache = {}

        def separated(group):
            if not group:
                return False
            if group not in cache:
                obs = {k: {"下界": -noise[k], "上界": noise[k]} for k in sorted(group)}
                match = compatible(model, obs, limits)
                if match is None or len(cache) >= 4096:
                    raise ValueError("联合判别计算超限，须拆分测区后再设计")
                cache[group] = not match
            return cache[group]

        if not limits:
            continue
        queue = [frozenset(allowed)]
        seen, found = set(), set()
        while queue:
            group = queue.pop()
            if group in seen or not separated(group):
                continue
            seen.add(group)
            small = group
            for k in sorted(group):
                if separated(small - {k}):
                    small = small - {k}
            if small not in found:
                found.add(small)
                yield small, [h, j]
            queue.extend(group - {k} for k in sorted(small))


def intervention_ranges(model, paths, contenders):
    """响应区间在控制量基准两侧各自线性。求误差包络严格分开的控制量区间。"""
    control = model.get("控制")
    if not control:
        return []
    center = number(control["基准"])
    lower, upper = map(number, control["范围"])

    def bound(form, high, direction):
        # 返回截距和对原控制量的斜率。向低水平干预时，区间乘负数须交换端点。
        if isinstance(form, dict) and "斜率" not in form:
            x = form.get("上界" if high else "下界")
            return None if x is None else (number(x), 0)
        if isinstance(form, list):
            return number(form[int(high)]), 0
        slope = form["斜率"][int(high if direction > 0 else not high)]
        return number(form["基值"][int(high)]), number(slope)

    intervals = []
    for path in paths:
        spec = model["量"][path["量"]].get("预测")
        if not spec:
            continue
        err = sum(abs(Fraction(v)) * number(model["通道"][k].get("误差", 0))
                  for k, v in path["权重"].items())
        unknown = [k for k in path["权重"] if "误差" not in model["通道"][k]]
        for first, second in combinations(contenders, 2):
            for h, j in ((first, second), (second, first)):
                for sign, lo, hi in ((-1, lower, center), (1, center, upper)):
                    left, right = bound(spec[h], True, sign), bound(spec[j], False, sign)
                    if lo == hi or left is None or right is None:
                        continue
                    gap, gradient = right[0]-left[0]-2*err, right[1]-left[1]
                    start, end = gap+gradient*(lo-center), gap+gradient*(hi-center)
                    if max(start, end) <= 0:
                        continue
                    a = lo if start > 0 else center-gap/gradient
                    b = hi if end > 0 else center-gap/gradient
                    intervals.append(dict(控制量=control["名称"], 单位=control["单位"],
                                          量=path["量"], 测法=path["权重"], 较低=h, 较高=j,
                                          范围=[scalar(a), scalar(b)], 包含端点=[start > 0, end > 0],
                                          未知误差=unknown))
    return intervals


def formulas(model):
    for key, w in designs(model):
        err = sum(abs(v) * number(model["通道"][k].get("误差", 0)) for k, v in w.items())
        yield dict(量=key, 权重={k: scalar(v) for k, v in w.items()}, 最坏误差半宽=expose(err, 1))


def domains(model, paths, observations):
    found = {}
    for formula in paths:
        terms = formula["权重"]
        if set(terms) <= observations.keys():
            bounds = combine({k: Fraction(v) for k, v in terms.items()}, observations)
            found.setdefault(formula["量"], []).append(dict(权重=terms, 区间=bounds))
    return found
