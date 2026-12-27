"""只读接手第五章顺序会话。按原回执核账，只重读已付候选的曲线。"""
from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path

import check
from response import Case
from review import FAST, FEWER, Option, Review, Task


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"记录中重复出现 {key}")
        result[key] = value
    return result


def _canonical(value):
    # 普通字典相等会把布尔值当成 0 或 1。按 JSON 类型比较回执和原件。
    return json.dumps(value, sort_keys=True, allow_nan=False)


def _read(path):
    try:
        data = json.loads(path.read_text(encoding="utf8"), object_pairs_hook=_unique)
        if not isinstance(data, dict):
            raise ValueError("记录须为一个对象")
        _canonical(data)
    except ValueError as exc:
        raise ValueError(f"{path.name} {exc}") from exc
    return data


def _ledger(folder, report):
    # check.Journal 对空目录会自动初始化，接手者只读已有文件。
    header = _read(folder / "00000.json")
    if not isinstance(header["程序"], dict):
        raise ValueError("缺少程序版本对照")
    options = tuple(Option(**row) for row in header["可见候选"])
    task = Task(header["任务"], Case(**header["条件"]), options)
    review = Review(task, header["预算"])
    report.update(任务=task.name, 条件=header["条件"], 可见候选=header["可见候选"],
                  原预算=review.budget)
    files = sorted(p for p in folder.iterdir() if p.suffix.lower() == ".json"
                   and p.name not in {"00000.json", "接续记录.json"})
    for n, path in enumerate(files, 1):
        if path.name != f"{n:05d}.json":
            raise ValueError(f"应为 {n:05d}.json，实际为 {path.name}")
        event = _read(path)
        code = event["候选"]
        if set(event) == {"目标", "候选", "理由"}:
            if event["目标"] not in (FAST, FEWER) or not isinstance(event["理由"], str):
                raise ValueError(f"{path.name} 目标或理由有误")
            if review.request(code, event["理由"]) is not None:
                raise ValueError(f"{path.name} 重复请求已付候选")
            report["待回执"] = dict(请求=path.name, **event)
            report["末次目标"] = event["目标"]
        elif set(event) == {"候选", "回执"} and review.pending:
            row = event["回执"]
            fields = {"作业", "来源摘要", "全程完成", "首达帧", "首达挠度mm",
                      "已观测最高荷载kN", "荷载满足", "挠度满足", "判定"}
            if not isinstance(row, dict) or not fields <= row.keys():
                raise ValueError(f"{path.name} 回执字段不全")
            if not row["作业"] or not re.fullmatch(r"[0-9a-f]{64}", row["来源摘要"]):
                raise ValueError(f"{path.name} 回执缺少作业或有效的来源摘要")
            review.receive(code, row)
            report["历史已付"].append(dict(**report["待回执"], 回执=path.name,
                                          作业=row["作业"], 来源摘要=row["来源摘要"]))
            report["待回执"] = None
        else:
            raise ValueError(f"{path.name} 事件不明、重复或没有在先请求")
    report["账面剩余次数"] = review.left
    return header, review


def _differences(header, current):
    fields = set(header) | set(current)
    changes = [k for k in sorted(fields - {"程序"})
               if k not in header or k not in current or _canonical(header[k]) != _canonical(current[k])]
    old, new = header["程序"], current["程序"]
    changes.extend(name for name in sorted(set(old) | set(new))
                   if name not in old or name not in new or old[name] != new[name])
    return changes


_READ_ERRORS = (OSError, ValueError, TypeError, KeyError, OverflowError, csv.Error, AssertionError, AttributeError)


def _recheck(review, report):
    if not review.records:
        return
    check.roster.cache_clear()  # 同一进程第二次接手时，外盘和候选映射可能已变。
    paths = check.roster()[review.task.name.split("-")[0]]
    for code, archived in review.records.items():
        try:
            fresh = check.evaluate(review.task, code)
            if fresh["来源摘要"] != archived["来源摘要"]:
                raise ValueError("曲线摘要不符，请找回原批次曲线")
            if _canonical(fresh) != _canonical(archived):
                raise ValueError("曲线摘要相同，复算结果与回执不符，请复核原回执")
            report["本次核实"][code] = dict(曲线=str(paths[code]), **fresh)
        except _READ_ERRORS as exc:
            report["故障"].append(f"{code} 无法复查，{type(exc).__name__} {exc}")


