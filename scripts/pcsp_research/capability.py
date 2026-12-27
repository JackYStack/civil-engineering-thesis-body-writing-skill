"""只读复核双通道首达方法，分开返回取数依据与可运行工具。无参演练，有参读取 JSON。

example() 给出完整输入。各记录沿用 transfer 的共用单位、同步坐标与阈值约定，
增列来源、试件族、基础设计和 A/B 测点。入选仅描述历史筛选，禁止用于划域。
复验按来源分离，只能验证本地程序行为，无法证明材料在答题前未揭示。
"""
import argparse
import hashlib
import json
from math import isfinite
from pathlib import Path

import opening
from pcsp_paths import permissions
from research_methods import digest

RECORDS = Path("03_研究记录/夹心墙板科研智能体实测")
ARCHIVE = opening.ROOT / RECORDS / "接续/研究循环" if opening.ROOT else None
ORIGIN = ("来源", "试件族", "基础设计")
GUARDED, RAW, END = "核对首帧", "首帧照计", "终点排序"
SCOPE = "同单位、共用正阈值、完整同步且坐标严格递增，首帧两通道均低于阈值。只比较记录帧。"


def example() -> dict:
    def case(code, group, frames):
        return dict(id=code, context="合成双通道开口", unit="μm", axis="滑移 mm",
                    limit=5, frames=frames, 来源=group, 试件族=group, 基础设计=group,
                    测点=[group + "左", group + "右"])

    return dict(
        原法=RAW, 修订法=GUARDED, 入选=["甲", "乙", "丙"], 存疑测点=[], 撤回=[],
        母集=[case("甲", "开发", [[0, 0, 0], [1, 5, 4], [2, 6, 8]]),
              case("乙", "开发", [[0, 0, 0], [1, 2, 6], [2, 5, 7]]),
              case("丙", "开发", [[0, 0, 0], [1, 5, 5]]),
              case("丁", "开发", [[0, 5, 0], [1, 6, 8]])],
        复验=[case("戊", "复验内", [[0, 1, 2], [2, 5, 3], [4, 4, 7]]),
              case("己", "复验外", [[0, 2, 6], [3, 7, 8]])],
        下一题=case("庚", "另题", [[0, 1, 0], [3, 3, 5], [4, 6, 7]]))


def _names(values, label):
    if not isinstance(values, list) or not all(isinstance(x, str) and x.strip() == x and x for x in values):
        raise ValueError(f"{label}应为非空名称组成的列表")
    if len(set(values)) != len(values):
        raise ValueError(f"{label}有重复项")
    return set(values)


def _check(row, suspect):
    """先核输入。初帧超限是需要测试的边界，缺测或错序不能充当域外成功例。"""
    if not isinstance(row, dict) or any(not isinstance(row.get(k), str) or not row[k].strip()
                                       for k in ("id", "context", "unit", "axis", *ORIGIN)):
        raise ValueError("每题须给出唯一编号、条件、单位、坐标、来源、试件族和基础设计")
    if set(row) - {"id", "context", "unit", "axis", "frames", "limit", "测点", *ORIGIN}:
        raise ValueError("各题仅接收原始记录与测量条件，不接受外填答案或例外")
    points = _names(row.get("测点"), "两处测点")
    if len(points) != 2:
        raise ValueError("A、B 须对应两处不同的测点")
    if points & suspect:
        return "各方法共用存疑测点，另取独立观测并核对通道映射"

    def number(x):
        return type(x) in (int, float) and isfinite(x)

    frames = row.get("frames")
    if not number(row.get("limit")) or row["limit"] <= 0:
        return "补正共同阈值"
    if not isinstance(frames, list) or not frames or any(
            not isinstance(f, list) or len(f) != 3 or not all(map(number, f)) for f in frames):
        return "补齐同步记录和两处读数"
    if any(b[0] <= a[0] for a, b in zip(frames, frames[1:])):
        return "回查原始坐标及同步关系"
    return None


def _inclusive(frames, limit):
    """旧对照逐帧推进，错误地允许从一处已达限的初始状态推断先后。"""
    times = [None, None]
    for x, u, v in frames:
        for i, value in enumerate((u, v)):
            if value >= limit and times[i] is None:
                times[i] = x
    a, b = times
    return [a, b, "未齐" if None in times else "同帧" if a == b else "B" if b < a else "A"]


