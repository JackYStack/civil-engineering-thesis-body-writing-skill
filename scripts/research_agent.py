"""Research Agent. 项目内的证据核对、主动补查与逐版接手。只读原件。"""
import argparse
from copy import deepcopy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import NamedTemporaryFile

import research_claims as claims
import research_methods as methods
import research_design as actions
import research_inquiry as inquiry
import research_outputs as outputs
from contextlib import contextmanager
from research_io import SUMMARY, apart, digest, interval, local, text, valid_id

HERE = Path(__file__).resolve().parent


def discriminate(root, plan, suspended, *, interpret=True):
    """按仍相容的解释重新计算下一项观测的区分能力。观测包含误差包络。"""
    choices = plan["判据"]
    if not isinstance(choices, list) or not choices:
        raise ValueError("区分解释需要事前判据")
    hypotheses = list(choices[0]["预测"])
    if len(hypotheses) < 2 or not all(text(h) for h in hypotheses):
        raise ValueError("请给出竞争解释")
    meta = {k: text(plan[k]) for k in ("对象", "工况")}
    todo = {}
    for rule in choices:
        key = text(rule["指标"])
        if key == SUMMARY or key in todo or set(rule["预测"]) != set(hypotheses):
            raise ValueError("每个观测量应唯一，且各解释均有预测")
        for pair in rule["预测"].values():
            interval(pair)
        interval(rule["窗口"])
        text(rule["单位"])
        text(rule["等级"])
        if type(rule.get("代价", 1)) is not int or rule.get("代价", 1) < 0:
            raise ValueError("代价应为非负整数")
        todo[key] = rule

    remaining, readings, trace, pending = hypotheses[:], {}, [], []
    def score(k):
        rule = todo[k]
        pred = rule["预测"]
        if not interpret:
            return (0, rule.get("代价", 1))
        pairs = sum(apart(pred[a], pred[b]) for i, a in enumerate(remaining)
                    for b in remaining[i+1:])
        return (-pairs, rule.get("代价", 1))

    # 已用原件也要重查。某一项支持不能遮住另一项反证。
    while todo:
        key = min(todo, key=score)
        pairs = -score(key)[0]
        rule = todo.pop(key)
        action = dict(任务="核查" + key, 可分辨解释对=pairs, 核前=remaining[:])
        trace.append(action)
        if key in suspended:
            action["结果"] = "已撤回，不参与判别"
            pending.append(key + "待重新取证")
            continue
        if not rule.get("资料") or not local(root, rule["资料"]).is_file():
            action["结果"] = "缺原件"
            pending.append(f"补取{key}，按{rule['单位']}和原窗口复核")
            continue
        path = local(root, rule["资料"])
        signature = digest(path)
        item = claims.load(path)
        if digest(path) != signature:
            raise ValueError("取证期间原件发生变化")
        expected = {**meta, **{k: rule[k] for k in ("指标", "单位", "等级", "窗口")}}
        for name in ("参考系", "方向", "零点", "批次", "位置", "尺度", "试件编号", "加载事件"):
            if name in rule:
                expected[name] = rule[name]
        bad = [k for k, v in expected.items() if not claims.same(v, item.get(k))]
        if bad:
            action["结果"] = "条件不符，未采用"
            pending.append(key + "需复核" + "、".join(bad))
            continue
        bounds = interval(item["区间"])
        basis = {**expected, "来源": text(item["来源"]), "原件": rule["资料"], "摘要": signature}
        for tag in ("批次", "加载事件", "试件编号"):
            if tag in item:
                basis[tag] = text(item[tag])
        if "原始记录" in item or {"列","筛选","取数"}.intersection(rule):
            ref = inquiry.original(root, item["原始记录"], bounds) if "原始记录" in item else None
            if not ref or any(k in rule and not claims.same(rule[k], ref.get(k)) for k in ("列", "筛选", "取数")):
                pending.append(key + " 复核原始记录与摘录")
                action["结果"] = "原始位置或数值不符"
                continue
            basis["原始记录"] = ref
        readings[key] = dict(数值=json.dumps(bounds, ensure_ascii=False), 单位=rule["单位"],
                             含义=key + "的观测区间", 依据=basis)
        if not interpret:
            action.update(区间=bounds, 结果="仅保留原始观测")
            continue
        remaining = [h for h in remaining if not apart(bounds, rule["预测"][h])]
        action.update(区间=bounds, 核后=remaining[:],
                      结果="两种或更多解释仍相容" if len(remaining)>1 else
                      "复核其余证据是否矛盾" if remaining else "原有解释均与记录冲突")
    conflict = inquiry.sync_conflict(readings, readings, plan)
    if conflict:
        pending.append(conflict)
    if not interpret or conflict:
        return dict(主张=readings, 依赖={}, 取证经过=trace, 待补证=pending, 判断="暂缓解释", 交付达到=False)
    if not remaining:
        pending.append("回查共同前提、对象和观测误差，修订假设后另作预测")
    elif len(remaining) > 1 and not pending:
        pending.append("现有区间重叠，寻找可分离解释的其他观测或更高分辨率原件")
    elif len(remaining) == 1 and pending:
        pending.append("还有预定观测未核，当前只保留条件判断")
    dependencies = {}
    if readings:
        refs = list(readings)
        scope = dict(meta, 来源="、".join(refs), 等级="基于区间相容性的推断",
                     窗口={k: readings[k]["依据"]["窗口"] for k in refs},
                     来源版本={k: readings[k]["依据"]["摘要"] for k in refs})
        readings[SUMMARY] = dict(数值="、".join(remaining) or "均不相容", 单位="类别",
                                 含义="仅在给定候选与观测误差内比较", 依据=scope)
        dependencies[SUMMARY] = refs
    return dict(主张=readings, 依赖=dependencies, 取证经过=trace, 待补证=pending,
                判断=remaining if readings else [], 交付达到=len(remaining)==1 and not pending)


