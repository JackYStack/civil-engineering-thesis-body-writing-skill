"""从预测、可布置通道和履约条件选干预。计划、预约、实况分别保存。"""
from copy import deepcopy
from itertools import combinations

from research_io import interval, text
from research_model import number, expose, predictions, intervention_ranges, observable_pairs, endpoints


def amount(x):
    if type(x) is not int or x < 0:
        raise ValueError("额度、时段及费用用非负整数表示")
    return x


def names(values):
    if not isinstance(values, list) or len(set(values)) != len(values):
        raise ValueError("请列出不重复的名称")
    return [text(v) for v in values]


def window(item):
    lo, hi = map(amount, interval(item["时段"]))
    if lo == hi:
        raise ValueError("资源占用须有起止时段")
    return lo, hi


def available(item, book, calendar):
    why = []
    if not book:
        return ["尚未委托执行"]
    role = book["条件"]
    if item["行动"] not in role["许可"]:
        why.append("缺该行动许可")
    if item["费用"] > book["余额"]:
        why.append("超出余额")
    if set(item["资源"]) - set(role["资源"]):
        why.append("资源不可用")
    start, end = window(item)
    if end > role["期限"]:
        why.append("超出期限")
    for conflict in calendar:
        begin, stop = window(conflict)
        if start < stop and begin < end and set(conflict["资源"]).intersection(item["资源"]):
            why.append("资源冲突 " + conflict["任务"] + "/" + conflict["编号"])
    return why


def distinguish(path, expected, contenders):
    if path["量"] not in expected:
        return []
    y = expected[path["量"]]
    error = number(path["最坏误差半宽"])
    gaps = []
    for h, j in combinations(contenders, 2):
        a, b = endpoints(y[h]), endpoints(y[j])
        distances = [number(right[0]) - number(left[1]) for left, right in ((a, b), (b, a))
                     if left[1] is not None and right[0] is not None]
        if not distances:
            continue
        margin = max(distances) - 2 * error
        if margin > 0:
            gaps.append(dict(解释=[h, j], 量=path["量"], 净间隔=expose(margin, -1)))
    return gaps


def choose(plan, paths, contenders, book, calendar):
    """在同一条件内求覆盖指定解释对的最小通道组，不拼接不同工况的区分能力。"""
    model = plan["模型"]
    sensors = model["通道"]
    options = plan.get("干预", {"原条件": {"可布置": list(sensors)}})
    if "干预" not in plan and model.get("控制"):
        ctrl = model["控制"]
        for tag, level in zip(("较低水平", "较高水平"), ctrl["范围"]):
            if level != ctrl["基准"]:
                options[tag] = dict(水平=level, 可布置=list(sensors))
    if not isinstance(options, dict):
        raise ValueError("每个干预须有独立的行动编号")
    rows = []
    for action, item in options.items():
        text(action)
        allowed = names(item["可布置"])
        if set(allowed) - sensors.keys():
            raise ValueError("有未定义的候选通道")
        if "水平" in item and item["水平"] is None:
            raise ValueError("控制量须有具体水平")
        for key in ("对象", "工况"):
            if key in item and item[key] != plan[key]:
                raise ValueError("不可跨对象或跨基准工况联合设计")
        pred = predictions(model, item.get("水平"))
        cost = amount(item.get("费用", 0))
        devices = names(item.get("资源", []))
        branch = item.get("分支", [])
        if not isinstance(branch, list):
            raise ValueError("各分支须分别给出附加费用与资源")
        # 互斥分支按最高费用预留。所有需要的设备均须在场。
        cost += max((amount(b["费用"]) for b in branch), default=0)
        devices = sorted(set(devices).union(*(names(b["资源"]) for b in branch)))
        row = dict(行动=action, 水平=item.get("水平", model.get("控制", {}).get("基准")),
                   预测=pred, 资源=devices, 时段=item.get("时段", []), 可布置=allowed)
        if "时段" in item:
            window(item)
        candidates = [(p, distinguish(p, pred, contenders)) for p in paths]
        usable = [(p, d) for p, d in candidates if d and set(p["权重"]) <= set(allowed)]
        row["受阻测法"] = [p["权重"] for p, d in candidates if d and set(p["权重"]) - set(allowed)]
        # 可区别模型并不要求能反演单个状态。优先保留已有的显式测量方程。
        for group, pair in observable_pairs(model, pred, allowed, contenders):
            if any(set(p["权重"]) <= group and any(g["解释"] == pair for g in gaps)
                   for p, gaps in usable if "权重" in p):
                continue
            forward = dict(观测方程={k: sensors[k]["组合"] for k in sorted(group)},
                           误差={k: sensors[k].get("误差") for k in sorted(group)})
            usable.append((forward, [dict(解释=pair, 联合读数无交集=sorted(group))]))

        def channels(path):
            return path.get("权重") or path["观测方程"]

        reasons = []
        if not usable:
            reasons.append("可用测点无法消除共同分量" if row["受阻测法"] else "预测经误差扩展后缺少严格间隔")
        if not row["时段"]:
            reasons.append("待排期")
        if item.get("障碍"):
            reasons.append(text(item["障碍"]))
        if not usable:
            rows.append(dict(row, 测点=[], 费用=cost, 可分对数=0, 限制=reasons))
            continue
        # 只枚举有效测法的并集。保留同成本但布置不同的解。
        sets = {frozenset()}
        for p, _ in usable:
            sets |= {s.union(channels(p)) for s in sets}
            if len(sets) > 4096:
                raise ValueError("候选测法组合过多，按问题拆分")
        results = []
        for group in sorted(sets - {frozenset()}, key=lambda s: (len(s), sorted(s))):
            selected = [(p, d) for p, d in usable if group.issuperset(channels(p))]
            gaps = [g for _, d in selected for g in d]
            covered = {tuple(g["解释"]) for g in gaps}
            if any(other < group and covered <= pairs for other, pairs in results):
                continue
            results.append((group, covered))
            cand = dict(row, 测点=sorted(group), 测法=[p for p, _ in selected],
                        费用=cost + sum(sensors[k].get("代价", 1) for k in group),
                        可分对数=len(covered), 差异=gaps)
            limits = list(reasons)
            if any("误差" not in sensors[k] for k in group):
                limits.append("待核观测误差上界")
            if row["时段"]:
                limits.extend(available(cand, book, calendar))
            cand["限制"] = limits
            rows.append(cand)
    rows.sort(key=lambda v: (bool(v["限制"]), -v["可分对数"], v["费用"], len(v["测点"]), v["行动"]))
    best = next((v for v in rows if not v["限制"] and v["可分对数"]), None)
    return dict(备选=rows, 可预约=best, 待分对数=len(contenders)*(len(contenders)-1)//2,
                判别范围=intervention_ranges(model, paths, contenders))