def _readings(row, run):
    """参考值独立逐列核读。执行端须同时给对坐标与先后，首帧越界须拒判。"""
    frames, limit = row["frames"], row["limit"]
    inside = max(frames[0][1:]) < limit
    a, b = (next((x[0] for x in frames if x[i] >= limit), None) for i in (1, 2))
    ref = [a, b, "未齐" if None in (a, b) else "A" if a < b else "B" if b < a else "同帧"]
    u, v = frames[-1][1:]
    outputs = {RAW: _inclusive(frames, limit), END: "A" if u > v else "B" if v > u else "同帧", GUARDED: None}
    if run:
        try:
            outputs[GUARDED] = list(run(frames, limit))
        except ValueError as exc:
            outputs[GUARDED] = "拒判" if not inside and "首帧" in str(exc) else "异常拒判"
    return dict(域="内" if inside else "外", 帧数=len(frames), 参照=ref if inside else "拒判", 结果=outputs)


def _correct(item, method):
    if item["结果"][method] is None:
        return None
    ref = item["参照"]
    # 终点法只声称方向。其余方法还须核对两个坐标。
    if method == END and isinstance(ref, list):
        ref = ref[2]
    return item["结果"][method] == ref


def _compare(items, selected, old, new, missing):
    ids = list(items) + list(missing)
    right = {m: {i for i, v in items.items() if _correct(v, m)} for m in (RAW, END, GUARDED)}
    comparable = {i for i, v in items.items() if None not in (v["结果"][old], v["结果"][new])}
    kept, fixed = right[old] & comparable, right[new] & comparable
    omitted = [i for i in ids if i not in selected]
    counts = {m: len(good) if any(v["结果"][m] is not None for v in items.values()) else None
              for m, good in right.items()}
    frames = {RAW: sum(v["帧数"] for v in items.values()), END: len(items),
              GUARDED: sum(v["帧数"] if v["域"] == "内" else 1 for v in items.values())
              if counts[GUARDED] is not None else None}
    return dict(分母=len(ids), 入选数=len(selected), 漏选=omitted, 待核=missing,
                原法全量正确率=counts[old] / len(ids) if counts[old] is not None and not missing else None,
                原法入选正确率=len(right[old] & selected) / len(selected)
                if selected and counts[old] is not None and not selected.intersection(missing) else None,
                各法正确数=counts, 各法核读帧数=frames,
                纠正=sorted(fixed - kept), 误改=sorted(kept - fixed), 正确保留=sorted(kept & fixed),
                误拒=[i for i, v in items.items() if v["域"] == "内" and v["结果"][new] == "异常拒判"],
                改进可归因于修订=bool(fixed > kept and not omitted and len(comparable) == len(ids)),
                逐题=items)


def _verdict(items, old, incomplete):
    """域内反例优先。缺少有效起点的正例时不能仅凭拒判认可方法。"""
    inside = [v for v in items if v["域"] == "内"]
    if any(_correct(v, old) is False for v in inside):
        return "失效"
    if not inside or incomplete or any(_correct(v, old) is None for v in items):
        return "缺证"
    return "部分有效" if any(not _correct(v, old) for v in items) else "有效"


def _method(items, retests, old, new, missing, gaps):
    initial = _verdict(items.values(), old, missing)
    def recheck(side):
        checked = {k: v for k, v in retests.items() if v["域"] == side}
        failed = [k for k, v in checked.items() if _correct(v, new) is False]
        done = checked and all(_correct(v, new) for v in checked.values())
        return dict(逐题=checked, 失败=failed, 状态="失败" if failed else "通过" if done else "缺证")

    inner, outer = recheck("内"), recheck("外")
    untested = [name for name, group in (("域内", inner), ("域外", outer)) if group["状态"] == "缺证"]
    result = _verdict([*items.values(), *retests.values()], old, initial == "缺证" or gaps or untested)
    ok = (result in ("有效", "部分有效") and new == GUARDED
          and all(_correct(x, new) for x in items.values())
          and inner["状态"] == outer["状态"] == "通过")
    return dict(原法=old, 母集初判=initial, 判定=result, 修订法=new, 条件=SCOPE, 域内复验=inner, 域外复验=outer,
                待核={**missing, **gaps}, 待补复验=untested, 演练可调用=ok, 后续="仅在限定域内试用" if ok else
                "重建关系，重新取证" if result == "失效" else "停用，核查反例并另取域内、域外材料")


