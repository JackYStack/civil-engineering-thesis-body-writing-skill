"""从获准的本地材料提出可检验的补问，读数、建模和解释分开。"""
from copy import deepcopy
import csv
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json

from audit_numeric_consistency import event_reading
import research_claims as claims
import research_model as m
from research_io import SUMMARY, apart, digest, interval, local, text


UNRESOLVED = "尚有多种相容解释，比较可分离的测法与干预"


def hash_data(value):
    return sha256(json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True).encode()).hexdigest()


def load(root, name):
    path = local(root, name)
    before = digest(path)
    item = claims.load(path)
    if before != digest(path):
        raise ValueError("核读期间原件发生变化")
    return item, before


def sources(plan):
    files = {r["指标"]: r["资料"] for r in plan.get("判据", []) if r.get("资料")}
    files.update({k: r["资料"] for k, r in plan.get("模型", {}).get("通道", {}).items() if r.get("资料")})
    files.update(plan.get("观测", {}))
    return files


def state_version(model):
    copy = deepcopy(model)
    for sensor in copy["通道"].values():
        sensor.pop("资料", None)
    return copy


def prepare(root, plan, previous, change, *, after_test=False):
    """旧题可带着失败记录重建测量关系。补证本身没有改判据的权限。"""
    notes = []
    plan.setdefault("目标", "区分解释" if plan.get("判据") else "研究")
    if plan["目标"] not in ("区分解释", "研究"):
        if {"补证", "修订", "反馈", "补查", "界定"}.intersection(change):
            raise ValueError("双通道任务请重读原通道，改变研究问题另立任务")
        return notes
    for key, value in change.get("界定", {}).items():
        if key not in ("对象", "工况", "研究量") or (key in plan and plan[key] != value):
            raise ValueError("只补充尚未界定的对象、工况或研究量，换题须保留原答")
        plan[key] = text(value)
    for kind, paths in change.get("补查", {}).items():
        if kind not in ("材料", "知识库") or not isinstance(paths, list):
            raise ValueError("补查仅添加已获准的材料与知识库文件")
        plan[kind] = list(dict.fromkeys([*plan.get(kind, []), *(text(p) for p in paths)]))
    if not previous and plan.get("模型") and plan.get("判据"):
        raise ValueError("显式判据和观测模型应分版核对")
    if "修订" in change:
        rev = change["修订"]
        text(rev["原因"])
        if set(rev) - {"原因", "模型", "判据", "干预", "补问"} or ("模型" in rev) == ("判据" in rev):
            raise ValueError("修订须保留原问、对象和工况，给出原因和新模型或判据")
        old = sources(plan)
        plan.pop("模型", None)
        plan.pop("引用关系", None)
        plan.pop("判据", None)
        plan.pop("干预", None)
        plan.update({k: deepcopy(v) for k, v in rev.items() if k != "原因"})
        plan.pop("观测", None)
        plan["观测"] = {**old, **sources(plan)}
        for r in plan.get("判据", []):
            if r["指标"] in plan["观测"]:
                r["资料"] = plan["观测"][r["指标"]]
        notes.append(dict(任务="重建变量关系", 结果=rev["原因"], 原判断=previous["核读"]["判断"]))
    if "反馈" in change:
        for key, detail in change["反馈"].items():
            if key not in plan.get("干预", {}) or set(detail) - {"可布置", "障碍", "费用", "资源", "时段", "分支", "依据", "记录"}:
                raise ValueError("反馈须指向原行动的执行条件")
            notes.append(dict(任务="按执行端反馈重选测法", 行动=key, 结果=text(detail["依据"])))
            if "记录" in detail and set(plan["干预"][key].get("记录", {})) - set(detail["记录"]):
                raise ValueError("不能省略既有反证，失效原件应单独撤回")
            plan["干预"][key].update(detail)
    rules = {r["指标"]: r for r in plan.get("判据", [])}
    for key, filename in change.get("补证", {}).items():
        text(key)
        local(root, filename)
        if key in rules:
            rules[key]["资料"] = filename
        plan.setdefault("观测", {})[key] = filename
    # 主动查找仅限本题明确给出的原件集合。多件同名时不按顺序覆盖。
    records = {}
    search = list(plan.get("材料", []))
    if not plan.get("对象") or not plan.get("工况"):
        search += list(sources(plan).values())
    for f in dict.fromkeys(search):
        if not local(root, f).is_file():
            notes.append(dict(任务="补查材料", 资料=f, 结果="缺原件"))
            continue
        try:
            item, _ = load(root, f)
            group = (text(item["对象"]), text(item["工况"]))
            records.setdefault(group, {}).setdefault(text(item["指标"]), []).append(f)
        except (ValueError, KeyError, OSError, TypeError) as err:
            notes.append(dict(任务="核查来源", 待查=f, 结果=str(err)))
    possible = [g for g in records if g == (plan.get("对象", g[0]), plan.get("工况", g[1]))]
    if len(possible) == 1:
        plan.setdefault("对象", possible[0][0])
        plan.setdefault("工况", possible[0][1])
    for group, listed in records.items():
        if group != (plan.get("对象"), plan.get("工况")):
            notes.append(dict(任务="拆分不同对象或工况", 结果=list(group), 排除=list(listed)))
            continue
        for key, names in listed.items():
            present = sources(plan).get(key)
            if not present and len(set(names)) == 1:
                plan.setdefault("观测", {})[key] = names[0]
                if key in rules:
                    rules[key]["资料"] = names[0]
                notes.append(dict(任务="找到可核查的观测", 结果=key, 原件=names[0]))
            elif set(names) - {present}:
                notes.append(dict(任务="核对同名记录", 结果=key, 待查=names))
    if not plan.get("对象") or not plan.get("工况"):
        if plan.get("模型") or plan.get("判据"):
            raise ValueError("多组或缺少材料时请先限定本题的对象与工况")
        return notes
    text(plan["对象"])
    text(plan["工况"])
    last = previous.get("核读", {})
    investigate = (after_test and last.get("依赖") and last.get("判断") == []
                   and plan.get("研究量") and "修订" not in change)
    if not plan.get("模型") and (not plan.get("判据") or investigate):
        matches = []
        for f in plan.get("知识库", []):
            if not local(root, f).is_file():
                notes.append(dict(任务="回查关系原件", 资料=f, 结果="缺原件"))
                continue
            card, stamp = load(root, f)
            if ((card["对象"], card["工况"]) == (plan["对象"], plan["工况"])
                    and plan.get("研究量") in card["模型"]["量"]
                    and set(card["模型"]["通道"]).intersection(sources(plan))):
                matches.append((f, stamp, card["模型"]))
        if len(matches) == 1:
            file, mark, model = matches[0]
            plan["模型"] = deepcopy(model)
            if plan.get("判据"):
                plan["观测"] = sources(plan)
                plan["原判据"] = plan.pop("判据")
                notes.append(dict(任务="从共同失效处检索适用关系", 结果="作为新假说回查，保留原判据"))
            plan["引用关系"] = dict(原件=file, 摘要=mark)
            notes.append(dict(任务="按对象、工况、待求量和通道检索", 结果=file))
        elif matches:
            notes.append(dict(任务="比较候选关系的适用前提", 结果=[v[0] for v in matches]))
    return notes


