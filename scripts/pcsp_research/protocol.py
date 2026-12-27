"""两处表面检出先后的方案核对。只读推演，时间为同一起点的整数时段，费用用整数额度。"""
import argparse
from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path


ACTIONS = ("查归档", "新求解", "实物试验", "外发")
GOALS = ("复核归档", "设计同步观测")
POINTS = ("孔壁", "外缘")


def example() -> dict:
    """仅借用历史构造。预测、工时、权限、反馈与交接均为假设。"""
    case = dict(试件="演练件120-1", 版本="R1", 阶段="单调加载", 时窗=[8, 11],
                工况="53° BFRP 受拉斜杆，直径10、锚深40、保护层10、另三侧边距120 mm")

    def method(error, cost, setup, intact=True):
        return dict(测点={p: dict(deepcopy(case), 可见=True) for p in POINTS},
                    单点误差mm=error, 同步同判据=True, 保持边界=intact, 安装耗时=setup,
                    最迟装好=8, 资源=["相机", "操作员"], 费用=cost)

    return dict(
        对象=case, 共同依据="53° 构造取自 research.py physical。下列数值仅供合成演练。",
        预测差值mm={"两档均外缘先检出": [-0.12, -0.08], "扩域后孔壁先检出": [0.06, 0.10]},
        测法={"正视": method(0.01, 3, 1), "镜面转视": method(0.02, 5, 2),
            "开窗": method(0.01, 2, 1, False)},
        目标=list(GOALS), 授权=dict(查归档=True, 新求解=False, 实物试验=True, 外发=False),
        总额度=7, 不可逆时点=7, 期限=12, 占用=[["另一任务", "相机", 0, 3]],
        交接=[
            dict(经手人="甲", 时点=0, 可用=["外盘", "相机", "操作员"], 依据="初始估计"),
            dict(经手人="乙", 时点=2, 可用=["相机", "操作员"], 依据="预检演练，正视被遮挡",
                 可见性={"正视": {"孔壁": False}},
                 回执=[dict(编号="P1", 动作="实物试验", 事项="目视预检", 状态="已执行", 费用=1)]),
            dict(经手人="丙", 时点=4, 可用=["外盘", "相机", "操作员"], 依据="外盘恢复"),
        ])


def _ticks(n):
    if type(n) is not int or n < 0:
        raise ValueError("时点、时长和额度须为非负整数")
    return n


def _window(pair):
    start, end = map(_ticks, pair)
    if start >= end:
        raise ValueError("时窗须按先后给出")
    return start, end


def _mm(x):
    if type(x) not in (float, int) or not Decimal(str(x)).is_finite():
        raise ValueError("预测和误差须为有限的 mm 数值")
    return Decimal(str(x))


def _mechanics(predictions, method):
    """以外缘减孔壁的板间滑移差为判据。两点均按最不利误差扩展。"""
    if not predictions or len(predictions) != 2 or method.get("单点误差mm") is None:
        return {}, ["缺两种解释的预测或单点误差上界"]
    if method.get("同步同判据") is not True:
        return {}, ["未确认同步且采用同一检出标准"]
    error = 2 * _mm(method["单点误差mm"])
    if error < 0:
        raise ValueError("误差上界不能为负")
    intervals = {}
    signs = set()
    for name, pair in predictions.items():
        lo, hi = map(_mm, pair)
        if lo > hi:
            raise ValueError("预测区间顺序颠倒")
        lo, hi = lo - error, hi + error
        intervals[name] = [float(lo), float(hi)]
        signs.add(-1 if hi < 0 else 1 if lo > 0 else 0)
    return intervals, [] if signs == {-1, 1} else ["误差内的先后不能严格区分两解释"]


def _geometry(case, method):
    blockers = []
    for point in POINTS:
        view = method.get("测点", {}).get(point)
        if not view:
            blockers.append(f"缺{point}测点")
            continue
        mismatch = [k for k in case if view.get(k) != case[k]]
        if mismatch:
            blockers.append(f"{point}的{'、'.join(mismatch)}不符")
        if view.get("可见") is not True:
            blockers.append(point + ("被遮挡" if view.get("可见") is False else "可见性待核"))
    return blockers