def channels(root, plan, suspended):
    """末帧、历程和实物是三个不同问题。新资料不加载课题封存答案。"""
    store = root / ".research-agent" / "methods.json"
    cmd = [sys.executable, "-B", "-X", "utf8", str(HERE / "pcsp.py"), "--methods", str(store)]
    archive = plan.get("夹心墙板归档")
    if archive is not None:
        if "资料" in plan or set(archive) != {"边距","约束","步长"}:
            raise ValueError("归档须指定边距、约束和步长，不能同时指定新记录")
        cmd += ["--project", str(root), "evidence"]
        for name, value in archive.items():
            cmd.extend(["--" + name, str(value)])
    else:
        cmd += ["evidence", "--资料", str(local(root, plan["资料"])), "--编号", text(plan["编号"])]
    cmd += ["--目标", plan["目标"], "--原问", plan["原问"]]
    if "截至" in plan:
        cmd += ["--截至", str(plan["截至"])]
    if "原预测" in plan:
        cmd += ["--原预测", text(plan["原预测"])]

    def read(*args):
        proc = subprocess.run([*cmd, *args], capture_output=True, encoding="utf-8", timeout=60)
        if proc.returncode:
            raise ValueError((proc.stderr or proc.stdout).strip().splitlines()[-1])
        return json.loads(proc.stdout)

    trace, pending = [], []
    try:
        report = read("--仅终点")
    except (ValueError, FileNotFoundError) as err:
        return dict(主张={}, 依赖={}, 取证经过=[dict(任务="核对指定原件", 结果=str(err))],
                    判断="输入待复核", 交付达到=False, 待补证=[str(err)])
    trace.append(dict(任务="判断单个终点能否辨认首达顺序", 结果=report["单个终点"]))
    goal = plan["目标"]
    if goal != "终点可辨性":
        try:
            detail = read()
            if detail["依据"]["摘要"] != report["依据"]["摘要"]:
                raise ValueError("核读期间原件改变，请按同一版本重查")
            report = detail
            result = "相关读数已撤回" if suspended.intersection({"A首达","B首达","首达差","记录顺序"}) else report.get("顺序", "待核")
            trace.append(dict(任务="补查同工况逐帧记录", 结果=result))
        except ValueError as err:
            trace.append(dict(任务="核查历程", 结果=str(err)))
            pending.append(str(err))
    reason = report.get("记录预测复核", "未登记")
    facts = report["主张"]
    judgment = report.get("顺序","未决")
    if goal == "终点可辨性":
        judgment = report["单个终点"]
    elif goal == "实物起裂":
        judgment = "实物起裂仍未决"
        pending.append(report["下一步"])
    elif not report["交付达到"] and not pending:
        pending.append(report.get("下一步","补查可区分先后的独立证据"))
    if (report.get("终点对照") == "反序" and not suspended.intersection(facts)
            and "记录顺序" in facts):
        again = read("--换序")
        if not claims.same(again["主张"], facts):
            raise ValueError("追查换序时读数已变，须重新核对")
        pair = again["换序区间"]
        if pair is None:
            raise ValueError("反序未被同一窗口的逐帧核查复现")
        basis = again["依据"]
        trace.append(dict(任务="反查首达后两点首次换序", 相邻坐标=pair, 单位=basis["坐标"],
                          结果="两处排序发生反转，固定正比例解释不成立"))
        facts["换序区间"] = dict(数值=json.dumps(pair), 单位=basis["坐标"],
                             含义="先达点领先后，另一点首次反超的相邻记录坐标",依据=basis)
        report["依赖"]["换序区间"] = ["记录顺序","A末值","B末值"]
    if reason == "反驳" and not suspended.intersection(facts):
        trace.append(dict(任务="追查原预测的前提", 结果="核对预测所用时窗、通道和排序依据，保留首次预测"))
    return dict(主张=facts, 依赖=report.get("依赖",{}), 判断=judgment,
                交付达到=report["交付达到"], 取证经过=trace, 待补证=pending,
                原预测=report.get("原预测"), 记录预测复核=reason,
                方法=methods.status(store, scope="入口" if archive is not None else "新记录"))