def basis(plan, details):
    return {"对象": plan["对象"], "工况": plan["工况"], **details}


def original(root, link, bounds):
    path = local(root, link["原件"])
    if not path.is_file() or digest(path) != link["摘要"]:
        return None
    result = dict(原件=link["原件"], 摘要=link["摘要"], 位置=text(link["位置"]))
    if "列" not in link and "筛选" not in link:
        return result
    match, column = link["筛选"], text(link["列"])
    if path.suffix.lower() != ".csv" or not isinstance(match, dict) or not match:
        raise ValueError("逐行核读须给出 CSV 文件、列和唯一选择条件")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        fields = reader.fieldnames or []
        if len(set(fields)) != len(fields) or (set(match) | {column}) - set(fields):
            return None
        if "取数" in link:
            query = link["取数"]
            if set(query) != {"帧列", "横轴", "事件"} or {query["帧列"],query["横轴"]}-set(fields):
                raise ValueError("按原序给出帧列、横轴及事件")
            rows = [row for row in reader if all(row[k]==text(v) for k,v in match.items())]
            data = [[row[c] for row in rows] for c in (query["帧列"],query["横轴"],column)]
            proof = event_reading(*data, query["事件"])
            sample = Decimal(proof["value"])
            if digest(path) != link["摘要"] or not Decimal(str(bounds[0])) <= sample <= Decimal(str(bounds[1])):
                return None
            return dict(result, 列=column, 筛选=match, 取数=query, 读数依据=proof, 原值=proof["value"])
        values = []
        for row in reader:
            if all(row[k] == text(v) for k, v in match.items()):
                values.append((reader.line_num, row[column]))
                if len(values) > 1:
                    return None
    if len(values) != 1 or digest(path) != link["摘要"]:
        return None
    line, value = values[0]
    try:
        sample = Decimal(value)
        if not sample.is_finite() or not Decimal(str(bounds[0])) <= sample <= Decimal(str(bounds[1])):
            return None
    except (InvalidOperation, TypeError):
        return None
    return dict(result, 列=column, 筛选=match, 末行=line, 原值=value)