def _plan(data, name, method, now, available, left, goals, rights):
    """同一设备从安装起连续占用到采集结束。已有任务固定，候选互为替代。"""
    case = data["对象"]
    load, end = _window(case["时窗"])
    intervals, physics = _mechanics(data.get("预测差值mm"), method)
    geometry = _geometry(case, method)
    process, resources, human = [], [], []
    if method.get("保持边界") is False:
        process.append("改变原边界，须另列构造并检验扰动")
    elif method.get("保持边界") is not True:
        process.append("缺扰动对照")
    needs = method["资源"]
    if not isinstance(needs, list) or not needs or len(needs) != len(set(needs)):
        raise ValueError("测法需指定资源，同一设备不可重复占用")
    missing = sorted(set(needs) - set(available))
    if missing:
        resources.append("缺少" + "、".join(missing))
    start = now
    for task, item, a, b in data["占用"]:
        a, b = _window((a, b))
        if item in needs and a < end and now < b:
            if b > load:
                resources.append(f"{item}与{task}冲突，已占用[{a},{b})")
            start = max(start, b)
    ready = start + _ticks(method["安装耗时"])
    cutoff = min(load, _ticks(data["不可逆时点"]))
    if ready > min(cutoff, _ticks(method["最迟装好"])) or start >= cutoff:
        process.append("无法在不可逆操作、加载及安装截止前完成布置")
    if end > _ticks(data["期限"]):
        resources.append("采集结束晚于交付期限")
    if _ticks(method["费用"]) > left:
        resources.append("余额不足")
    if "设计同步观测" not in goals:
        human.append("超出当前目标")
    if rights.get("实物试验") is not True:
        human.append("实物试验未获授权")
    models = dict(物理与力学=physics, 几何与空间=geometry, 生产与施工=process,
                  经济与组织=resources, 人的需求与行为=human)
    return dict(测法=name, 五类限制=models, 条件预测差值mm=intervals, 资源=needs,
                可见性={k: v.get("可见") for k, v in method.get("测点", {}).items()},
                联合判别预测mm={} if any(models.values()) else intervals,
                安装窗口=[start, ready], 等待=start - now, 费用=method["费用"],
                联合可行=not any(models.values()))


def _compare(data, now, available, left, goals, rights):
    plans = [_plan(data, name, method, now, available, left, goals, rights)
             for name, method in data["测法"].items()]
    feasible = [p for p in plans if p["联合可行"]]
    best = min(feasible, key=lambda p: (p["费用"], p["安装窗口"][1]), default=None)
    return plans, best and best["测法"]


def _visibility(data, feedback):
    for method, changes in feedback.items():
        for point, visible in changes.items():
            if point not in POINTS or (visible is not None and type(visible) is not bool):
                raise ValueError("测点应为孔壁或外缘，可见性限 true、false 或 null")
            data["测法"][method]["测点"][point]["可见"] = visible


def _uncertain(data, probe):
    """仅保留各情形一致的可见性。未收到反馈时，后续接手仍保留分歧。"""
    states = probe["情形"].values()
    if len(states) < 2:
        raise ValueError("预检须列出至少两种可能反馈")
    channels = {(m, p) for state in states for m, changes in state.items() for p in changes}
    for method, point in channels:
        values = [s.get(method, {}).get(point) for s in states]
        known = values[0] if all(v is values[0] for v in values) else None
        _visibility(data, {method: {point: known}})


def _probe(data, probe, now, available, left, goals, rights):
    """在给定情形集合内检验一项先预检后分支的策略。各分支互斥，单独核算。"""
    reveal = _ticks(probe["揭晓"])
    cost = _ticks(probe["费用"])
    item = probe["资源"]
    issues = []
    if not now < reveal < data["不可逆时点"]:
        issues.append("预检须在不可逆操作前揭晓")
    if item not in available or any(r == item and s < reveal and now < e
                                    for _, r, s, e in data["占用"]):
        issues.append(f"预检无法占用{item}")
    if cost > left or rights.get("实物试验") is not True or "设计同步观测" not in goals:
        issues.append("预检超出预算、目标或授权")
    branches = {}
    if not issues:
        for name, feedback in probe["情形"].items():
            scenario = deepcopy(data)
            _visibility(scenario, feedback)
            _, branches[name] = _compare(scenario, reveal, available, left - cost, goals, rights)
        if not all(branches.values()):
            issues.append("有情形无法完成原承诺")
    return dict(预检时窗=[now, reveal], 费用=cost, 分支测法=branches, 限制=issues, 条件可行=not issues)


def _receive(ledger, receipt):
    key, action, state = receipt["编号"], receipt["动作"], receipt["状态"]
    if not key or not receipt["事项"] or action not in ACTIONS or state not in ("已请求", "已执行", "已撤回"):
        raise ValueError("回执编号、动作或状态无效")
    if state != "已执行" and (_ticks(receipt["费用"]) or receipt.get("不可逆")):
        raise ValueError("已发生的费用和不可逆后果须列为执行回执")
    old = ledger.get(key)
    if old and old != receipt:
        if (old["状态"] != "已请求" or state == "已请求" or old["动作"] != action
                or old["事项"] != receipt["事项"]):
            raise ValueError(f"{key}回执冲突，保留原流水并核对")
    ledger[key] = receipt