def inspect_session(folder, goal=None, *, expected_budget=None):
    """只在原任务、原程序和全部已付回执相符时给出目标判断。切换目标只预览。"""
    report = dict(状态="暂停", 历史已付=[], 待回执=None, 账面剩余次数=None,
                  对照授权次数=expected_budget, 新增查验次数=0, 末次目标=None,
                  查看目标=goal, 本次核实={}, 目标判断=None, 故障=[], 待办=[])
    todo, faults = report["待办"], report["故障"]
    try:
        header, review = _ledger(Path(folder), report)
    except _READ_ERRORS as exc:
        faults.append(f"会话记录异常，{type(exc).__name__} {exc}")
        todo.append("核对原始连续编号、请求与回执。已列出的仅为完整前段，暂不结算。")
        return report

    report["查看目标"] = report["末次目标"] if goal is None else goal
    report["额度依据"] = ("仅按任务头和已付回执核账，未独立对照授权" if expected_budget is None
                         else "将任务头与提供的授权次数对照，仍按原回执核账")
    if report["待回执"]:
        todo.append("先核对在途请求是否执行。已执行则找回原回执，未执行可撤回，勿重复查验。")
    if expected_budget is not None and (type(expected_budget) is not int or expected_budget != review.budget):
        faults.append("原预算与提供的授权次数不一致")
        todo.append("核对原授权和已付记录。保留已付次数，暂停新增查验。")

    try:
        current = check.inputs()[review.task.name]
        changes = _differences(header, check.identity(current, review.budget))
    except _READ_ERRORS as exc:
        faults.append(f"原任务无法比对，{type(exc).__name__} {exc}")
        todo.append("找回对应批次的任务输入和程序。")
        return report
    if changes:
        report["状态"] = "仅回顾"
        faults.append("与当前任务或程序不符，" + "、".join(changes))
        todo.append("保留旧记录，找回原任务及程序复核。若另立任务，先核定原支出和可用额度。")
        return report
    if (Path(folder) / "接续记录.json").exists():
        faults.append("附带的接续记录会被原执行入口误作编号事件")
        todo.append("保留原目录，仅将连续编号文件复制到独立目录再复核。")
        return report
    if any("末帧荷载kN" not in row for row in review.records.values()):
        faults.append("当前版本回执缺少末帧荷载")
        todo.append("还原对应版本的完整回执，核实后重试。")
        return report

    try:
        _recheck(review, report)
    except _READ_ERRORS as exc:
        faults.append(f"候选来源映射无法复查，{type(exc).__name__} {exc}")
    if len(report["本次核实"]) < len(review.records):
        todo.append("按故障核对外盘权限、原映射、曲线和回执，再对原目录复查。未重核的回执仍计入已付。")
    if faults:
        return report
    if report["待回执"]:
        report["状态"] = "待回执"
        return report

    report["状态"] = "已核账"
    if report["查看目标"] is None:
        todo.append("只有任务记录，指定 --goal 快速 或 --goal 减量 可查看下一步。")
        return report
    decision = review.decide(report["查看目标"])
    report["目标判断"] = decision
    if decision["下次查验"]:
        todo.append("本次只预览下一案。按研究者授权核实余额后再执行，切换目标不增加额度。")
    elif decision["后续"] == "证据不足":
        todo.append("现有回执不足以判定，保留未决。补算或试验另行决定。")
    elif decision["后续"] == "预算到限":
        todo.append("额度已用尽，保留待查候选，未追加额度。")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="已有会话目录")
    parser.add_argument("--goal", choices=[FAST, FEWER], help="预览目标，默认沿用末次请求")
    parser.add_argument("--expected-budget", type=int, help="从原授权独立取得的次数，仅用于对照")
    args = parser.parse_args()
    report = inspect_session(args.folder, args.goal, expected_budget=args.expected_budget)
    print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    return 1 if report["故障"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