def sync_conflict(facts, keys, plan):
    """同一状态的观测必须可联立。仪器批次不等时允许有原件支持的同步映射。"""
    if len(keys) < 2:
        return None
    meta = {k: facts[k]["依据"] for k in keys}
    for tag in ("试件编号", "加载事件", "批次"):
        values = {k: v.get(tag) for k, v in meta.items()}
        if all(v is None for v in values.values()):
            continue
        if all(isinstance(v, str) and v.strip() for v in values.values()):
            if len(set(values.values())) == 1:
                continue
            if tag == "批次" and any(
                    link.get("同步批次") == values and link.get("同步事件")
                    and plan["对象"] == link.get("对象") and plan["工况"] == link.get("工况")
                    and all(v["窗口"] == link.get("窗口") and v.get("加载事件") == link["同步事件"]
                            for v in meta.values())
                    for link in plan.get("模型", {}).get("依据", [])):
                continue
        return tag + "不一致或缺项，需核对同次观测 " + str(values)
    return None


def read(root, plan, files, specs, blocked):
    facts, obs, trace, pending = {}, {}, [], []
    for key in dict.fromkeys([*specs, *files]):
        if key == SUMMARY or key.startswith("关系依据") or key in plan.get("模型", {}).get("量", {}):
            raise ValueError("通道与派生主张必须分开命名 " + key)
        file = files.get(key)
        info = dict(任务="核查" + key)
        trace.append(info)
        if key in blocked:
            info["结果"] = "撤回"
            pending.append(key + " 已撤回")
            continue
        if not file or not local(root, file).is_file():
            info["结果"] = "缺原件"
            pending.append("补查" + key)
            continue
        try:
            item, mark = load(root, file)
            interval(item["区间"])
            text(item["来源"])
            interval(item["窗口"])
            text(item["单位"])
            text(item["等级"])
        except (TypeError, ValueError, KeyError, OSError) as err:
            info["结果"] = "记录不完整或内容损坏 " + str(err)
            pending.append(key + " 重查原始记录")
            continue
        meta = basis(plan, dict(指标=key))
        spec = specs.get(key, {})
        for tag in ("单位", "窗口", "等级", "参考系", "尺度", "批次", "方向", "位置", "零点", "加载事件", "试件编号"):
            if tag in spec:
                meta[tag] = spec[tag]
            elif tag in ("单位", "窗口", "等级") or tag in item:
                meta[tag] = item[tag]
        interval(meta["窗口"])
        text(meta["等级"])
        text(meta["单位"])
        definition = plan.get("模型", {})
        control = definition.get("历程") or definition.get("控制")
        if control and key in specs:
            meta["控制"] = dict(名称=control["名称"], 单位=control["单位"], 水平=plan.get("复核水平", control["基准"]))
        diff = [k for k, v in meta.items() if not claims.same(v, item.get(k))]
        if diff:
            info["结果"] = "条件不符"
            pending.append(key + " 复核" + "、".join(diff))
            continue
        bounds = interval(item["区间"])
        meta.update(来源=text(item["来源"]), 原件=file, 摘要=mark)
        if "原始记录" in item:
            link = item["原始记录"]
            ref = original(root, link, bounds)
            if not ref or any(k in spec and not claims.same(spec[k], ref.get(k)) for k in ("列", "筛选", "取数")):
                info["结果"] = "源记录缺失或已变"
                pending.append(key + " 重新核对来源与摘录")
                continue
            meta["原始记录"] = ref
        elif {"列","筛选","取数"}.intersection(spec):
            info["结果"] = "待核原始列"
            pending.append(key + " 缺指定列的原始记录")
            continue
        facts[key] = dict(数值=json.dumps(bounds), 单位=meta["单位"], 含义="原始观测区间", 依据=meta)
        if key in specs:
            obs[key] = bounds
        info.update(结果="核得读数" if key in specs else "新增观测，须核实关系", 区间=bounds)
    conflict = sync_conflict(facts, obs, plan)
    if conflict:
        trace.append(dict(任务="核对同次观测", 结果=conflict))
        pending.append(conflict)
        obs = {}
    return facts, obs, trace, pending


