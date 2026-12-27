"""从归档复做夹心墙板科研协同案例。缺外盘时仍可核查本地结果。"""
import argparse
import csv
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

import capability
import claims
import evidence
import ledger
import opening
import protocol
import research
import transfer

HERE = transfer.TRIAL.parent / "协同原型"
PLAN = opening.ROOT / "01_大纲与结构/夹心墙板科研智能体"


def fields(row, *keys):
    return {k: row[k] for k in keys}


def architecture():
    def read(path, key):
        with path.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        result = {r[key]: r for r in rows}
        if len(result) != len(rows):
            raise ValueError(f"{path.name} 编号重复")
        return result

    actual = read(HERE / "任务实证.csv", "任务")
    tasks = read(PLAN / "第5版实施任务表.csv", "任务")
    links = read(PLAN / "第5版关系核对表.csv", "连线编号")
    if actual.keys() != tasks.keys() or len(tasks) != 60:
        raise ValueError("任务实证与原计划不符")
    for key, item in actual.items():
        if not (opening.ROOT / item["依据"]).is_file() or not item["边界"] or not item["复核位置"]:
            raise ValueError(f"{key} 缺少复核定位或适用边界")
        src = opening.ROOT / item["依据"]
        if src.name.startswith("test_") and "def " + item["复核位置"] + "(" not in src.read_text(encoding="utf-8"):
            raise ValueError(f"{key} 测试位置已变动")
        if item["关联原图"] != tasks[key]["关联原图"]:
            raise ValueError(f"{key} 对应关系已变动")
    graphs = (PLAN / "09-四张原始架构图.md").read_text(encoding="utf-8").split("```mermaid")[1:]
    nodes, lines, double = set(), {}, 0
    for n, graph in enumerate(graphs, 1):
        edges = re.findall(r"^\s*(\w+)\s+(<*-->)(?:\|([^|]+)\|)?\s*(\w+)",
                           re.sub(r"\[.*?\]|\{.*?\}", "", graph.split("```")[0]), re.M)
        for i, (a, op, label, b) in enumerate(edges, 1):
            nodes.update([(n, a), (n, b)])
            double += op == "<-->"
            key = f"图{n}-{i:02d}"
            relation = links[key]
            arrow = "↔" if op == "<-->" else "→"
            branch = f"（{label}）" if label else ""
            if a + arrow + b + branch != relation["关系"]:
                raise ValueError(f"{key} 与原图方向不符")
            if op == "<-->" and relation["反向回传"] in ("", "—"):
                raise ValueError(f"{key} 缺反向回传")
            ref = relation["集成检查"]
            lines[key] = ref
            if key not in tasks[ref]["关联原图"].split():
                raise ValueError(f"{ref} 与 {key} 对应不全")
    if lines.keys() != links.keys() or (len(nodes), len(lines), double) != (52, 70, 8):
        raise ValueError("原图与对照表不符")
    return {"节点": len(nodes), "连线": len(lines), "其中双向": double, "任务": len(actual),
            "关联检查": sorted(set(lines.values()))}


def local():
    r = evidence.report(supplement="核对同工况同步记录", prediction="B")
    values = {k: v["数值"] for k, v in r["主张"].items()}
    draft = json.loads(json.dumps(r["主张"]))
    draft["首达差"]["数值"] *= -1
    draft["B首达"]["依据"]["等级"] = "实测"
    _, source = evidence.load_record()
    index = [row for row in source if row[0] != 1.05]
    cases = evidence.batch(HERE / "新通道.json")
    moves = protocol.evaluate(protocol.example())
    events = ledger.example()
    learn = capability.evaluate(capability.example())
    cycle = research.entrance()
    path = "".join(s["环节"] for s in cycle)
    if not (path.startswith("ABCDEFG") and "GJFG" in path and "GIKLMN" in path and path.endswith("HO")):
        raise ValueError("入口回放顺序不符，核对补证、复验与方法继承")
    for i, stage in enumerate(cycle):
        if stage["环节"] in ("I", "H"):
            ref = stage.get("依据序号", 0)
            if not 0 < ref <= i or ref != path.rfind("G", 0, i) + 1:
                raise ValueError("推断或纠错未引用本轮取证")
    stages = sorted(set(path))
    # 仅为比对封存回执沿用旧字段名，其值只核对记录顺序。
    matrix = []
    for p in ("A", "B"):
        for g in ("首达顺序", "实物起裂"):
            row = evidence.report(prediction=p, goal=g)
            matrix.append({**fields(row, "原预测", "原目标"), "预测复核": row["记录预测复核"],
                           "交付达到": row["交付达到"]})
    return {
        "结构对照": architecture(), "科研分支": stages,
        "归档复算": {**fields(r, "原问", "单个终点", "补问", "依据", "判据", "终点对照", "实物"),
                  "读数": values, "模型内推论": cycle[-1]["内容"]},
        "删改副本": {"索引与原件": evidence.index_check(source, index),
                   "核稿": evidence.review(r["主张"], draft)},
        "预测与交付演练": matrix,
        "保护层共同区": {str(d): [s["内容"] for s in research.region(slip=d)[-2:]] for d in (.6, 1.86)},
        "第五章归档对照": claims.summary(claims.read_cases()),
        "五类限制演练": [fields(m, "经手人", "建议测法", "接手缺口", "剩余额度") for m in moves["历次核对"]],
        "晚到异议演练": [fields(ledger.replay(events, t), "截至", "仍有依据", "待更正成果",
                              "已发生待补救", "当时有效决定") for t in (4, 6, 7)],
        "方法演练": {"评价": fields(learn["固定母集"], "分母", "漏选", "原法全量正确率", "原法入选正确率"),
                   "方法": fields(learn["方法"], "条件", "判定", "域内复验", "域外复验"),
                   "下一题": learn["下一题"]},
        "合成复核": {k: ({"顺序": v["顺序"], "读数": {p: q["数值"] for p, q in v["主张"].items()}}
                     if "顺序" in v else fields(v, "配对退回", "B")) for k, v in cases.items()}}


def drive():
    import check
    import handoff
    from review import FAST, FEWER, Review
    result = []
    task = check.inputs()["B0463-30m"]
    with TemporaryDirectory() as temp:
        for execute, goal in [(True, FAST), (False, FEWER), (True, FEWER)]:
            if execute:
                journal = check.Journal(Path(temp), check.identity(task, 2))
                check.run(Review(task, 2), goal, journal, once=True)
            row = handoff.inspect_session(Path(temp), goal, expected_budget=2)
            if row["故障"]:
                raise ValueError(row["故障"])
            result.append(fields(row, "历史已付", "目标判断", "本次核实", "可见候选"))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--外盘", action="store_true", help="另读已有 F 盘曲线，只在临时目录复做两次查验")
    parser.add_argument("--核验", action="store_true", help="对照本版已存结果")
    args = parser.parse_args()
    try:
        for name, run in [("本地复算", local)] + ([("外盘复算", drive)] if args.外盘 else []):
            value = run()
            if args.核验:
                if value != json.loads((HERE / (name + ".json")).read_bytes()):
                    raise ValueError(f"{name}有差异，分别保存两次结果并回查来源")
                print(name, "与候选记录相符")
            else:
                print(json.dumps({name: value}, ensure_ascii=False, indent=2, allow_nan=False))
    except (ValueError, OSError, KeyError, TypeError) as exc:
        parser.error(str(exc))
