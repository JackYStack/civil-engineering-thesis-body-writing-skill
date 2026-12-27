"""复核第五章历史割线估算和首达插值对各单项的影响。只读已核定批次。"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import math
from pathlib import Path

from response import Case, PASS, joint, positive, secant_mm

from pcsp_paths import require_project

FIFTH = require_project() / "03_研究记录/第五章-使用荷载挠度复核"
ARCHIVE = FIFTH / "既有布置挠度复核.csv"
# 批次与两条未全程结束记录的可用性，已按原曲线和末帧条件复核。仅规整换行。
BATCH = "242147475edc064585cbfc014a6d6b74e2de47c641f61a9c63f121b0fb529b76"


def compare(case, peak_kn, estimate_mm, curve_mm):
    """只替换使用挠度取法。逐项比较原读数，不用显示精度比较余量。"""
    load = positive(peak_kn) >= case.design_kn
    before = positive(estimate_mm) <= case.limit_mm
    after = positive(curve_mm) <= case.limit_mm
    return dict(load_ok=load, before=before, after=after, changed=before != after,
                old=joint(load, before) == PASS, new=joint(load, after) == PASS)


def checked(record):
    row = record.copy()
    for key in ("Qk_kN", "Qd_kN", "Qcr_kN", "Kcr_kN每mm", "Qmax_kN", "估算挠度_mm",
                "插值挠度_mm", "限值_mm"):
        row[key] = positive(float(row[key]))
    case = Case(row["Qk_kN"], row["Qd_kN"], row["限值_mm"])
    estimate = secant_mm(case.service_kn, row["Kcr_kN每mm"], "kN/mm")
    if not math.isclose(estimate, row["估算挠度_mm"], rel_tol=1e-9):
        raise ValueError("开裂点割线刚度与估算不一致")
    row.update(compare(case, row["Qmax_kN"], row["估算挠度_mm"], row["插值挠度_mm"]))
    row["trigger"] = case.service_kn > row["Qcr_kN"]
    flags = {"原两项通过": row["old"], "复核两项通过": row["new"],
             "原通过转未通过": row["old"] and not row["new"],
             "原未通过转通过": not row["old"] and row["new"],
             "使用荷载高于开裂荷载": row["trigger"]}
    for k, flag in flags.items():
        if row[k] != str(int(flag)):
            raise ValueError(f"{k} 与复算不符")
    return row


def read_cases(path=ARCHIVE):
    data = path.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(data).hexdigest() != BATCH:
        raise ValueError("归档已变更。请按原批次恢复或从原始曲线重新核读，勿套用历史判断。")
    rows = []
    for line, record in enumerate(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))), 2):
        try:
            rows.append(dict(checked(record), line=line))
        except (KeyError, ValueError) as exc:
            raise ValueError(f"{path.name} 第 {line} 行 {exc}") from exc
    return rows


def summary(rows):
    targets = [r for r in rows if r["old"] and r["trigger"]]
    return dict(记录=len(rows), 挠度改变=sum(r["changed"] for r in rows),
                联合改变=sum(r["old"] != r["new"] for r in rows),
                仅挠度改变=sum(r["changed"] and r["old"] == r["new"] for r in rows),
                原通过且超过开裂荷载=len(targets),
                直接否决能纠正=sum(not r["new"] for r in targets),
                直接否决会误伤=sum(r["new"] for r in targets),
                反向改判=sum(r["new"] and not r["old"] for r in rows))


def find(rows, job, height):
    matches = [r for r in rows if (r["布置"], r["场景"]) == (job, "hfut_C_" + height)]
    if len(matches) != 1:
        raise ValueError("本批无唯一对应工况。请核对完整布置编号与 30m 或 100m 场景，另列产品单独查证。")
    return matches[0]


def explain(r):
    def verdict(value):
        return "通过" if value else "未通过"

    change = "挠度与联合结论改变" if r["old"] != r["new"] else (
        "保留联合结论，改写挠度判断及原因" if r["changed"] else "保留原单项及联合判定")
    i = int(r["插值左端序号从零起"])
    return "\n".join((
        f'{r["布置"]}  {r["场景"]}  {change}',
        f'荷载  已观测最高 {r["Qmax_kN"]:.6g} / 需求 {r["Qd_kN"]:.6g} kN，{verdict(r["load_ok"])}',
        f'挠度  使用荷载 {r["Qk_kN"]} kN，限值 {r["限值_mm"]} mm。'
        f'割线 {r["估算挠度_mm"]:.6g} mm {verdict(r["before"])} → '
        f'首达插值 {r["插值挠度_mm"]:.6g} mm {verdict(r["after"])}',
        f'联合  {verdict(r["old"])} → {verdict(r["new"])}。开裂荷载 {r["Qcr_kN"]:.6g} kN 仅供核对加载阶段。',
        f'归档第 {r["line"]} 行，{r["曲线文件"]}，首达区间行序 {i}、{i+1}（从零起）。'
        f'全程完成标记 {r["全程完成"]}。'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", nargs="?", help="完整布置编号，例如 B0464-L1-regular-p")
    parser.add_argument("height", nargs="?", choices=("30m", "100m"))
    args = parser.parse_args()
    try:
        rows = read_cases()
        if args.job:
            rows = [find(rows, args.job, h) for h in ([args.height] if args.height else ["30m", "100m"])]
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"第五章历史数值曲线，底面最大挠度。复核表 {ARCHIVE.name}，本次仅读归档。")
    if args.job:
        for row in rows:
            print(explain(row))
    else:
        print("全批含 B0477", summary(rows))
        print("排除启发案例 B0477", summary([r for r in rows if r["基础设计"] != "B0477"]))


if __name__ == "__main__":
    main()