def anchors(root, plan, blocked, facts, pending, old, revised):
    items = list(plan["模型"].get("依据", []))
    if plan.get("引用关系"):
        items.append({**plan["引用关系"], "用途": "候选模型及适用条件"})
    keys = []
    for i, src in enumerate(items, 1):
        key = "关系依据" + str(i)
        keys.append(key)
        file = local(root, src["原件"])
        scope = {field: plan.get(field) for field in ("对象","工况","研究量")}
        scope["窗口"] = next(iter(plan["模型"]["通道"].values()))["窗口"]
        wrong = [k for k, v in scope.items() if k in src and not claims.same(src[k], v)]
        if wrong:
            pending.append(key + " 关系适用条件不符 " + "、".join(wrong))
            continue
        before = old.get(key, {}).get("依据", {})
        stamp = src.get("摘要") or (None if revised else before.get("摘要"))
        if key in blocked or not file.is_file():
            pending.append(key + " 撤回或缺失")
            continue
        mark = digest(file)
        if stamp and mark != stamp:
            pending.append(key + " 已变，复核后修订关系")
            continue
        if "短引" in src:
            quote = text(src["短引"])
            if file.read_text(encoding="utf-8-sig").count(quote) != 1:
                pending.append(key + " 原文定位不唯一")
                continue
        elif not src.get("摘要"):
            raise ValueError("关系来源须有唯一短引或预存摘要")
        if digest(file) != mark:
            raise ValueError("读取关系原件时版本发生变化")
        src["摘要"] = mark
        ref = dict(来源=src["原件"], 原件=src["原件"], 摘要=mark, 窗口="关系适用条件", 等级="模型前提")
        facts[key] = dict(数值=text(src["用途"]), 单位="前提", 含义=src.get("短引", "已登记依据"),
                          依据=basis(plan, ref))
    return keys


def reconsider(plan, report, extra):
    """用残差反推共同偏移的必要区间。只能形成待检验的假说。"""
    ideas = []
    if report["判断"] or not report.get("依赖"):
        return ideas
    for rule in plan["判据"]:
        key = rule["指标"]
        if key not in report["主张"]:
            continue
        raw = json.loads(report["主张"][key]["数值"])
        residuals = {h: m.combine({"实": 1, "理": -1}, {"实": raw, "理": pred})
                     for h, pred in rule["预测"].items()}
        if any(v[0] <= 0 <= v[1] for v in residuals.values()):
            continue
        tests = {}
        for k, record in extra.items():
            if all(claims.same(rule[f], record["依据"][f]) for f in ("单位", "窗口", "等级")):
                offset = json.loads(record["数值"])
                tests[k] = [h for h, value in residuals.items() if not apart(offset, value)]
        ideas.append(dict(观测=key, 单位=rule["单位"], 若有共同加性分量则需=residuals,
                          候选量与必要区间相交=tests, 待核="独立核对参考系、方向和测量方程，再用新记录检验"))
    return ideas


def extend(root, plan, blocked, report):
    extra = {k: f for k, f in sources(plan).items() if k not in {r["指标"] for r in plan["判据"]}}
    if not extra:
        if report["方法"]["知识"]["可用"] and report["方法"]["工具"]["可用"]:
            ideas = reconsider(plan, report, {})
            if ideas:
                report["补问"] = ideas
        return
    facts, _, trace, pending = read(root, plan, extra, {}, blocked)
    report["主张"].update(facts)
    report["取证经过"].extend(trace)
    report["待补证"].extend(pending)
    if report["方法"]["知识"]["可用"] and report["方法"]["工具"]["可用"]:
        report["补问"] = reconsider(plan, report, facts)
    report["未归类"] = list(extra)
    report["交付达到"] = False
    report["待补证"].append("核实新增量与原研究对象的关系，现有预测保持原判")


