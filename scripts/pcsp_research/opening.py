"""核对已归档的 53° BFRP 斜杆预设裂面历程。仅标准库，无求解或写出。"""
import argparse
import csv
import math
from decimal import Decimal
from itertools import product
from pathlib import Path
from typing import NamedTuple

from pcsp_paths import project as ROOT, require_project
SOURCE = (ROOT / "03_研究记录/夹心墙板科研智能体实测"
          / "公开直剪/三维肋面与劈裂/汇总/入口开口历程.csv") if ROOT else None
START, END = 1000*2.3/8000, 1000*2*.10/2.3  # μm
COVER = SOURCE.with_name("保护层开口历程.csv") if SOURCE else None
FARS, COVERS = (75, 120), (10, 15, 25)
MESHES = ((.03, 5), (.015, 5), (.03, 8))


def plane_area(c):
    """入口开口历程.py 核对的节点分配总面积（mm²），保护层 c 按肋顶计（mm）。"""
    if c not in COVERS:
        raise ValueError(f"本批保护层厚度仅有 {COVERS} mm")
    return 80 * c + 37.68


def histories(path=SOURCE, *, cover=False):
    if path is None:
        require_project()
    if cover:
        groups = {(far, c, step, n): [] for far, c, (step,n) in product(FARS, COVERS, MESHES)}
    else:
        groups = {key: [] for key in product((15,120), (0,30000), (.03,.015))}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for i, record in enumerate(csv.DictReader(stream), 2):
            row = {k: float(v) for k, v in record.items()}
            key = row["far"], row["k"], row["step"]
            if cover:
                key = row["far"], row["c"], row["step"], row["layers"]
                if row["k"] != 0:
                    raise ValueError("保护层计算须固定无横向弹簧条件")
            if key not in groups or not all(map(math.isfinite, row.values())):
                raise ValueError(f"第 {i} 行边界、约束、步长或数值异常")
            seq = groups[key]
            if not math.isclose(row["D"], (len(seq)+1)*row["step"], abs_tol=1e-9):
                raise ValueError(f"第 {i} 行 {key} 加载步缺失、重复或错序")
            if row["maxUm"] < max(row["edgeUm"], row["wallUm"]) or row["openArea"] < 0:
                raise ValueError(f"第 {i} 行局部开口或面积异常")
            if cover and row["damageArea"] > plane_area(row["c"]):
                raise ValueError(f"第 {i} 行初始软化面积超出预设面（mm²）")
            if row["damageArea"] < row["openArea"] or (seq and any(
                    row[k] < seq[-1][k] for k in ("damageArea", "openArea"))):
                raise ValueError(f"第 {i} 行历史阈值面积异常")
            seq.append(row)
    for key, seq in groups.items():
        if not seq or seq[-1]["D"] != 1.86:
            raise ValueError(f"{key} 历程未覆盖约定终点")
        highest = 0
        for row in seq:
            highest = max(highest, row["maxUm"])
            if any((highest >= limit) != (row[field] > 0)
                   for field, limit in (("damageArea", START), ("openArea", END))):
                raise ValueError(f"{key} 历史开口与面积阈值不符")
    return groups


def events(seq):
    """只给达到阈值的首个记录点，缺项仅指本段未见。"""
    def first(predicate):
        return next((r["D"] for r in seq if predicate(r)), None)
    return (first(lambda r: r["wallUm"] >= START),
            first(lambda r: r["edgeUm"] >= START),
            first(lambda r: r["peakX"] == r.get("c", 10)+5 and r["peakZ"] == 0),
            first(lambda r: r["openArea"] > 0))


def changes(narrow, wide):
    """两个计算域的最大开口比较，列出所有相邻异号点或相等点。"""
    out, last = [], None
    for a, b in zip(narrow, wide, strict=True):
        if any(a[k] != b[k] for k in ("D", "k", "step")) or (a["far"], b["far"]) != (15, 120):
            raise ValueError("须按相同约束、步长和滑移配对两个计算域")
        d, delta = a["D"], a["maxUm"] - b["maxUm"]
        if delta == 0:
            out.append((d, d))
        elif last and last[1]*delta < 0:
            out.append((last[0], d))
        last = d, delta
    return out