def positions(uses):
    for label, ref in uses.items():
        keys = ref["引用"]
        if (not isinstance(keys, list) or not keys or "=" in text(label)
                or len(set(keys)) != len(keys) or any("," in text(k) for k in keys)):
            raise ValueError("逐处给出成果位置和唯一的主张编号")
        yield label + "=" + ",".join(keys)


def check_outputs(root, plan, report, previous, change, suspended, restored):
    uses = plan.get("成果", {})
    updates = change.get("更新", [])
    if not isinstance(updates, list) or set(updates) - set(uses):
        raise ValueError("只更新已登记的成果位置")
    draft = previous.get("对照")
    if not uses:
        return None, {}, {}
    mismatched = set()
    if draft and updates:
        current = claims.compare(report, draft, change.get("撤回", []), restored=restored)
        mismatched = set(current["待更正"])
        draft = claims.refresh(report, current, list(positions({p:uses[p] for p in updates})))
    elif not draft:
        if not report["主张"]:
            return None, {}, {name: "原件不可核" for name in uses}
        draft = claims.select(report, list(positions(uses)))
        draft = claims.compare(report, draft, list(suspended))
    else:
        draft = claims.compare(report, draft, change.get("撤回", []), restored=restored)
    stamps = dict(previous.get("文件版本", {}))
    issues = {}
    checks = report["成果核对"] = {}
    for name, use in uses.items():
        checks[name] = {k: "待核" for k in use["引用"]}
        if name in draft["待更正"]:
            issues[name] = "引用待更正"
        absent = set(use["引用"]) - set(draft["引用"].get(name, {}))
        if absent:
            issues[name] = "漏登记" + "、".join(sorted(absent))
        if not use.get("文件"):
            issues.setdefault(name, "仅核登记值，尚未核对实际成果")
            continue
        path = local(root, use["文件"])
        if not path.is_file():
            issues[name] = "成果文件缺失"
            continue
        mark = digest(path)
        if "短引" in use or "核对" in use:
            try:
                checks[name], location = outputs.review(path, use, report)
                report.setdefault("文内定位", {})[name] = location
            except (OSError, ValueError, KeyError) as exc:
                issues[name] = str(exc)
                continue
            for key, status in checks[name].items():
                if status not in ("已核", "待核") or status == "待核" and key in use.get("核对", {}):
                    issues.setdefault(name, "实际内容需复核")
                    draft["待更正"].setdefault(name, {}).setdefault(key, []).append(status)
                    if key in draft["可沿用"].get(name, []):
                        draft["可沿用"][name].remove(key)
                        if not draft["可沿用"][name]:
                            del draft["可沿用"][name]
            if digest(path) != mark:
                raise ValueError("读取成果期间版本改变，请重新核对")
        if name in issues:
            continue
        if (name in updates and stamps.get(name) == mark
                and name in mismatched):
            raise ValueError(f"{name} 文件未变，请先核对并实际修订")
        if not previous or name in updates:
            stamps[name] = mark
        if stamps.get(name) != mark:
            issues[name] = "成果版本有变，需复核实际内容"
    return draft, stamps, issues