def contribution(plan, report, measured=None):
    """整组撤去同源观测后重判，区分改判、定量约束和重复印证。只检验原工况。"""
    if SUMMARY not in report.get("主张", {}) or not isinstance(report["判断"], list):
        return
    facts = report["主张"]
    model = plan.get("模型")
    if model:
        pred = report["预测"]
        labels = list(next(iter(pred.values())))
        keys = list(measured)
        target = plan.get("研究量") or next(iter(pred))
    else:
        rules = {r["指标"]: r["预测"] for r in plan["判据"] if r["指标"] in facts}
        labels = list(next(iter(rules.values())))
        keys = list(rules)
        target = plan.get("研究量")
    groups = {}
    for k in keys:
        basis = facts[k]["依据"]
        origin = basis.get("原始记录", {}).get("摘要", basis["摘要"])
        groups.setdefault(origin, []).append(k)
    answer = report["判断"]
    details = []
    for group in groups.values():
        other = sorted(set(keys)-set(group))
        quantitative = None
        if model:
            left = {k: measured[k] for k in other}
            possible = {h: m.compatible(model, left, {k:v[h] for k,v in pred.items()}) for h in labels}
            if None in possible.values():
                details.append(dict(同源组=group, 作用="重算超限"))
                continue
            remaining = [h for h in labels if possible[h]]
            if target in facts:
                estimates = m.domains(model, report["测法"], left).get(target, [])
                if not estimates:
                    quantitative = "失去该量的独立反演"
                else:
                    bounds = [max(v["区间"][0] for v in estimates), min(v["区间"][1] for v in estimates)]
                    if bounds != json.loads(facts[target]["数值"]):
                        quantitative = {"区间放宽至": bounds}
        else:
            remaining = [h for h in labels if all(not apart(json.loads(facts[k]["数值"]), rules[k][h])
                                                   for k in other)]
        revived = [h for h in remaining if h not in answer]
        effect = "解释取舍改变" if revived else "量值约束改变" if quantitative else "本次判断不变"
        details.append(dict(同源组=group, 作用=effect, 去组后相容=remaining, 重新相容=revived,
                            量值变化=quantitative, 剩余观测=other))
    report["证据作用"] = dict(工况=plan["工况"], 对应量=target, 保留=answer, 逐组复算=details)


def conclude(plan, report, model, paths, measured, anchors_used, first, prior):
    facts, deps = report["主张"], report["依赖"]
    pred = m.predictions(model)
    labels = list(next(iter(pred.values())))
    domains = m.domains(model, paths, measured)
    version = hash_data(state_version(model))
    report.update(预测=pred, 测法=paths, 模型版本=version,
                  模型条件={k: v["定义"] for k, v in model["量"].items()})
    old = prior.get("核读", {})
    # 同一版的未取数记录只能证明本地程序的先后顺序。
    frozen = old.get("预登记轮次") if old.get("模型版本") == version else None
    if not measured:
        if not first and not frozen and not old.get("主张") and not prior.get("已知编号"):
            frozen = prior.get("轮次", 0) + 1
        report.update(预登记轮次=frozen, 检验性质="待核读数", 待设计=(paths, labels))
        return
    report.update(预登记轮次=frozen, 检验性质="本地先登记后核读" if frozen else "已有材料回查")
    shared = dict(模型版本=version, 窗口=next(iter(model["通道"].values()))["窗口"],
                  来源="、".join(measured), 等级="声明关系与区间约束下的推断")
    ready = m.compatible(model, measured, {})
    if ready is not True:
        report["待补证"].append("观测方程与通道记录不相容，先核对同一时段的独立量" if ready is False
                               else "联合可行域计算超限，拆分测区复核")
        report["取证经过"].append(dict(任务="反查测量关系", 结果="未通过，保留原始记录"))
        return
    for key, formulas in domains.items():
        combined = [max(v["区间"][0] for v in formulas), min(v["区间"][1] for v in formulas)]
        used = sorted(set(k for v in formulas for k in v["权重"])) + anchors_used
        deps[key] = used
        ref = dict(shared, 换算=formulas, 来源="、".join(used),
                   来源版本={k: facts[k]["依据"]["摘要"] for k in used})
        facts[key] = dict(数值=json.dumps(interval(combined)), 单位=model["量"][key]["单位"],
                          含义=model["量"][key]["定义"], 依据=basis(plan, ref))
    active = labels[:]
    taken = {}
    ranked = sorted(measured, key=lambda k: (-sum(k in p["权重"] and p["量"] in pred for p in paths),
                                               model["通道"][k].get("代价", 1)))
    for key in ranked:
        bounds = measured[key]
        taken[key] = bounds
        check = {h: m.compatible(model, taken, {k: v[h] for k, v in pred.items()}) for h in active}
        active = [h for h in active if check[h] is not False]
        report["取证经过"].append(dict(任务="联立已取通道并补查" + key, 核后=active[:], 结果=check))
        if any(value is None for value in check.values()):
            report["待补证"].append("线性约束求解超过计算预算，需复核联合约束")
            return
    if not active:
        report["待补证"].append("测量方程仍相容，原有解释均失效。回查共同前提并构造新预测")
    elif len(active) > 1:
        report["待补证"].append(UNRESOLVED)
    report.update(判断=active, 交付达到=len(active) == 1 and not report["待补证"])
    if len(active) > 1:
        examples = {h: {} for h in active}
        for h in active:
            m.compatible(model, measured, {k: v[h] for k, v in pred.items()}, witness=examples[h])
        report["相容状态示例"] = examples
    report["预测检验"] = {h: ("相容" if h in active else "反驳") for h in labels}
    if len(active) > 1:
        report["待设计"] = (paths, active)
    deps[SUMMARY] = list(measured) + list(domains) + anchors_used
    shared["来源版本"] = {k: facts[k]["依据"]["摘要"] for k in [*measured, *anchors_used]}
    facts[SUMMARY] = dict(数值="、".join(active) or "均不相容", 单位="类别",
                          含义="给定模型和误差区间下联立各观测，保留未被排除的解释", 依据=basis(plan, shared))