def cover_results(groups):
    """只在同一计算域、步长和网格下比较。百分数以 10 mm 为基准。"""
    for far, (step, layers) in product(FARS, MESHES):
        trio = [groups[far,c,step,layers] for c in COVERS]
        last = [seq[-1] for seq in trio]
        ordered = sum(a["maxUm"] > b["maxUm"] > c["maxUm"]
                      for a,b,c in zip(*trio,strict=True))
        yield (far, step, layers, [r["maxUm"] for r in last],
               [r["V"]/1000 for r in last], 100*(1-last[-1]["maxUm"]/last[0]["maxUm"]),
               ordered, len(trio[0]))


def area_ratio(row):
    return 100 * row["damageArea"] / plane_area(row["c"])


def _check_pair(a, b):
    keys = ("D", "far", "k", "step", "layers")
    if any(r.get("c") not in COVERS or any(type(r.get(k)) not in (int, float) for k in keys)
           for r in (a, b)):
        raise ValueError("须提供本批保护层历程的工况和滑移")
    if a["c"] >= b["c"] or any(a[k] != b[k] for k in keys):
        raise ValueError("保护层比较应从薄到厚，且滑移、边界、约束与离散条件相同")
    if a["k"] != 0 or a["far"] not in FARS or (a["step"], a["layers"]) not in MESHES:
        raise ValueError("仅比较本批无横向弹簧的保护层工况")
    d, step = a["D"], a["step"]
    if not 0 < d <= 1.86 or d != round(round(d / step) * step, 6):
        raise ValueError("须按本批加载步选取滑移（mm）")


class CommonArea(NamedTuple):
    """面积均为 mm²。汇总界限保留原值，extra_mm2 和 delta 仅供假设分区。"""
    lower: float
    upper: float
    threshold: float
    extra_min: float
    extra_max: float
    extra_mm2: float | None
    delta: float | None
    direction: str


def _area(value, low, high, name):
    if type(value) not in (int, float) or not low <= value <= high:
        raise ValueError(f"{name}须在 [{low}, {high}] mm² 内")
    return Decimal(str(value))


def common_area(thin, thick, *, extra_mm2=None):
    """按同坐标分区、非负且守恒的权重，推算厚组共同区初始软化面积相对薄组的变化。

    输入为 histories(COVER, cover=True) 的两行。E 仅作假设，缺省时仅按汇总界限判向。
    """
    _check_pair(thin, thick)
    common, total = (plane_area(r["c"]) for r in (thin, thick))
    a = _area(thin.get("damageArea"), 0, common, "薄组初始软化面积")
    b = _area(thick.get("damageArea"), 0, total, "厚组初始软化面积")
    # 以表内十进制数计算，避免几何边界、持平点因二进制相减产生微小异号。
    capacity = Decimal(str(common))
    extra_min = max(0, b - capacity)
    extra_max = min(b, Decimal(str(total)) - capacity)
    threshold = b - a
    lower, upper = threshold - extra_max, threshold - extra_min
    delta = None
    lo, hi = lower, upper
    if extra_mm2 is not None:
        e = _area(extra_mm2, float(extra_min), float(extra_max), "假设的新增区初始软化面积")
        lo = hi = delta = float(threshold - e)
    if hi < 0:
        direction = "减小"
    elif lo > 0:
        direction = "增大"
    elif lo == hi == 0:
        direction = "持平"
    else:
        direction = "未决"
    return CommonArea(float(lower), float(upper), float(threshold), float(extra_min),
                      float(extra_max), extra_mm2, delta, direction)


def cover_stages(thin, thick, value):
    """同滑移比较厚、薄两组。返回记录点的连续区段，保留相等点和短暂反转。"""
    spans = []
    for a, b in zip(thin, thick, strict=True):
        _check_pair(a, b)
        d = a["D"]
        delta = value(b) - value(a)
        sign = (delta > 0) - (delta < 0)
        if spans and spans[-1][2] == sign:
            spans[-1] = (spans[-1][0], d, sign)
        else:
            spans.append((d, d, sign))
    return spans


def describe(spans):
    labels = {-1: "较小", 0: "相同", 1: "较大"}
    parts = []
    for lo, hi, sign in spans:
        interval = f"{lo:g}" if lo == hi else f"{lo:g}～{hi:g}"
        parts.append(f"{interval} {labels[sign]}")
    return "，".join(parts)


def pair_at(data, far, step, layers, slip):
    """取 10、25 mm 两组的同一输出点，保留真实步长，不作就近替代。"""
    try:
        return [next(r for r in data[far,c,step,layers] if r["D"] == slip) for c in (10, 25)]
    except (KeyError, StopIteration) as exc:
        raise ValueError("未找到该边距、步长、层数和滑移的保护层配对记录") from exc