def tasks(root):
    for folder in sorted(local(root, ".research-agent/cases").glob("*")):
        if folder.is_dir() and not folder.is_symlink() and folder.resolve().is_relative_to(root):
            row = latest(folder)
            if row:
                yield row


def origins(plan):
    """记录原始文件、归档条件及通道。关系依据换了编号仍按文件传递。"""
    if plan["目标"] in ("区分解释", "研究"):
        refs = list(plan.get("模型", {}).get("依据", []))
        if plan.get("引用关系"):
            refs.append(plan["引用关系"])
        files = {**inquiry.sources(plan), **inquiry.intervention_files(plan)}
        result = {k: dict(文件=path, 对象=plan.get("对象"), 工况=plan.get("工况")) for k, path in files.items()}
        result.update({"关系依据" + str(i): dict(关系=r["原件"]) for i, r in enumerate(refs, 1)})
        return result
    return {}


def origin(plan, key):
    if plan["目标"] in ("区分解释", "研究"):
        return origins(plan).get(key)
    info = dict(通道=key, 截至=plan.get("截至"))
    if "夹心墙板归档" in plan:
        return dict(info, 归档=plan["夹心墙板归档"])
    return dict(info, 文件=plan["资料"], 编号=plan["编号"])


def frozen_origin(previous, key, copy_only):
    saved = previous.get("撤回来源", {}).get(key)
    if saved:
        return deepcopy(saved)
    source = origin(previous["任务书"], key)
    if not source:
        return None
    record = previous["核读"]["主张"].get(key, {}).get("依据", {})
    if not copy_only and "原始记录" in record:
        source["原始记录"] = record["原始记录"]
    elif not copy_only and record.get("原件") and source.get("文件"):
        source["原件摘要"] = record["摘要"]
    return source


def same_observation(root, old, new):
    """同一单元格可有多份摘录。另一列、另一行或仅撤回抄件时不牵连。"""
    if not old or not new or old.get("列") != new.get("列"):
        return False
    if old.get("列"):
        if old.get("取数") != new.get("取数"):
            return False
        if old.get("筛选") != new.get("筛选") and not (
                old.get("末行") and old.get("摘要") == new.get("摘要") and old["末行"] == new.get("末行")):
            return False
    elif old.get("位置") != new.get("位置"):
        return False
    return (old.get("摘要") == new.get("摘要")
            or local(root, old["原件"]) == local(root, new["原件"]))


def shared_holds(root, plan):
    def signature(item):
        if item:
            item = dict(item)
            item.pop("原始记录", None)
            item.pop("原件摘要", None)
            for field in ("关系", "文件"):
                if field in item:
                    item[field] = local(root, item[field])
        return item
    current = origins(plan)
    cache, copies = {}, {}

    def duplicate(prior, item):
        if not prior.get("原件摘要") or not item.get("文件") or item.get("对象") != prior.get("对象") or item.get("工况") != prior.get("工况"):
            return False
        path = local(root,item["文件"])
        if path not in copies:
            copies[path] = digest(path) if path.is_file() else None
        return copies[path] == prior["原件摘要"]

    def original_record(name, item):
        if not item or not item.get("文件") or name not in current:
            return None
        if name not in cache:
            try:
                data, _ = inquiry.load(root, item["文件"])
                link = data.get("原始记录")
                cache[name] = inquiry.original(root, link, interval(data["区间"])) if link else None
            except (OSError, ValueError, TypeError, KeyError):
                # 常规取证会把损坏或缺失的原件列为待查。
                cache[name] = None
        return cache[name]
    blocked = {}
    for row in tasks(root):
        if row["编号"] == plan["任务"]:
            continue
        for key in row["有效撤回"]:
            prior = row.get("撤回来源", {}).get(key) or origin(row["任务书"], key)
            if not prior:
                continue
            candidates = current or {key: origin(plan, key)}
            for name, item in candidates.items():
                if (signature(prior) == signature(item) or duplicate(prior, item) or
                        ("原始记录" in prior and same_observation(root, prior["原始记录"], original_record(name, item)))):
                    ids = blocked.setdefault(name, [])
                    if row["编号"] not in ids:
                        ids.append(row["编号"])
    return blocked