def balances(book):
    book["已用"] = sum(r["实耗"] for r in book["实况"])
    book["预留"] = sum(r["费用"] for r in book["预约"].values())
    book["余额"] = book["条件"]["额度"] - book["已用"] - book["预留"]


def context(plan, previous, change):
    book = deepcopy(previous.get("履约"))
    edits = {"交接", "委托变更", "取消", "实况", "预约", "履行", "补救完成"}
    if not book:
        if "委托" not in plan:
            if edits.intersection(change):
                raise ValueError("本任务无委托，不能默认安排执行")
            return None
        book = dict(条件=deepcopy(plan["委托"]), 预约={}, 实况=[], 取消=[], 交接=[], 已履行={}, 待补救={})
    role = book["条件"]
    names(role["承诺"])
    text(role["研究者"])
    text(role["负责人"])
    if "委托变更" in change:
        req = change["委托变更"]
        text(req["依据"])
        if req["决定人"] != role["研究者"] or set(req["条件"]) - {"额度", "期限", "资源", "许可"}:
            raise ValueError("由原研究者变更额度、期限、资源或许可，保留原问与承诺")
        role.update(req["条件"])
    if "交接" in change:
        hand = change["交接"]
        owner = text(hand["接手"])
        if owner == role["负责人"] or hand["移交"] != role["负责人"]:
            raise ValueError("接手须从当前负责人转给其他人")
        if set(names(hand["资源"])) - set(role["资源"]):
            raise ValueError("接手不能自行扩大授权资源")
        book["交接"].append(dict(原负责人=role["负责人"], 接手=owner, 上轮=previous["轮次"]))
        role.update(负责人=owner, 资源=hand["资源"])
    names(role["许可"])
    names(role["资源"])
    amount(role["额度"])
    amount(role["期限"])
    # 已完成的实践即使迟报、超支或授权已撤回，也保留实际发生的后果。
    if "实况" in change:
        event = deepcopy(change["实况"])
        key = text(event["编号"])
        if any(e["编号"] == key for e in book["实况"]):
            raise ValueError("实况已记录，不得重复扣账")
        amount(event["实耗"])
        text(event["依据"])
        text(event["执行人"])
        if not amount(event["发生"]) <= amount(event["知晓"]):
            raise ValueError("首次知晓时点不得早于事实发生")
        if event["状态"] not in ("完成", "中断"):
            raise ValueError("只登记实际完成或中断的行动")
        past = book["预约"].pop(key, None)
        event["当时安排"] = past
        if not past:
            book["待补救"][key] = "无当前有效预约，复核当时授权和实际后果"
        elif (event["实耗"] > past["费用"] or event["状态"] == "中断"
              or not past["时段"][0] <= event["发生"] < past["时段"][1]):
            book["待补救"][key] = "核实执行偏差、余额和剩余工作"
        book["实况"].append(event)
    for key in names(change.get("取消", [])):
        if key not in book["预约"]:
            raise ValueError("仅能取消尚未实施的预约")
        book["取消"].append(book["预约"].pop(key))
    for key, proof in change.get("履行", {}).items():
        if key not in role["承诺"]:
            raise ValueError("未登记该项承诺")
        book["已履行"][key] = text(proof)
    for key, proof in change.get("补救完成", {}).items():
        text(proof)
        if key not in book["待补救"]:
            raise ValueError("未登记该补救项")
        del book["待补救"][key]
    balances(book)
    return book