def study(root, plan, blocked, previous, change, method):
    model = plan.get("模型")
    if model:
        m.validate(model)
        if plan.get("研究量") and plan["研究量"] not in m.predictions(model):
            raise ValueError("研究量应对应可比较的预测，不能只给出干扰项")
    sensors = model["通道"] if model else {}
    files = sources(plan)
    if not plan.get("对象") or not plan.get("工况"):
        return dict(主张={}, 依赖={}, 判断=[], 交付达到=False, 取证经过=[],
                    待补证=["界定同一对象与工况后再比较"], 方法=method)
    facts, obs, trace, missing = read(root, plan, files, sensors, blocked)
    report = dict(主张=facts, 依赖={}, 取证经过=trace, 待补证=[], 判断=[], 交付达到=False, 方法=method)
    pending = report["待补证"]
    if not model:
        report.update(未归类=list(files), 识别对象={k: plan[k] for k in ("对象", "工况") if k in plan})
        pending.extend(missing)
        pending.append("限定可比的对象、工况和研究量，查找有依据的解释及其不同预测")
        return report
    unused = sorted(set(files) - set(sensors))
    if unused:
        report.update(未归类=unused)
        pending.append("确认未归类观测是否提供反例 " + "、".join(unused))
    keys = anchors(root, plan, blocked, facts, pending, previous.get("核读", {}).get("主张", {}), "修订" in change)
    if not all(k in facts for k in keys):
        return report
    report["前提来源"] = "已定位的关系前提" if keys else "本题提出的候选关系"
    if any(not method[k]["可用"] for k in ("知识", "工具")):
        report.update(判断="暂缓解释")
        pending.extend(method[k]["原因"] for k in ("知识", "工具") if not method[k]["可用"])
        return report
    # 没有列为原件的通道是设计候选。已经承诺核查的材料不能因初判有利而略去。
    pending.extend(issue for issue in missing if not issue.startswith("补查") or issue[2:] in files)
    paths = list(m.formulas(model))
    m.history.integrate(plan, report, paths)
    initial = bool("修订" in change or previous.get("已知编号"))
    conclude(plan, report, model, paths, obs, keys, initial, previous)
    contribution(plan, report, obs)
    probe(root, plan, blocked, report, previous)
    if not obs:
        pending.append("按可识别的最小通道组合补查同一对象与工况")
    return report