def audit(root):
    """Check all registered locations against current sources without editing manuscripts."""
    for last in tasks(root):
        try:
            row = advance(root,last,None,{})
            yield dict(任务=row["编号"], 依据轮次=last["轮次"], 判断=row["核读"]["判断"],
                       变更主张=row["变更主张"], 失效主张=row["失效主张"],
                       原判断=last["核读"]["判断"], 已用成果待补救=[k for k,v in row["成果处置"].items() if v.get("需补救")], 待补救=(row.get("履约") or {}).get("待补救", {}),
                       成果待复核=row["成果待复核"], 待补证=row["核读"]["待补证"])
        except (ValueError, OSError, TypeError, KeyError, subprocess.TimeoutExpired) as err:
            yield dict(任务=last["编号"], 核查中断=str(err))


def advance(root, previous, initial, change):
    plan = deepcopy(initial or previous["任务书"])
    valid_id(plan["任务"])
    text(plan["原问"])
    allowed = {"撤回","恢复","更新","补证","补查","界定","成果","决定","说明","修订","反馈","委托变更",
               "交接","预约","取消","实况","履行","补救完成","依据轮次","成果处置","已使用","成果补救","仅撤转录"}
    if not isinstance(change, dict) or set(change) - allowed:
        raise ValueError("接续仅支持" + "、".join(sorted(allowed)) + "。更改原问应另立任务")
    if "依据轮次" in change and change["依据轮次"] != previous.get("轮次"):
        raise ValueError("任务已有新回执，请按当前轮次重查")
    notes = inquiry.prepare(root, plan, previous, change)
    store = local(root, ".research-agent/methods.json")
    recipe = methods.learned(store, plan) if plan["目标"] in ("研究", "区分解释") else None
    if recipe:
        plan["模型"] = recipe["模型"]
        plan["沿用"] = {k: v for k, v in recipe.items() if k != "模型"}
        notes.append(dict(任务="按对象、工况和待求量沿用已复验方法", 结果=plan["沿用"]))
    book = actions.context(plan, previous, change)
    if "成果" in change:
        for key, spec in change["成果"].items():
            old = plan.setdefault("成果", {}).get(key)
            if old and not set(old["引用"]).issubset(spec["引用"]):
                raise ValueError("不能用替换成果登记的方式删除旧引用")
            plan["成果"][key] = spec
    known = set(previous.get("有效撤回",[]))
    withdrawn = change.get("撤回",[])
    if not isinstance(withdrawn, list) or set(withdrawn) - set(previous.get("已知编号",[])):
        raise ValueError("撤回须列出本任务先前已核的主张号")
    if (SUMMARY in withdrawn or "跨工况相容解释" in withdrawn
            or any(k.endswith("/" + SUMMARY) or k in plan.get("模型", {}).get("量", {}) for k in withdrawn)):
        raise ValueError("撤回对应的原始观测，或用决定暂缓、退回相容解释")
    restored = {}
    for key, proof in change.get("恢复",{}).items():
        if key not in known or key in withdrawn:
            raise ValueError("只可恢复此前撤回的主张")
        mark = digest(local(root, proof["原件"]))
        restored[key] = text(proof["依据"]) + " / " + proof["原件"] + " / " + mark
    suspended = (known | set(withdrawn)) - set(restored)
    copy_only = change.get("仅撤转录", [])
    if not isinstance(copy_only, list) or set(copy_only) - set(withdrawn):
        raise ValueError("仅撤转录须指明本轮确有抄录错误的撤回项")
    frozen = {k: frozen_origin(previous, k, k in copy_only) for k in suspended}
    external = shared_holds(root,plan)
    if set(restored).intersection(external):
        raise ValueError("同源证据仍有撤回，请先由原任务核实")
    blocked = suspended | set(external)
    goal = plan["目标"]
    if goal in ("区分解释", "研究"):
        kind = (methods.HISTORY if "历程" in plan.get("模型", {}) else
                methods.LINEAR if plan.get("模型") else methods.INTERVAL)
        method = methods.status(store, kind, plan.get("对象"), plan=plan)
        if plan.get("模型") or not plan.get("判据"):
            report = inquiry.study(root, plan, blocked, previous, change, method)
        elif not method["工具"]["可用"]:
            report = dict(主张={},依赖={},取证经过=[],判断="暂不调用",交付达到=False,
                          待补证=[method["工具"]["原因"]])
        elif not method["知识"]["可用"]:
            report = discriminate(root, plan, blocked, interpret=False)
            report["待补证"].append(method["知识"]["原因"])
        else:
            report = discriminate(root, plan, blocked)
        report["方法"] = method
        if plan.get("判据") and not plan.get("模型"):
            inquiry.contribution(plan, report)
            inquiry.extend(root, plan, blocked, report)
            if (plan.get("知识库") and report.get("依赖") and report["判断"] == []
                    and "修订" not in change):
                interim = dict(核读=deepcopy(report), 轮次=previous.get("轮次", 0)+1)
                notes.extend(inquiry.prepare(root, plan, interim, {}, after_test=True))
                if plan.get("模型"):
                    kind = methods.HISTORY if "历程" in plan["模型"] else methods.LINEAR
                    method = methods.status(store, kind, plan.get("对象"), plan=plan)
                    notes += report["取证经过"]
                    external = shared_holds(root, plan)
                    blocked = suspended | set(external)
                    report = inquiry.study(root, plan, blocked, interim, change, method)
                    report["初判"] = dict(判断=[], 原问=plan["原问"], 判据=plan["原判据"],
                                            取证经过=interim["核读"]["取证经过"])
        primary = {SUMMARY, "跨工况相容解释"}
    elif goal in ("首达顺序", "终点可辨性", "实物起裂"):
        report = channels(root, plan, blocked)
        primary = {"A末值","B末值"} if goal=="终点可辨性" else {"A首达","B首达","首达差","记录顺序"}
    else:
        raise ValueError("目标须为研究、区分解释、首达顺序、终点可辨性或实物起裂")
    facts = report["主张"]
    for key in restored:
        if key not in facts:
            raise ValueError("缺重新核读的主张 " + key)
        basis = facts[key]["依据"]
        source = basis.get("原件") or plan.get("资料") or basis.get("来源")
        proof_file = change["恢复"][key]["原件"]
        original_ref = (previous.get("撤回来源", {}).get(key) or {}).get("原始记录")
        if original_ref and not same_observation(root, original_ref, basis.get("原始记录")):
            raise ValueError("恢复必须回到原始观测位置，不能换一行或换一列")
        if key == SUMMARY or local(root, proof_file) != local(root, source):
            raise ValueError("须以本次核读的同一份原件恢复。相容解释应从原始观测重新判断")
        file = local(root, source)
        signature = digest(file) if basis.get("原件") else methods.digest(file)
        if signature != basis["摘要"] or not restored[key].endswith(digest(file)):
            raise ValueError("恢复核读期间来源变动")
    before = previous.get("核读",{}).get("主张",{})
    changed = sorted(k for k in set(before) | set(facts) if not claims.same(before.get(k), facts.get(k)))
    approved = dict(previous.get("决定", {}))
    for k in set(changed) | suspended:
        if k in approved:
            approved[k] = "待重审"
    for key, verdict in change.get("决定",{}).items():
        if key not in facts or verdict not in ("采纳读数","采纳推断","暂缓","退回"):
            raise ValueError("决定须对应本轮主张，分别登记采纳读数、采纳推断、暂缓或退回")
        inference = key == SUMMARY or key.endswith("/" + SUMMARY) or key == "跨工况相容解释"
        if (inference and verdict == "采纳读数") or (not inference and verdict == "采纳推断"):
            raise ValueError("相容性推断与原始读数应分别决定")
        approved[key] = verdict
    inactive = set(blocked)
    deps = {k: set(v) for k, v in previous.get("核读",{}).get("依赖",{}).items()}
    for source in (previous.get("撤回链", {}), report["依赖"]):
        for key, refs in source.items():
            deps.setdefault(key, set()).update(refs)
    for _ in range(len(deps)):
        inactive.update(k for k, v in deps.items() if inactive.intersection(v))
    hold_links = {k: sorted(v) for k, v in deps.items() if k in inactive}
    for key in inactive:
        if key in approved:
            approved[key] = "待重审"
    if any(inactive.intersection(plan["成果"][p]["引用"]) for p in change.get("更新",[]) if p in plan.get("成果",{})):
        raise ValueError("所选位置尚有撤回的上游依据")
    review, stamps, issues = check_outputs(root, plan, report, previous, change, suspended, restored)
    if plan.get("查找遗漏"):
        missing = report["漏登候选"] = outputs.omissions(root, plan, report)
        for item in missing:
            tag = item["文件"] + " " + item["主张"] + " " + str(item.get("行", ""))
            issues[tag] = item.get("待核", "回读同义表述")
            for p, ref in plan.get("成果", {}).items():
                if item["文件"] == ref.get("文件") and item["主张"] in ref["引用"]:
                    issues[p] = "该成果仍含待查引用"
    if review and external:
        for place, keys in list(review["可沿用"].items()):
            for key in inactive.intersection(keys):
                keys.remove(key)
                review["待更正"].setdefault(place,{})[key] = ["同源证据已撤回"]
                issues[place] = "同源证据已撤回"
            if not keys:
                del review["可沿用"][place]
    if external:
        report["待补证"].append("同源撤回须回到原任务复核 " + str(external))
    held = {k for k,v in approved.items() if v in ("暂缓","退回","待重审")}
    for _ in range(len(report["依赖"])):
        held.update(k for k, v in report["依赖"].items() if held.intersection(v))
    for place, required in plan.get("应查成果",{}).items():
        missing = set(required) - set(plan.get("成果",{}).get(place,{}).get("引用",[]))
        if missing:
            issues[place] = "应查成果漏登记 " + "、".join(sorted(missing))
    for name, entry in plan.get("成果",{}).items():
        if held.intersection(entry["引用"]):
            issues[name] = "研究者决定待处理"
    if primary & inactive:
        report.update(判断="相关依据撤回，判断待核", 交付达到=False)
        if "记录预测复核" in report:
            report["记录预测复核"] = "待核"
    if suspended:
        report["待补证"].append("核对撤回项及恢复依据 " + "、".join(sorted(suspended)))
    if not previous:
        changed = []
    report["判别达到"] = report["交付达到"]
    outputs.require(plan, report)
    if report["交付达到"] and plan.get("只求读数"):
        report.pop("待设计", None)
    calendar = []
    for other in tasks(root):
        if other["编号"] == plan["任务"]:
            continue
        for entry in (other.get("履约") or {}).get("预约", {}).values():
            other_plan = other["任务书"]
            name = entry.get("方法") or other["核读"].get("方法", {}).get("方法")
            if name:
                status = methods.status(store, name, other_plan.get("对象"), plan=other_plan)
                if any(not status[part]["可用"] for part in methods.PARTS):
                    continue
            calendar.append(entry)
    actions.schedule(plan, book, calendar, change, report, set(changed) | inactive | held)
    pending = {p: "实际内容尚待核实" for p, entries in report.get("成果核对", {}).items()
               if any(s != "已核" for s in entries.values())}
    publication = actions.publication(plan, previous, change, approved, stamps, pending | issues, set(changed) | inactive | held)
    inquiry.reflect(plan, report, previous, notes)
    if plan.get("成果") or plan.get("应查成果") or plan.get("查找遗漏"):
        report["成果复核完成"] = not (pending or issues)
        for place in sorted(pending.keys() | issues.keys()):
            report["后续任务"].append(dict(任务="核对实际成果", 位置=place, 原因=issues.get(place, pending.get(place))))
    report["工作取舍"] = actions.next_step(plan, previous, report, book, publication, approved, pending | issues)
    return dict(任务书=plan, 履约=book, 成果处置=publication, 核读=report, 编号=plan["任务"], 有效撤回=sorted(suspended), 撤回来源=frozen, 撤回链=hold_links,
                已知编号=sorted(set(previous.get("已知编号",[])) | set(facts)),
                同源撤回=external, 恢复依据=restored, 决定=approved, 变更主张=changed, 失效主张=sorted(inactive),
                对照=review, 文件版本=stamps, 成果待复核=issues, 本次操作=change)