def schedule(plan, book, calendar, change, report, impact):
    if not book:
        if report.get("待设计"):
            paths, contenders = report.pop("待设计")
            report["干预设计"] = choose(plan, paths, contenders, None, calendar)
        return
    # 原证据失效、方法改变或许可撤销后不再沿用未执行安排。
    method = report.get("方法", {})
    disabled = any(not method.get(p, {}).get("可用", True) for p in ("知识", "工具"))
    for key, item in list(book["预约"].items()):
        replaced = item.get("方法", method.get("方法")) != method.get("方法")
        if (disabled or replaced or item["行动"] not in book["条件"]["许可"] or item["时段"][1] > book["条件"]["期限"]
                or set(item["资源"]) - set(book["条件"]["资源"]) or book["余额"] < 0
                or set(item["依据"]).intersection(impact) or "修订" in change
                or item["行动"] in change.get("反馈", {})):
            item["原因"] = ("原测法暂停或更换" if disabled or replaced else "执行条件、依据或许可改变")
            book["取消"].append(book["预约"].pop(key))
            balances(book)
    for item in book["实况"]:
        source = item["当时安排"]
        if source and (set(source["依据"]).intersection(impact) or disabled):
            book["待补救"][item["编号"]] = "已执行，追查依据变动对现有结果的影响"
    calendar.extend(book["预约"].values())
    if report.get("待设计"):
        paths, contenders = report.pop("待设计")
        report["干预设计"] = choose(plan, paths, contenders, book, calendar)
    if "预约" in change:
        req = change["预约"]
        key = text(req["编号"])
        if key in book["预约"] or any(r["编号"] == key for r in book["实况"] + book["取消"]):
            raise ValueError("请使用新的预约编号，不能重复承诺")
        match = [v for v in report.get("干预设计", {}).get("备选", [])
                 if v["行动"] == req["行动"] and v["测点"] == sorted(names(req["测点"])) and not v["限制"]]
        if len(match) != 1 or not match[0]["可分对数"]:
            raise ValueError("条件已变或缺少可执行的判别方案，请先重查")
        book["预约"][key] = dict(match[0], 编号=key, 任务=plan["任务"], 经手=book["条件"]["负责人"],
                                依据=list(report["主张"]), 方法=method.get("方法"), 授权依据=text(req["授权依据"]))
        balances(book)
        report["干预设计"]["可预约"] = None
    book["未履行"] = [v for v in book["条件"]["承诺"] if v not in book["已履行"]]

def publication(plan, previous, change, decisions, stamps, issues, impact):
    """逐项保存作者许可和已发生的使用。登记事实不执行发布。"""
    uses = plan.get("成果", {})
    result = deepcopy(previous.get("成果处置", {}))
    author = plan.get("委托", {}).get("研究者")
    for name, state in result.items():
        if state["许可"] not in ("待重审", "暂缓", "撤销") and (state["文件版本"] != stamps.get(name) or name in issues
                or set(uses[name]["引用"]) & impact or state["引用"] != uses[name]["引用"]):
            state["许可"] = "待重审"
            if state.get("已使用"):
                state["需补救"] = True
    for name, decision in change.get("成果处置", {}).items():
        if not author or author != decision["决定人"] or name not in uses:
            raise ValueError("只登记原研究者对现有成果位置的决定")
        kind = decision["许可"]
        if kind not in ("暂缓", "撤销", "仅内部", "同意发布"):
            raise ValueError("逐处区分内部使用、同意发布、暂缓和撤销")
        entry = result.setdefault(name, {})
        if kind in ("仅内部", "同意发布"):
            if name in issues or not stamps.get(name):
                raise ValueError("须先核对当前成果原件")
            if any(decisions.get(k) not in ("采纳读数", "采纳推断") for k in uses[name]["引用"]):
                raise ValueError("该处引用尚未逐项采纳")
        elif entry.get("已使用"):
            entry["需补救"] = True
        entry.update(许可=kind, 引用=list(uses[name]["引用"]), 决定人=author,
                     文件版本=stamps.get(name), 依据=text(decision["依据"]), 生效=amount(decision["生效"]))
    for name, receipt in change.get("已使用", {}).items():
        if name not in uses:
            raise ValueError("先定位既有成果")
        state = result.setdefault(name, dict(许可="待重审", 引用=list(uses[name]["引用"]), 文件版本=None))
        time, learned = amount(receipt["发生"]), amount(receipt["知晓"])
        if time > learned:
            raise ValueError("事实发生应早于或同时于知晓")
        file = text(receipt["文件版本"])
        record = dict(发生=time, 知晓=learned, 文件版本=file, 依据=text(receipt["依据"]))
        if record in state.setdefault("已使用", []):
            raise ValueError("不重复登记同一项使用事实")
        state["已使用"].append(record)
        if (state["许可"] != "同意发布" or state["生效"] > time or state["文件版本"] != file):
            state["需补救"] = True
    for name, proof in change.get("成果补救", {}).items():
        if name not in result or not result[name].get("需补救"):
            raise ValueError("该处没有待处理的外部使用记录")
        result[name].update(需补救=False, 补救依据=text(proof))
    return result
