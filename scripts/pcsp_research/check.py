"""项目内只读曲线复核。默认只给可见候选和建议，--next 揭示一案，--auto 按规则走到停止。"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
from dataclasses import asdict
from functools import lru_cache
from pathlib import Path

from response import Case, Curve
from review import FAST, FEWER, Option, Review, Task

from pcsp_paths import require_project

ROOT = require_project()
STUDY = ROOT / "03_研究记录"
SOURCE = STUDY / "第五章-三组同条件对照"
SESSIONS = STUDY / "夹心墙板科研智能体实测" / "接续"
INDEX = SESSIONS / "技能内置计算" / "曲线来源.json"


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def inputs():
    groups = {}
    for row in read(SOURCE / "任务输入.csv"):
        case = Case(*(float(row[name]) for name in ("使用荷载kN", "承载需求kN", "挠度限值mm")))
        name = row["任务"]
        seen, options = groups.setdefault(name, (case, []))
        if case != seen:
            raise ValueError(f"{name} 各候选需求不一致")
        options.append(Option(row["候选"], int(row["件数"]), float(row["最大利用率的中位数"])))
    return {k: Task(k, case, tuple(options)) for k, (case, options) in groups.items()}


@lru_cache(maxsize=1)
def roster():
    # 只读数据清单，不执行资料目录中的脚本。
    paths = json.loads(INDEX.read_bytes())
    data = Path(paths["数据集"])
    review = Path(paths["复核目录"])
    boards = {}
    for m in json.loads((data / "fe_proposal/manifest.json").read_bytes()):
        panel, job = m["base_design_id"], m["proposed_job_id"]
        case = json.loads((data / "cases" / m["case_id"] / "case.json").read_bytes())
        if m["product_condition_id"] != case["product_condition_id"]:
            raise ValueError(f"{panel} 产品条件不符")
        candidates = boards.setdefault(panel, {})
        if panel != "B0464":
            candidates[case["original_reference_candidate_id"]] = Path(m["source_reference_curve"])
        candidates[m["candidate_id"]] = (Path(paths["补算曲线"]) if job.startswith("V02-")
                                           else review / (job + ".curve.csv"))
    return boards


def evaluate(task, code):
    board = task.name.split("-")[0]
    path = roster()[board][code]
    job = "V02-B0201-p-LS5" if path.name == "curve.csv" else path.name.removesuffix(".curve.csv")
    return Curve.load(path, board, job).evaluate(task.case)


def products():
    """只复核已登记的两条 72 件历史曲线，产品参数来自与原输入逐项核过的登记表。"""
    rows = read(STUDY / "第五章-使用荷载挠度复核" / "B0477三方案曲线核对.csv")
    known = json.loads(INDEX.read_bytes())["产品"]
    index = {r["作业"]: r for r in known}
    if len(known) != 2 or set(index) != {"V01-B0477-p", "B0477-L2-regular-p"}:
        raise ValueError("B0477 两产品来源登记不完整")
    tasks = inputs()
    cases = {"hfut_C_" + h: tasks["B0477-" + h].case for h in ("30m", "100m")}
    curves, mapping = {}, {}
    scenarios = {scene: {} for scene in cases}
    for row in rows:
        if int(row["件数"]) != 72:
            continue
        job, scene = row["作业"], row["场景"]
        if job not in index or scene not in cases or job in scenarios[scene]:
            raise ValueError("B0477 产品或场景不符，或记录重复")
        case = cases[scene]
        demand = (case.service_kn, case.design_kn, case.limit_mm)
        if not all(math.isclose(float(row[key]), v, rel_tol=1e-12) for key, v in
                   zip(("使用荷载kN", "荷载需求kN", "挠度限值mm"), demand)):
            raise ValueError(f"{scene} 与历史任务荷载或限值不一致")
        ref = index[job]
        keys = ("剪切初始刚度N每mm", "剪切平台力N")
        k, p = (float(ref[key]) for key in keys)
        if (k, p) != tuple(float(row[key]) for key in keys):
            raise ValueError(f"{job} 刚度或平台力与已核输入不符，请复核两档产品归属")
        pair = row["输入文件"], row["曲线"]
        if mapping.setdefault(job, pair) != pair:
            raise ValueError(f"{job} 两档来源不一致")
        if job not in curves:
            digest = hashlib.sha256(Path(row["输入文件"]).read_bytes()).hexdigest()
            curve = Curve.load(row["曲线"], "B0477", job)
            if (digest, curve.digest) != (ref["输入摘要"], ref["曲线摘要"]):
                raise ValueError(f"{job} 输入或曲线已变更，请找回原批次或重新核读")
            curves[job] = curve
        scenarios[scene][job] = dict(初始刚度N每mm=k, 平台力N=p, 输入摘要=ref["输入摘要"],
                                     **curves[job].evaluate(case))
    report = {}
    for scene, results in scenarios.items():
        if set(results) != set(index):
            raise ValueError(f"{scene} 产品映射不完整")
        states = {v["判定"] for v in results.values()}
        common = next(iter(states)) if len(states) == 1 else "需确认当前使用的产品"
        report[scene] = dict(条件=asdict(cases[scene]), 产品未指定时=common, 逐案=results)
    return report


def identity(task, budget):
    sources = [Path(__file__), Path(__file__).with_name("review.py"),
               Path(__file__).with_name("response.py"), INDEX]
    # Git 在 Windows 下可能以 CRLF 导出同一 Python 源文件。只对程序规整换行，曲线仍按原字节核对。
    hashes = {p.name: hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
              for p in sources}
    return dict(版本=1, 任务=task.name, 条件=asdict(task.case), 可见候选=[asdict(o) for o in task.rank(FAST)],
                预算=budget, 程序=hashes)


class Journal:
    """以排他新建的连续编号文件记录每次请求和返回。单机、单写者。"""

    def __init__(self, folder, header):
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        self.events = []
        for file in sorted(folder.glob("*.json")):
            if file.name != self.next_name:
                raise ValueError(f"事件不连续，先核对 {file}")
            self.events.append(json.loads(file.read_text(encoding="utf8")))
        if not self.events:
            self.append(header)
        elif self.events[0] != header:
            raise ValueError("原任务、条件、查验预算或程序版本变化，请保留历史并另开接续记录")

    @property
    def next_name(self):
        return f"{len(self.events):05d}.json"

    def append(self, event):
        data = json.dumps(event, ensure_ascii=False, indent=2, allow_nan=False)
        with (self.folder / self.next_name).open("x", encoding="utf8", newline="\n") as f:
            f.write(data + "\n")
        self.events.append(event)

    def restore(self, review):
        for event in self.events[1:]:
            code = event["候选"]
            if "理由" in event:
                review.request(code, event["理由"])
            else:
                fresh = evaluate(review.task, code)
                if fresh != event["回执"]:
                    raise ValueError(f"{code} 来源或结果变化，保留旧判断并重新核查")
                review.receive(code, fresh)


def run(review, goal, journal=None, *, auto=False, once=False, pick=None, reason=None):
    if journal:
        journal.restore(review)
    while auto or once or pick:
        if review.pending:
            code, _ = review.pending
            if pick and pick != code:
                raise ValueError("存在尚未对账的查验，先用 --next 恢复")
        else:
            code = pick or review.decide(goal)["下次查验"]
            if not code:
                break
            why = reason if pick else ("利用率优先" if goal == FAST else "初筛可行案优先减量")
            if not why:
                raise ValueError("指定候选需附 --reason 说明依据")
            if review.request(code, why) is not None:
                break
            if journal:
                journal.append(dict(目标=goal, 候选=code, 理由=why))
        result = evaluate(review.task, code)
        if journal:
            journal.append(dict(候选=code, 回执=result))
        review.receive(code, result)
        if not auto:
            break
    report = review.decide(goal)
    report["可见候选"] = [asdict(o) for o in review.task.options]
    report["已查依据"] = review.records
    return report


def main():
    tasks = inputs()
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("task", choices=sorted(tasks) + ["B0477-72"])
    ap.add_argument("--goal", choices=[FAST, FEWER])
    ap.add_argument("--budget", type=int, default=2)
    ap.add_argument("--session", help="在项目实测目录内保存或接续同一工况，省略则只在内存中运行")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--next", action="store_true")
    group.add_argument("--auto", action="store_true")
    group.add_argument("--pick", help="指定当前任务中的候选编号")
    ap.add_argument("--reason")
    ap.add_argument("--independent", action="store_true",
                    help="不显示固定规则的首选、后续动作及联合判定；只允许指定候选逐案查验")
    args = ap.parse_args()
    try:
        if args.task == "B0477-72":
            if args.goal or args.next or args.pick or args.auto or args.session or args.reason or args.budget != 2 or args.independent:
                ap.error("两产品核对直接运行 B0477-72，无需查验参数")
            print(json.dumps(products(), ensure_ascii=False, indent=2, allow_nan=False))
            return
        if not args.goal:
            ap.error("请指定 --goal 快速 或 --goal 减量")
        if args.independent and (args.next or args.auto):
            ap.error("自主查验仅接受 --pick 与 --reason，不运行自动排序")
        if bool(args.pick) != bool(args.reason and args.reason.strip()):
            ap.error("指定候选时 --pick 和 --reason 应同时提供")
        review = Review(tasks[args.task], args.budget)
        journal = None
        if args.session:
            if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", args.session):
                raise ValueError("接续名请用英数字、下划线和短横线，首字符为英数字")
            folder = SESSIONS / args.session
            if not folder.resolve().is_relative_to(SESSIONS.resolve()):
                raise ValueError("接续目录不能指向外部")
            journal = Journal(folder, identity(review.task, args.budget))
        report = run(review, args.goal, journal, auto=args.auto, once=args.next,
                     pick=args.pick, reason=args.reason)
        if args.independent:
            report = {k: report[k] for k in ("任务", "目标", "条件", "可见候选", "剩余次数")}
            fields = ("作业", "全程完成", "首达帧", "首达挠度mm", "已观测最高荷载kN", "末帧荷载kN")
            report["已见读数"] = {k: {f: v[f] for f in fields} for k, v in review.records.items()}
            report["待对账"] = review.pending
        print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    except (KeyError, ValueError, OSError) as exc:
        ap.error(str(exc))


if __name__ == "__main__":
    main()