def latest(folder):
    files = sorted(folder.glob("[0-9]" * 8 + ".json"))
    if not files:
        return {}
    last = claims.load(files[-1])
    if last["轮次"] != int(files[-1].stem) or last["编号"] != folder.name:
        raise ValueError("核对任务号与回执轮次")
    return last


def publish(folder, record):
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"{record['轮次']:08d}.json"
    raw = json.dumps(record, ensure_ascii=False, indent=2, allow_nan=False)
    with NamedTemporaryFile(dir=folder, delete=False) as stream:
        tmp = Path(stream.name)
        stream.write(raw.encode("utf-8"))
    try:
        # 仅发布完整文件。若另一位接手者已写入本轮，则拒绝覆盖。
        os.link(tmp, out)
    except FileExistsError as exc:
        raise ValueError("任务已有新回执，先核对当前版本") from exc
    finally:
        tmp.unlink(missing_ok=True)


def summary(row):
    receipt = row["核读"]
    review = row["对照"] or {}
    return dict(任务=row["编号"], 轮次=row["轮次"], 原问=row["任务书"]["原问"],
                目标=row["任务书"]["目标"], 判断=receipt["判断"], 研究目标达到=receipt["交付达到"],
                取证经过=receipt["取证经过"], 待补证=receipt["待补证"], 变更主张=row["变更主张"],
                同源撤回=row["同源撤回"], 有效撤回=row["有效撤回"], 失效主张=row["失效主张"], 决定=row["决定"],
                登记值可沿用=review.get("可沿用",{}), 成果待复核=row["成果待复核"],
                可核读数={k:v for k,v in receipt["主张"].items() if k not in row["失效主张"]},
                履约=row.get("履约"), 成果处置=row.get("成果处置", {}),
                **{k:receipt[k] for k in ("工作取舍","回程推导","证据作用","判别达到","交付核对","成果核对","成果复核完成","漏登候选","文内定位","方法","原预测","记录预测复核","反思","后续任务","保留条件","前提来源","初判","预测",
                   "模型条件","模型版本","测法","预测检验","补问","检验性质","干预设计","预登记轮次","未归类","原工况判断","干预核查","相容状态示例","改判")
                   if k in receipt})