def next_tasks(plan, report, agendas):
    available = set(report["主张"]) - set(report["依赖"])
    choices = {}
    predictions = report.get("预测", {})
    for rule in report.get("测法", []):
        key = rule["量"]
        if key in available or key not in predictions or key in report["主张"]:
            continue
        gaps = set(rule["权重"]) - available
        if gaps:
            choices.setdefault(key, set()).add(frozenset(gaps))
    tasks = []
    for key, options in choices.items():
        minimal = sorted((sorted(g) for g in options if not any(s < g for s in options)), key=lambda v: (len(v), v))
        tasks.append(dict(任务="补齐可识别的测量组合", 待求量=key, 可选最小补测组=minimal,
                          前提="同工况、同参考约定和同一窗口", 改判依据=predictions[key]))
    for test in report.get("补问", []):
        tasks.append(dict(任务="查共同偏移的独立来源", 待求量=test["观测"],
                          前提=test["待核"], 改判依据=test["若有共同加性分量则需"]))
    for v in agendas:
        tasks.append(dict(任务=v, 前提="本轮核读", 原问=plan["原问"]))
    return tasks


def reflect(plan, report, previous, notes):
    report["取证经过"][:0] = notes
    previous_report = previous.get("核读", {})
    if "初判" in previous_report:
        report["初判"] = previous_report["初判"]
    elif previous_report:
        report["初判"] = dict(判断=previous_report["判断"], 原问=plan["原问"], 轮次=previous.get("轮次", 1))
    refs = {}
    for key, fact in report["主张"].items():
        source = fact["依据"]
        if source.get("原件") and key not in report["依赖"]:
            origin = source.get("原始记录", {}).get("摘要", source["摘要"])
            refs.setdefault(origin, []).append(key)
    missing = [n for n in notes if n.get("待查") or n.get("结果") == "缺原件"]
    if missing:
        report["待补证"].append("核对未纳入的同名记录或缺件")
        report["交付达到"] = False
    design = report.get("干预设计", {})
    best = design.get("可预约")
    agendas = list(dict.fromkeys(report["待补证"]))
    if best:
        agendas.append("按授权核对排期 " + best["行动"] + "，观测" + "、".join(best["测点"]))
    if design and not best:
        agendas.append("复核备选测法的区间重叠、布置和执行限制")
    report["反思"] = dict(问题=dict(原问=plan["原问"], 补问=plan.get("补问") or report.get("补问", []),
                                 仍缺=report.get("未归类", [])),
                           方法=report.get("预测检验", report.get("记录预测复核", report["判断"])),
                           证据=dict(同源分组=list(refs.values()), 查漏=missing),
                           评价=dict(预测之外的交付=report["交付达到"], 未完成=agendas))
    report["后续任务"] = next_tasks(plan, report, agendas) if not report["交付达到"] else []
    facts = report["主张"]
    covered = set(sources(plan)) | set(intervention_files(plan))
    if covered:
        report["反思"]["评价"].update(输入数=len(covered), 已定位数=len(covered.intersection(facts)),
                                       未定位=sorted(covered-set(facts)))
    if previous_report and previous_report["判断"] != report["判断"]:
        report["改判"] = dict(上轮=previous_report["判断"], 本轮=report["判断"],
                            变化依据=sorted(k for k in set(previous_report["主张"]) | set(facts)
                                       if not claims.same(previous_report["主张"].get(k), facts.get(k))))
    report["保留条件"] = {k: plan[k] for k in ("对象", "工况", "研究量", "夹心墙板归档", "截至") if k in plan}
    if "模型" in plan:
        first = next(iter(plan["模型"]["通道"].values()))
        report["保留条件"].update({k: first[k] for k in ("窗口", "等级")})
        for kind in ("控制", "历程"):
            if plan["模型"].get(kind):
                report["保留条件"][kind] = plan["模型"][kind]

def intervention_files(plan):
    return {text(name) + "/" + text(key): path for name, detail in plan.get("干预", {}).items()
            for key, path in detail.get("记录", {}).items()}