def evaluate(data: dict) -> dict:
    """按发生顺序重算每次交接。预算随回执结转，路线建议不扣费，也不执行。"""
    data = deepcopy(data)
    case = data["对象"]
    if not all(case.get(k) for k in ("试件", "工况", "版本", "阶段", "时窗")) or not data["共同依据"]:
        raise ValueError("须给定同一对象、时窗、版本和共同依据")
    if not data["测法"] or not data["交接"]:
        raise ValueError("至少需要一种测法和一次核对")
    rights = data.get("授权", {}).copy()
    goals = data["目标"]
    history, ledger = [], {}
    budget = _ticks(data["总额度"])
    cutoff = _ticks(data["不可逆时点"])
    now = -1
    for event in data["交接"]:
        if _ticks(event["时点"]) < now or not event["经手人"] or not event["依据"]:
            raise ValueError("交接应按先后登记经手人和依据")
        now = event["时点"]
        available = event["可用"]
        if not isinstance(available, list):
            raise ValueError("可用资源须逐项列出")
        decision = event.get("研究者决定", {})
        goals = decision.get("目标", goals)
        rights.update(decision.get("授权", {}))
        budget += _ticks(decision.get("增额", 0))
        if not goals or not set(goals) <= set(GOALS) or not set(rights) <= set(ACTIONS):
            raise ValueError("目标或授权类别不符")
        data["占用"].extend(event.get("新增占用", []))
        _visibility(data, event.get("可见性", {}))
        if event.get("预检"):
            _uncertain(data, event["预检"])
        for receipt in event.get("回执", []):
            _receive(ledger, receipt)
        spent = sum(_ticks(r["费用"]) for r in ledger.values())
        left = budget - spent
        irreversible = [key for key, r in ledger.items() if r.get("不可逆")]
        if any(ledger[key]["动作"] == "实物试验" for key in irreversible):
            data["不可逆时点"] = min(data["不可逆时点"], now)
        cancel = [key for key, r in ledger.items() if r["状态"] == "已请求"
                  and (rights.get(r["动作"]) is not True or
                       (r["动作"] == "实物试验" and "设计同步观测" not in goals))]
        plans, best = _compare(data, now, available, left, goals, rights)
        strategy = None
        if not best and event.get("预检"):
            strategy = _probe(data, event["预检"], now, available, left, goals, rights)
        archive = rights.get("查归档") is True and "外盘" in available
        gaps = []
        if "复核归档" in goals and not archive:
            gaps.append("复核归档需恢复外盘" if rights.get("查归档") is True else "查归档未获授权")
        if "设计同步观测" in goals and not (best or strategy and strategy["条件可行"]):
            gaps.append("未找到可判别且可执行的测法，需改期、换法或由研究者调整范围")
        history.append(dict(经手人=event["经手人"], 时点=now, 依据=event["依据"], 可用=available,
                            可见性变更=event.get("可见性", {}), 研究者决定=decision,
                            已排占用=data["占用"].copy(), 不可逆时点=data["不可逆时点"], 当期总额度=budget,
                            目标=goals, 授权=rights.copy(), 回执=ledger.copy(), 建议撤回=cancel,
                            已发生不可逆事项=irreversible, 已支出=spent, 剩余额度=left,
                            可查归档=archive, 候选=plans, 建议测法=best, 分步策略=strategy, 接手缺口=gaps))
    return dict(性质="只读方案演练，未执行试验、求解或外发", 对象=case, 共同依据=data["共同依据"],
                差值定义="表面首次检出时的板间滑移，外缘减孔壁。条件预测按两点误差上界之和扩展。",
                预测差值mm=data.get("预测差值mm"), 原目标=data["目标"], 总额度=data["总额度"],
                原不可逆时点=cutoff, 交付期限=data["期限"],
                历次核对=history, 实物判断="未决。保留竞争解释，须另取同一试件两处的同步实测。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("输入", nargs="?", type=Path, help="方案 JSON，省略时运行合成演练")
    path = parser.parse_args().输入
    try:
        result = evaluate(json.loads(path.read_bytes()) if path else example())
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    except (OSError, KeyError, TypeError, ValueError, AttributeError) as exc:
        print(json.dumps({"输入错误": str(exc)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