@contextmanager
def transaction(root):
    """项目共用设备不能被两个同时接手的任务重复预订。"""
    folder = local(root, ".research-agent")
    folder.mkdir(parents=True, exist_ok=True)
    lock = folder / "cases.lock"
    try:
        lock.touch(exist_ok=False)
    except FileExistsError as err:
        raise ValueError(f"任务正在更新，核对 {lock} 后再接手") from err
    try:
        yield
    finally:
        lock.unlink()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=methods.default_path().parent.parent)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("compare", help="只读比较同一交付方案的必要性和投入，不登记或执行").add_argument("options")
    commands.add_parser("run", help="按原问和判据新建本地任务").add_argument("plan",type=Path)
    commands.add_parser("status", help="只查上次记录，不作本轮复核").add_argument("case")
    resume = commands.add_parser("resume", help="重读原件，补查后重新判断")
    resume.add_argument("case")
    resume.add_argument("--change", type=Path)
    commands.add_parser("audit", help="重读本项目已登记任务和成果，不写入")
    sub = commands.add_parser("method", help="项目方法的修订、迁移和复用")
    sub.add_argument("--method", dest="method")
    sub.add_argument("args", nargs=argparse.REMAINDER)
    # 让方法子命令自己处理 --method 等选项。
    args = parser.parse_args(argv)
    root = args.project.resolve(strict=True)
    if args.action == "method":
        if any(a.startswith("--methods") for a in args.args):
            parser.error("项目的方法位置由 --project 决定")
        options = ["--methods", str(local(root, ".research-agent/methods.json"))]
        if args.method:
            options.extend(["--method",args.method])
        return methods.main([*options, *args.args])
    try:
        if args.action == "compare":
            choice = actions.work_choice(claims.load(args.options))
            print(json.dumps(choice, ensure_ascii=False, indent=2))
            return 0
        if args.action == "audit":
            results = list(audit(root))
            print(json.dumps(results, ensure_ascii=False, indent=2))
            return int(any("核查中断" in r for r in results))
        plan = claims.load(args.plan) if args.action=="run" else None
        key = valid_id(plan["任务"] if plan else args.case)
        folder = local(root, ".research-agent/cases/" + key)
        previous = latest(folder)
        if (plan is None) != bool(previous):
            raise ValueError("已有任务请用 resume，尚无任务请用 run")
        if args.action == "status":
            print(json.dumps({"上次回执，当前请用 resume 核对":summary(previous)}, ensure_ascii=False, indent=2))
            return 0
        change = claims.load(args.change) if getattr(args,"change",None) else {}
        with transaction(root):
            if previous != latest(folder):
                raise ValueError("任务已有新回执，请重查后接手")
            result = advance(root, previous, plan, change)
            result.update(轮次=previous.get("轮次",0)+1, 知晓=datetime.now(timezone.utc).isoformat())
            publish(folder, result)
        print(json.dumps(summary(result), ensure_ascii=False, indent=2))
    except (ValueError, TypeError, KeyError, OSError, AttributeError, IndexError, OverflowError, subprocess.TimeoutExpired) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