def probe(root, plan, blocked, report, previous):
    """已有的干预资料逐工况检验。只有明示跨水平共用解释时才交叉排除。"""
    if not intervention_files(plan) or "模型版本" not in report:
        return
    model = plan["模型"]
    control = model.get("历程") or model.get("控制")
    if not control:
        raise ValueError("条件复核须明确控制量、范围和响应关系")
    labels = list(next(iter(report["预测"].values())))
    current = list(report["判断"] if SUMMARY in report["主张"] else labels)
    if not current:
        return
    facts, deps = report["主张"], report["依赖"]
    pending, trace = report["待补证"], report["取证经过"]
    common = plan.get("共用解释")
    if common:
        text(common["依据"])
        if not isinstance(common["保持"], list) or not all(text(v) for v in common["保持"]) or not common["保持"]:
            raise ValueError("给出跨工况仍成立的前提和不变量")
    checked, tests = [], {}
    paths = report["测法"]
    used = set(f["依据"].get("摘要") for f in facts.values())
    baseline = report["判断"]
    if SUMMARY in facts:
        report["原工况判断"] = baseline
    for name, detail in plan["干预"].items():
        if not detail.get("记录"):
            continue
        prefix = name + "/"
        if ("/" in name or any("/" in k or prefix+k in facts for k in detail["记录"])
                or set(detail["记录"]) - set(model["通道"])):
            raise ValueError("补查的工况和通道编号须能唯一定位")
        level = detail["水平"]
        pred = m.predictions(model, level)
        setting = text(detail["复核工况"])
        if setting == plan["工况"] or level == control["基准"]:
            raise ValueError("不同水平和不同工况须分开核读")
        plan2 = dict(plan, 工况=setting, 复核水平=level)
        excluded = {k[len(prefix):] for k in blocked if k.startswith(prefix)}
        wanted = {k: model["通道"][k] for k in detail["记录"]}
        raw, obs, steps, missing = read(root, plan2, detail["记录"], wanted, excluded)
        trace.extend(dict(v, 行动=name) for v in steps)
        for k, item in raw.items():
            mark = item["依据"]["摘要"]
            if mark in used:
                missing.append(k + " 重复原件")
            used.add(mark)
            facts[prefix+k] = item
        if missing or not obs or m.compatible(model, obs, {}) is not True:
            pending.extend(prefix+v for v in (missing or ["重查观测方程"]))
            continue
        compatible = {h: m.compatible(model, obs, {k: v[h] for k, v in pred.items()}) for h in labels}
        if any(v is None for v in compatible.values()):
            pending.append(prefix+"联合求解超限")
            continue
        alive = [h for h, ok in compatible.items() if ok]
        title = prefix+SUMMARY
        ordered = [prefix+k for k in obs]
        refs = ordered + [k for k in facts if k.startswith("关系依据")]
        history = previous.get("核读", {})
        old = [o for o in history.get("干预设计", {}).get("备选", []) if o["行动"] == name
               and o["水平"] == level and claims.same(o["预测"], pred)]
        earlier = history.get("干预核查", {}).get(name, {})
        kind = "已有材料回查"
        if history.get("模型版本") == report["模型版本"]:
            if earlier and claims.same(earlier["预测"], pred) and earlier["水平"] == level:
                kind = earlier["性质"]
            elif old and not previous.get("任务书", {}).get("干预", {}).get(name, {}).get("记录"):
                kind = "本地先登记后核读"
        tests[name] = dict(预测=pred, 水平=level, 工况=setting, 相容=alive, 性质=kind,
                           推得区间=m.domains(model, paths, obs))
        trace.append(dict(任务="按干预前关系另核" + name, 条件=setting, 核后=alive, 结果=kind))
        deps[title] = refs
        ref = basis(plan2, dict(来源="、".join(ordered), 等级="按控制量响应关系核查",
                           窗口=next(iter(wanted.values()))["窗口"], 水平=level, 模型版本=report["模型版本"],
                           来源版本={k: facts[k]["依据"]["摘要"] for k in refs}))
        facts[title] = dict(数值="、".join(alive) or "均不相容", 单位="类别", 含义="该干预水平相容的解释", 依据=ref)
        checked.append(title)
        if common:
            current = [h for h in current if h in alive]
    report["干预核查"] = tests
    if not common or not checked or SUMMARY not in facts:
        if pending:
            report["交付达到"] = False
        return
    key = "跨工况相容解释"
    deps[key] = [SUMMARY] + checked
    ref = basis(plan, dict(来源="、".join(deps[key]), 等级="限定共用前提下联合核查", 保持=common,
                      窗口={k: facts[k]["依据"]["窗口"] for k in deps[key]},
                      依据版本={k: hash_data(facts[k]) for k in deps[key]}))
    facts[key] = dict(数值="、".join(current) or "均不相容", 单位="类别", 含义="各工况相容解释的交集", 依据=ref)
    report.update(原工况判断=baseline, 判断=current)
    if len(current) < 2:
        report.pop("待设计", None)
        pending[:] = [s for s in pending if s != UNRESOLVED]
        if not current:
            pending.append("各工况没有共同解释，先复核跨水平不变量和控制量响应")
    else:
        report["待设计"] = (paths, current)
    report["交付达到"] = len(current) == 1 and not pending