def _knowledge(withdrawn):
    # 旧事实不依赖取数工具，按原始列和此前留存的来源摘要单独复核。
    info = dict(可用=False, 来源=opening.SOURCE.name, 重获="恢复原批次历程，逐列核对首达坐标与终点大小")
    if "知识" in withdrawn:
        return dict(info, 原因="支持解释的来源已撤回，旧引用待复核")
    try:
        receipt = json.loads((ARCHIVE / "复用依据.json").read_bytes())
        digest = hashlib.sha256(opening.SOURCE.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        if digest != receipt["来源摘要"][opening.SOURCE.name]:
            raise ValueError("旧例来源已变")
        opposite = []
        for (far, k, step), rows in opening.histories(opening.SOURCE).items():
            a, b = opening.events(rows)[:2]
            if a < b and rows[-1]["edgeUm"] > rows[-1]["wallUm"]:
                opposite.append(dict(另三侧边距mm=far, 每道弹簧刚度N每mm=k, 步长mm=step,
                                     孔壁首达滑移mm=a, 外缘首达滑移mm=b,
                                     终点孔壁开口μm=rows[-1]["wallUm"], 终点外缘开口μm=rows[-1]["edgeUm"]))
        if not opposite:
            raise ValueError("未复现终点反例")
        info.update(可用=True, 反例工况=opposite, 依据="53° 受拉斜杆预设裂面有限元历程",
                    初始软化阈值μm=opening.START, 关系="终点大小不能反推首达顺序，须逐列查首个达限坐标。")
    except (OSError, TypeError, KeyError, ValueError) as exc:
        info["原因"] = str(exc)
    return info


def _tool(withdrawn):
    info = dict(工具="first_pair.first_pair", 重获="可按共用阈值逐列重建。恢复封存程序及迁移材料，再核首次预测与反例")
    if "工具" in withdrawn:
        return None, dict(info, 原因="工具已撤去")
    try:
        import transfer
        receipt = json.loads((ARCHIVE / "复用依据.json").read_bytes())
        for file in (transfer.RULE, *(ARCHIVE / name for name in
                     ("迁移前约定.md", "迁移输入.json", "首次预测.json", "迁移答案.json"))):
            if transfer.digest(file) != receipt["来源摘要"][file.name]:
                raise ValueError(f"{file.name} 与封存依据不符")
        info["已揭示合成回归"] = transfer.verify(ARCHIVE)
        return transfer.first_pair.first_pair, info
    except (ImportError, OSError, TypeError, KeyError, ValueError) as exc:
        return None, dict(info, 原因=str(exc))


def _next(row, problem, method, know, run):
    task = dict(编号=row["id"], 来源=row["来源"], 测点=row["测点"], 坐标=row["axis"], 单位=row["unit"])
    if problem:
        return dict(task, 行动=problem)
    task["阈值"] = row["limit"]
    if max(row["frames"][0][1:]) >= row["limit"]:
        return dict(task, 行动="拒判，补两处均未达限的同步起点")
    if not run or not method["演练可调用"]:
        return dict(task, 行动="按两列人工核读首达坐标，保留原始记录" if know["可用"] else "暂存原记录，重获依据或恢复工具")
    pair = _readings(row, run)
    if not _correct(pair, GUARDED):
        method.update(演练可调用=False, 后续="本题与逐列核读不符，停用并保留反例")
        return dict(task, 行动=method["后续"], 复核=pair)
    a, b, order = pair["结果"][GUARDED]
    task.update(首达坐标=[a, b])
    if not know["可用"]:
        return dict(task, 行动="仅报告计算读数，暂停解释")
    actions = {"未齐": "延长观测，暂不判先后", "同帧": "提高采样频率，暂不判先后"}
    return dict(task, 记录顺序=order, 行动=actions.get(order, "按本题首达坐标报告记录顺序，破坏原因另取证"))


def evaluate(data: dict) -> dict:
    opening.require_project()
    fields = {"原法", "修订法", "母集", "入选", "复验", "下一题", "存疑测点", "撤回"}
    if not isinstance(data, dict) or set(data) - fields:
        raise ValueError("只接受记录和预设方法，不接受外填划域或判定")
    old, new = data.get("原法", RAW), data.get("修订法", GUARDED)
    if not all(m in (RAW, END, GUARDED) for m in (old, new)):
        raise ValueError("方法须为首帧照计、终点排序或核对首帧")
    withdrawn = _names(data.get("撤回", []), "撤回")
    suspect = _names(data.get("存疑测点", []), "存疑测点")
    if withdrawn - {"知识", "工具"}:
        raise ValueError("只可撤回知识或工具")
    base, trial, follow = data["母集"], data["复验"], data["下一题"]
    if not isinstance(base, list) or not isinstance(trial, list):
        raise ValueError("母集和复验须为记录列表")
    rows = base + trial + [follow]
    problems = [_check(row, suspect) for row in rows]
    _names([r["id"] for r in rows], "题号")
    ids = {r["id"] for r in base}
    selected = _names(data.get("入选", list(ids)), "入选")
    if not selected <= ids:
        raise ValueError("入选对象须来自同一母集")
    decision = permissions("新记录")
    withdrawn.update(p for p in ("知识", "工具") if not decision[p]["可用"])
    know = _knowledge(withdrawn)
    run, tool = _tool(withdrawn)
    seen = json.loads((ARCHIVE / "迁移输入.json").read_bytes()) if run else []
    items, retests, missing, gaps = {}, {}, {}, {}
    for j, (row, issue) in enumerate(zip(base + trial, problems)):
        key = row["id"]
        if key not in ids:
            if any(row[k].strip() == other[k].strip() for other in rows[:j] for k in ORIGIN):
                issue = "来源、试件族或基础设计重叠，另取复验材料"
            if any(row.get("frames") == other.get("frames") for other in rows[:j] + seen):
                issue = "复验记录重复，不能仅更换题号"
        if issue:
            (missing if key in ids else gaps)[key] = issue
        else:
            (items if key in ids else retests)[key] = _readings(row, run)
    comparison = _compare(items, selected, old, new, missing)
    if not run:
        gaps["工具"] = tool["原因"]
    method = _method(items, retests, old, new, missing, gaps)
    task = _next(follow, problems[-1], method, know, run)
    tool.update(可运行=bool(run), 可用=method["演练可调用"])
    if not tool["可用"]:
        tool.setdefault("原因", method["后续"])
        comparison["改进可归因于修订"] = False
    review = dict(问题="比较首达记录，终点大小另列", 方法=method["后续"],
                  证据=method["待核"] or "以逐列读数核对逐帧程序，仍共用原测点",
                  评价="撤下筛选后的改进声明，恢复漏选题" if comparison["漏选"] else "固定原分母，逐题核对得失",
                  停止理由="继续重放同一批记录不能补充独立观测")
    return dict(性质="本地程序演练。已揭示材料仅作回归，真实陌生材料未验证。",
                固定母集=comparison, 方法=method, 反思=review, 知识=know, 工具=tool, 下一题=task)


def _archive_cases(project):
    folder = project.resolve() / RECORDS
    source = folder / "公开直剪/三维肋面与劈裂/汇总/入口开口历程.csv"
    archive = folder / "接续/研究循环"
    receipt = archive / "复用依据.json"
    migration = archive / "迁移输入.json"
    sealed = json.loads(receipt.read_bytes())["来源摘要"]
    for file in (source, migration):
        if digest(file) != sealed[file.name]:
            raise ValueError(f"{file.name} 已偏离归档，请先复核来源")
    rows = [dict(id=f"边距{far}-刚度{k}-步长{step}", context="53° 受拉斜杆", unit="μm",
                 axis="滑移 mm", limit=opening.START, 来源=source.name, 试件族="53° 受拉斜杆",
                 基础设计="预设面有限元", 测点=["孔壁", "入口外缘"],
                 frames=[[r["D"], r["wallUm"], r["edgeUm"]] for r in seq])
            for (far, k, step), seq in opening.histories(source).items()]
    exposed = [_sample(r) for r in json.loads(migration.read_bytes())]
    return rows, [source, receipt, migration], exposed


def _sample(row):
    values = [[float(v) for v in frame] for frame in row["frames"]]
    key = hashlib.sha256(json.dumps(values).encode()).hexdigest()
    return dict(读数摘要=key, **{k: row[k].strip() for k in ORIGIN if k in row})


def _validate(rows):
    if not isinstance(rows, list) or not rows:
        raise ValueError("请提供原始记录列表")
    for row in rows:
        problem = _check(row, set())
        if problem:
            raise ValueError(f'{row["id"]} {problem}')
    _names([r["id"] for r in rows], "题号")


def _candidate(row, part):
    # 停用期间专门复验待修订分支。知识复验单独核读原列，无需调用被停用的工具。
    if part == "知识":
        return _readings(row, None)["参照"]
    from first_pair import first_pair
    try:
        return list(first_pair(row["frames"], row["limit"]))
    except ValueError as exc:
        if "首帧" in str(exc):
            return "拒判"
        raise


def revision(project, cases, original, part):
    """固定原来的分母，逐一保存终点推断、实际首达和修订后的结果。"""
    if project:
        rows, files, exposed = _archive_cases(project)
    else:
        rows, files, exposed = json.loads(cases.read_bytes()), [cases], []
    _validate(rows)
    if part == "工具":
        import first_pair
        files.append(Path(first_pair.__file__))
    else:
        files.append(Path(__file__))
    items = {}
    for row in rows:
        item = _readings(row, None)
        item["结果"][GUARDED] = _candidate(row, part)
        items[row["id"]] = item
    compared = _compare(items, set(items), original, GUARDED, {})
    if not compared["纠正"] or not compared["正确保留"] or not all(_correct(v, GUARDED) for v in items.values()):
        raise ValueError("须纠正原反例并保留原来正确的例子，逐题复核修订结果")
    return dict(原法=original, 修订法=GUARDED, 条件=SCOPE, 原例=items,
                反例=compared["纠正"], 应保留例=compared["正确保留"],
                样本=[_sample(r) for r in rows] + exposed,
                依据={str(f.resolve()): digest(f) for f in files})


def _trial(file):
    rows = json.loads(file.read_bytes())
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise ValueError("复验输入须为原始记录列表")
    kinds = [r.pop("属性", "演练") for r in rows]
    _validate(rows)
    return rows, kinds


def first_answer(file, part, seen):
    """首答只接收新输入，不读取答案。已揭示例或来源重叠不得冒充迁移。"""
    rows, kinds = _trial(file)
    demo = example()
    public = [_sample(r)["读数摘要"] for r in demo["母集"] + demo["复验"] + [demo["下一题"]]]
    samples, predictions = [], {}
    real = all(k in ("实测", "有限元") for k in kinds)
    for row in rows:
        sample = _sample(row)
        if any(any(old.get(k) == v for k, v in sample.items()) for old in seen + samples):
            raise ValueError("来源、试件族、基础设计或读数与已有材料重合，须换独立材料")
        if sample["读数摘要"] in public or "合成" in row["context"]:
            real = False
        samples.append(sample)
        predictions[row["id"]] = _candidate(row, part)
    return dict(首答=predictions, 样本=samples, 属性=kinds,
                性质="按提供者标注的独立材料" if real else "演练",
                输入=str(file.resolve()), 依据={str(file.resolve()): digest(file)})


def reveal(file, last):
    """揭示后独立逐列核读，原预测保持不变。复核人和未揭示声明由提供者负责。"""
    answers = json.loads(file.read_bytes())
    if not isinstance(answers, dict):
        raise ValueError("须提供独立复核人、核对依据、未预先揭示和逐题答案")
    target = answers.get("答案")
    issue, reference = None, {}
    raw = Path(last["输入"])
    if not raw.is_file() or digest(raw) != last["依据"][last["输入"]]:
        issue = "复验输入缺失或已变，保留首答，另取材料"
    else:
        rows, _ = _trial(raw)
        reference = {r["id"]: _readings(r, None)["参照"] for r in rows}
        if (target != last["首答"] or target != reference or
                any(isinstance(v, list) and any(type(x) is bool for x in v[:2]) for v in target.values())):
            issue = "首答、揭示答案与逐列复核不一致，回查通道、阈值与记录窗口"
        elif "拒判" not in target.values() or not any(isinstance(v, list) and v[2] in ("A", "B")
                                                       for v in target.values()):
            issue = "须复验域内的可区分先后和域外的正确拒判"
        elif last["性质"] == "演练":
            issue = "演练与已揭示材料只作回归，须更换独立实测或有限元记录"
        elif (answers.get("未预先揭示") is not True or any(not isinstance(answers.get(k), str)
                or not answers[k].strip() for k in ("独立复核人", "核对依据"))):
            issue = "缺少独立核对依据或未预先揭示声明"
    return dict(揭示=answers, 逐列复核=reference, 未通过原因=issue)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", nargs="?", type=Path)
    args = parser.parse_args()
    try:
        result = evaluate(json.loads(args.file.read_bytes()) if args.file else example())
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    except (OSError, ValueError, TypeError, KeyError) as error:
        parser.error(str(error))