def report(assume_extra_mm2=None):
    groups = histories()
    data = histories(COVER, cover=True)
    if assume_extra_mm2 is not None:
        far, step, layers, slip, e = assume_extra_mm2
        pair = pair_at(data, far, step, layers, slip)
        assumed = common_area(*pair, extra_mm2=e)
        print(f"单独假设 10→25 mm，另三侧边距 {far:g} mm，步长 {step:g} mm，径向 {layers:g} 层，"
              f"滑移 {slip:g} mm，新增区初始软化面积 E = {e} mm²。")
        print(f"按此假设，预设面共同区初始软化面积变化 {assumed.delta:+} mm²，{assumed.direction}。"
              "以下汇总界限不采用该假设。")

    print("53° BFRP 斜杆，保护层 10 mm，锚深 40 mm。仅为预设裂面有限元计算。")
    print("首个满足条件的板间滑移（mm），未见指截至 1.86 mm 的记录。")
    print("另三侧边距  单道刚度  步长  孔壁初软  外缘初软  最大开口到外缘  裂面完全软化面积首次非零")
    for (far, k, step), seq in groups.items():
        values = ["未见" if v is None else f"{v:.3f}" for v in events(seq)]
        print(f"{far} mm  {k/1000:g} kN/mm  {step:.3f}", *values, sep="  ")
    for k, step in product((0, 30000), (.03, .015)):
        bounds = changes(groups[15,k,step], groups[120,k,step])
        print(f"两域最大开口交叉，单道刚度 {k/1000:g} kN/mm，步长 {step:.3f} mm", bounds)

    print("保护层历程来源", COVER.relative_to(ROOT))
    print("无横向弹簧，按保护层 10、15、25 mm 排列。终点滑移 1.86 mm。下列各行按不同离散方式复算。")
    print("区段按同一滑移（mm）比较 25 mm 组相对 10 mm 组的大小，仅列输出点。")
    print(f"按入口开口历程.py 的预设面面积 80c + 37.68（mm²）和节点历史最大开口 ≥ {START:g} μm"
          " 统计初始软化面积。薄、厚组全区分别记为 A、B，厚组新增区记为 E。")
    print(f"假定两组按同坐标分区，面积权重非负且守恒。共同区 {plane_area(10)} mm²，"
          f"新增区 {plane_area(25)-plane_area(10):g} mm²。汇总表未记录 E，仅推算算术界限，无分区实测。")
    print("共同区变化 = B−A−E（mm²）。在可行范围内，E 低于、等于、高于 B−A 时分别增大、持平、减小。")
    for far, step, n, w, v, drop, count, total in cover_results(data):
        print(f"边距 {far} mm，步长 {step:.3f} mm，径向 {n} 层",
              "最大开口 μm", [round(x,3) for x in w], "单杆剪力 kN", [round(x,4) for x in v],
              f"开口降幅 {drop:.2f}%，同滑移严格递减 {count}/{total} 步")
        rows = [data[far,c,step,n][-1] for c in COVERS]
        print("  达初始软化阈值面积 mm²", [round(r["damageArea"],2) for r in rows],
              "占预设面 %", [round(area_ratio(r),2) for r in rows],
              "完全软化面积 mm²", [r["openArea"] for r in rows])
        thin, thick = data[far,10,step,n], data[far,25,step,n]
        print("  软化面积", describe(cover_stages(thin, thick, lambda r: r["damageArea"])))
        print("  面积占比", describe(cover_stages(thin, thick, area_ratio)))
        for slip in (.60, 1.86):
            a, b = pair_at(data, far, step, n, slip)
            result = common_area(a, b)
            print(f"  滑移 {slip:.2f} mm，A = {a['damageArea']:.2f}，B = {b['damageArea']:.2f}，"
                  f"共同区变化约 [{result.lower:+.2f}, {result.upper:+.2f}] mm²，{result.direction}。"
                  f" E ∈ [{result.extra_min}, {result.extra_max}]，B−A = {result.threshold} mm²。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assume-extra-mm2", nargs=5, type=float,
                        metavar=("FAR", "STEP", "LAYERS", "SLIP", "E"),
                        help="仅对一对 10→25 mm 保护层记录假设分区面积。依次给另三侧边距（mm）、"
                             "步长（mm）、径向层数、滑移（mm）、新增区初始软化面积（mm²）")
    try:
        args = parser.parse_args()
        require_project()
        report(args.assume_extra_mm2)
    except ValueError as exc:
        parser.error(str(exc))
