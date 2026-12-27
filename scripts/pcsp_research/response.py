"""双向开洞板评估。只读取项目已定义的反力与底面最大挠度通道。"""
from __future__ import annotations

import csv
import hashlib
import io
import math
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

PASS, FAIL, OPEN, UNSEEN = "通过", "未通过", "未决", "未核"


def positive(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("需要数值，不能从未标单位的文本推断")
    x = float(value)
    if not math.isfinite(x) or x <= 0:
        raise ValueError(f"需求、限值和刚度须为有限正数，收到 {value!r}")
    return x


def secant_mm(service_kn, stiffness, unit):
    factors = {"N/mm": 0.001, "kN/mm": 1.0}
    if unit not in factors:
        raise ValueError(f"无法识别刚度单位 {unit!r}")
    return positive(service_kn) / (positive(stiffness) * factors[unit])


@dataclass(frozen=True)
class Case:
    service_kn: float
    design_kn: float
    limit_mm: float

    def __post_init__(self):
        for x in (self.service_kn, self.design_kn, self.limit_mm):
            positive(x)


def joint(capacity: bool | None, displacement: bool | None) -> str:
    if capacity is False or displacement is False:
        return FAIL
    return PASS if capacity is True and displacement is True else OPEN


def first_reach(points, target):
    """返回原始行序（从零起）及位移。调用者先核实通道、加载段与连续性。"""
    target = positive(target)
    if not points or points[0][0] > target:
        return None
    if points[0][0] == target:
        return 0, 0, points[0][1]
    for i in range(len(points) - 1):
        q0, w0 = points[i]
        q1, w1 = points[i + 1]
        if q0 < target <= q1:
            if q1 == target:
                return i, i + 1, w1
            # 只在首达区间做一次十进制插值，避免限值附近二进制中间舍入造成改判。
            a, b, c, d, q = (Decimal(str(x)) for x in (q0, w0, q1, w1, target))
            return i, i + 1, float(b + (q-a)*(d-b)/(c-a))
    return None


@dataclass(frozen=True)
class Curve:
    board: str
    job: str
    digest: str
    complete: bool
    points: tuple[tuple[float, float], ...]

    @classmethod
    def load(cls, path, board, job):
        raw = Path(path).read_bytes()
        rows = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
        prev = None
        flag = None
        points = []
        for line, r in enumerate(rows, 2):
            if (r["base_design_id"], r["job_name"]) != (board, job):
                raise ValueError(f"第 {line} 行基础设计或作业不符")
            step, frame = int(r["step_index"]), int(r["step_frame_index"])
            # 本批每个新分析步省去重复的第零帧。
            allowed = {(1, 0)} if prev is None else {(prev[0], prev[1]+1), (prev[0]+1, 1)}
            if (step, frame) not in allowed:
                raise ValueError(f"第 {line} 行帧序不连续，前一帧 {prev}")
            prev = step, frame
            point = float(r["reaction_load_kN"]), float(r["bottom_max_deflection_mm"])
            if not all(map(math.isfinite, point)):
                raise ValueError(f"第 {line} 行非有限响应")
            points.append(point)
            if flag is not None and r["complete_curve"] != flag:
                raise ValueError(f"第 {line} 行全程完成标记与前文不符")
            flag = r["complete_curve"]
        if not points or flag not in {"0", "1"}:
            raise ValueError("无记录或完成状态不明")
        return cls(board, job, hashlib.sha256(raw).hexdigest(), flag == "1", tuple(points))

    def evaluate(self, case: Case):
        hit = first_reach(self.points, case.service_kn)
        peak = max(q for q, _ in self.points)
        w = None if hit is None else hit[2]
        # 仅复现第五章这一批的证据可用范围。中断上升段的最大读数不作最终峰值。
        usable = self.complete or self.points[-1][0] <= 0.85 * peak
        capacity = peak >= case.design_kn if usable else None
        displacement = w <= case.limit_mm if usable and hit is not None else None
        return dict(作业=self.job, 来源摘要=self.digest, 全程完成=self.complete,
                    首达帧=list(hit[:2]) if hit else None, 首达挠度mm=w,
                    已观测最高荷载kN=peak, 末帧荷载kN=self.points[-1][0],
                    荷载满足=capacity, 挠度满足=displacement,
                    判定=joint(capacity, displacement))


def supplied_curve(path, target, specimen, grade, load, deflection):
    """给定同一试件的一条完整或截取曲线。只核读窗口内数值，不套用项目终止规则。"""
    target = positive(target)
    if not specimen.strip() or load == deflection:
        raise ValueError("须指定对象及两个不同的荷载、挠度通道")
    raw = path.read_bytes()
    rows = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
    names = rows.fieldnames or []
    if len(names) != len(set(names)) or load not in names or deflection not in names:
        raise ValueError("应有唯一的荷载和挠度列，先核实单位为 kN 和 mm")
    points = []
    for i, row in enumerate(rows, 2):
        try:
            pair = (float(row[load]), float(row[deflection]))
        except (ValueError, TypeError) as exc:
            raise ValueError(f"第 {i} 行缺测或数值有误") from exc
        if None in row or not all(map(math.isfinite, pair)):
            raise ValueError(f"第 {i} 行列数或数值异常")
        points.append(pair)
    if not points:
        raise ValueError("曲线缺少数据行")
    basis = dict(来源=path.name, 对象=specimen, 等级=grade, 窗口=[1, len(points)],
                 摘要=hashlib.sha256(raw).hexdigest(), 荷载列kN=load, 挠度列mm=deflection)
    peak = max(q for q, _ in points)
    claims = {"已观测最高荷载": dict(数值=peak, 单位="kN", 含义="所给记录中的最大荷载", 依据=basis)}
    hit = first_reach(points, target)
    if hit:
        i, j, w = hit
        rows = [i+1, j+1]
        claims["首达挠度"] = dict(数值=w, 单位="mm", 含义="首次达到指定荷载时的挠度",
                               依据=dict(basis, 使用荷载kN=target, 取值数据行=rows))
        state = "已有记录点" if points[j][0] == target else "相邻两帧线性插值"
    else:
        state = "首帧已超过指定荷载" if points[0][0] > target else "窗口内未达到指定荷载"
    return {"主张": claims, "指定荷载kN": target, "首达取法": state}


if __name__ == "__main__":
    import argparse
    import json
    parser = argparse.ArgumentParser(description="从单条有序曲线核读首达挠度和已观测最高荷载。数据行从 1 起计。")
    parser.add_argument("file", type=Path)
    parser.add_argument("--对象", required=True)
    parser.add_argument("--使用荷载", type=float, required=True, help="单位 kN")
    parser.add_argument("--等级", choices=["试验", "计算", "合成", "待核"], default="待核")
    parser.add_argument("--荷载列", default="荷载kN")
    parser.add_argument("--挠度列", default="挠度mm")
    args = parser.parse_args()
    data = supplied_curve(args.file, args.使用荷载, args.对象, args.等级, args.荷载列, args.挠度列)
    print(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False))
