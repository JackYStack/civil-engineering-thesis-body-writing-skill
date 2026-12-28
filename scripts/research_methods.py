"""Research agent 项目方法记录。知识与工具分别停用、限缩和复验。"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

FIRST_PAIR = "first_pair@1"
INTERVAL = "interval@1"
LINEAR = "linear@1"
HISTORY = "history@1"
PARTS = ("知识", "工具")
SCOPES = ("入口", "保护层", "新记录")


def default_path(project=None):
    if project is not None:
        return Path(project).resolve() / ".research-agent" / "methods.json"
    here = Path.cwd()
    for parent in (here, *here.parents):
        if (parent / ".research-agent").is_dir() or (parent / ".git").exists():
            return default_path(parent)
    return default_path(here)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _read(path):
    if not path.exists():
        return []
    data = json.loads(path.read_bytes())
    if not isinstance(data, dict) or data.get("格式") != 1 or not isinstance(data.get("记录"), list):
        raise ValueError("项目方法记录格式不符，须核对原文件")
    for row in data["记录"]:
        if (not isinstance(row, dict) or not row.get("方法") or row.get("类别") not in PARTS
                or row.get("状态") not in ("限缩", "停用", "待复验", "已复验") or not row.get("原因")):
            raise ValueError("项目方法决定不完整")
    return data["记录"]


def _changed(files):
    for name, old in files.items():
        if not Path(name).is_file() or digest(name) != old:
            return f"{Path(name).name} 缺失或已改变，须重新复验"
    return None


def _decision(last, scope, plan=None):
    if not last:
        return dict(状态="沿用", 可用=True, 原因="无项目限制，仍按本次记录与原有条件核对")
    state, reason = last["状态"], last["原因"]
    scopes = last.get("范围", [])
    available = state in ("限缩", "已复验")
    if available:
        issue = _changed(last.get("依据", {}))
        if issue:
            state, reason, available = "待复验", issue, False
        elif scope not in scopes:
            reason, available = f'仅限{"、".join(scopes)}。{reason}', False
        elif plan is not None and last.get("判据版本") and last["判据版本"].get(scope) != _criterion(plan):
            reason, state, available = "对象、工况或判据与复验版本不同，须另行核对", "待复验", False
    return dict(状态=state, 可用=available, 范围=scopes, 原因=reason)


def status(path=None, method=FIRST_PAIR, scope=None, *, plan=None):
    """无记录不额外设限。已经限定适用范围时，需要当前任务的明确范围。"""
    rows = _read(Path(path) if path is not None else default_path())
    out = {"方法": method}
    for part in PARTS:
        last = next((r for r in reversed(rows) if r["方法"] == method and r["类别"] == part), None)
        out[part] = _decision(last, scope, plan)
    return out


def _text(value):
    if not value.strip():
        raise argparse.ArgumentTypeError("内容不可为空")
    return value.strip()


def _criterion(plan):
    """换一批读数仍须使用同一对象、工况和判据。资料路径不决定判据版本。"""
    if plan.get("模型"):
        from research_inquiry import state_version
        return dict(对象=plan["对象"], 工况=plan["工况"], 研究量=plan.get("研究量"),
                    模型=state_version(plan["模型"]))
    if not plan.get("判据"):
        return {}
    fields = ("指标", "单位", "窗口", "等级", "预测", "参考系", "方向", "零点", "批次", "位置", "尺度", "列", "筛选", "取数", "试件编号", "加载事件")
    rules = [{k: r[k] for k in fields if k in r} for r in plan["判据"]]
    return dict(对象=plan["对象"], 工况=plan["工况"], 判据=sorted(rules, key=lambda r: r["指标"]))


def learned(path, plan):
    """复用已经复验的关系和测法，不复用旧观测或旧回答。"""
    scope = plan.get("对象")
    if not scope or plan.get("模型") or plan.get("判据") or not plan.get("研究量"):
        return None
    rows = _read(Path(path))
    row = next((r for r in reversed(rows) if r["方法"] == LINEAR and r["类别"] == "知识"), None)
    if not row or not _decision(row, scope)["可用"]:
        return None
    version = row.get("判据版本", {}).get(scope)
    if (not version or version["工况"] != plan.get("工况")
            or plan["研究量"] != version["研究量"]):
        return None
    return dict(模型=version["模型"], 依据轮次=row["时间"], 方法=LINEAR)


def _linear_case(folder, plan, files, sample, check):
    """只对一个标量、独立可逆的通道组开放迁移。揭示时按端点枚举另算。"""
    from itertools import product
    from fractions import Fraction
    import research_inquiry as inquiry
    import research_model as linear
    from research_io import local
    if (not plan.get("模型") or plan.get("材料") or plan.get("判据") or plan.get("引用关系")
            or plan["模型"].get("依据")):
        raise ValueError("复验须给出独立的测量方程和本题观测，禁止借用外部资料或答案")
    model = plan["模型"]
    linear.validate(model)
    key = plan["研究量"]
    pred = linear.predictions(model)
    formulas = [f for f in linear.formulas(model) if f["量"] == key]
    if (list(pred) != [key] or len(formulas) != 1 or len(model["通道"]) > 10
            or set(formulas[0]["权重"]) != set(model["通道"])):
        raise ValueError("迁移核对仅限单一研究量和一组最小可识别通道")
    facts, obs, _, pending = inquiry.read(folder, plan, inquiry.sources(plan), model["通道"], set())
    if pending or set(obs) != set(facts) or set(obs) != set(model["通道"]):
        raise ValueError("复验通道不全、待归类或条件不符")
    for fact in facts.values():
        ref = fact["依据"]
        file = local(folder, ref["原件"])
        files[str(file)] = digest(file)
        sample["原件来源"].append(ref["来源"].strip())
        sample["观测摘要"].append(ref["摘要"])
        if "原始记录" in ref:
            raw = local(folder, ref["原始记录"]["原件"])
            files[str(raw)] = digest(raw)
            sample["观测摘要"].append(ref["原始记录"]["摘要"])
    if check:
        weights = formulas[0]["权重"]
        values = [sum(Fraction(weights[k])*Fraction(str(v)) for k, v in zip(obs, vector))
                  for vector in product(*obs.values())]
        bounds = [min(values), max(values)]
        def matches(spec):
            lo, hi = (spec.get("下界"), spec.get("上界")) if isinstance(spec, dict) else spec
            return ((lo is None or bounds[1] >= Fraction(str(lo)))
                    and (hi is None or bounds[0] <= Fraction(str(hi))))
        return sorted(h for h, spec in pred[key].items() if matches(spec))
    return sorted(h for h, spec in pred[key].items() if linear.compatible(model, obs, {key: spec}))


def _interval_cases(path, *, seen=None, versions=None, scopes=None, check=False, method=INTERVAL):
    import research_agent as engine
    path = path.resolve()
    files = {str(f): digest(f) for f in (path, Path(engine.__file__).resolve())}
    for name in ("research_methods.py", "research_io.py", "research_claims.py", "research_model.py", "research_inquiry.py"):
        program = Path(engine.__file__).resolve().with_name(name)
        files[str(program)] = digest(program)
    rows = json.loads(path.read_bytes())
    if not isinstance(rows, list) or not rows:
        raise ValueError("区间法须提供非空的材料列表")
    original = versions is None
    versions = {} if original else versions
    samples, predictions, groups, fixed, kept, old, kinds = [], {}, {}, [], [], {}, []
    fields = {"id", "任务书", "来源", "试件族", "基础设计"}
    for row in rows:
        if not isinstance(row, dict) or set(row) - fields - ({"旧答", "参照"} if original else {"属性"}):
            raise ValueError("首答材料中不能夹带旧答、参照或其它答案字段")
        key, plan = engine.text(row["id"]).strip(), row["任务书"]
        if key in predictions or plan.get("目标", "区分解释") not in ("研究", "区分解释") or bool(plan.get("模型")) != (method == LINEAR):
            raise ValueError("编号须唯一，任务须为区分解释")
        subject = plan["对象"]
        current = _criterion(plan)
        if original:
            versions.setdefault(subject, current)
        if versions.get(subject) != current:
            raise ValueError(f"{key} 的对象、工况或判据与修订版本不符")
        sample = {k: engine.text(row[k]).strip() for k in ("来源", "试件族", "基础设计")}
        sample.update(原件来源=[], 观测摘要=[])
        if method == LINEAR:
            groups[key] = subject
            rules = list(plan["模型"]["通道"].values())
            candidate = _linear_case(path.parent, plan, files, sample, check)
        else:
            report = engine.discriminate(path.parent, plan, set())
            rules = plan["判据"]
            if report["判断"] == "暂缓解释" or any(r["指标"] not in report["主张"] for r in rules):
                raise ValueError(f"{key} 资料不全或观测条件与判据不符")
            bounds = {}
            for rule in rules:
                fact = report["主张"][rule["指标"]]
                basis = fact["依据"]
                file = engine.local(path.parent, basis["原件"])
                if engine.digest(file) != basis["摘要"]:
                    raise ValueError("读数期间原件改变")
                files[str(file)] = digest(file)
                sample["原件来源"].append(basis["来源"].strip())
                sample["观测摘要"].append(basis["摘要"])
                if "原始记录" in basis:
                    raw = engine.local(path.parent, basis["原始记录"]["原件"])
                    files[str(raw)] = digest(raw)
                    sample["观测摘要"].append(basis["原始记录"]["摘要"])
                bounds[rule["指标"]] = json.loads(fact["数值"])
            groups[key] = subject
            candidate = sorted(report["判断"])
            if check:
                # 揭示后逐种解释取区间交集，独立核对首次剔除的结果。
                candidate = sorted(h for h in rules[0]["预测"] if all(
                    max(x[0], y[0]) <= min(x[1], y[1]) for x, y in
                    ((bounds[r["指标"]], r["预测"][h]) for r in rules)))
        predictions[key] = candidate
        if original:
            if (not isinstance(row["旧答"], list) or not isinstance(row["参照"], list)
                    or sorted(row["参照"]) != candidate):
                raise ValueError(f"{key} 的修订结果与参照不符")
            old[key] = row["旧答"]
            (kept if sorted(old[key]) == candidate else fixed).append(key)
        else:
            for other in (seen or []) + samples:
                if (any(sample[k] == other.get(k) for k in ("来源", "试件族", "基础设计"))
                        or any(set(sample[k]).intersection(other.get(k, [])) for k in ("原件来源", "观测摘要"))):
                    raise ValueError(f"{key} 来源、试件族、基础设计或观测与已有样本重合")
            declared = row.get("属性", "演练")
            match = {"实测": ("实测", "试验"), "有限元": ("有限元",)}.get(declared, ())
            valid = all(any(t in r["等级"] for t in match) and not any(
                t in r["等级"] for t in ("合成", "演练", "虚构")) for r in rules)
            kinds.append(declared if valid else "演练")
        samples.append(sample)
    result = dict(判据版本=versions, 依据=files, 样本=samples, 对象=groups)
    if original:
        scope = scopes or sorted(versions)
        if not fixed or not kept or set(scope) - versions.keys():
            raise ValueError("须有纠正的反例和应保留例，复验范围须在原例内")
        return dict(result, 原例=old, 修订答=predictions, 反例=fixed, 应保留例=kept, 范围=scope)
    real = all(k in ("实测", "有限元") for k in kinds)
    return dict(result, 首答=predictions, 属性=kinds, 输入=str(path),
                性质="按提供者标注的独立材料" if real else "演练")


def _interval_reveal(path, last):
    answers = json.loads(path.read_bytes())
    target = answers.get("答案") if isinstance(answers, dict) else None
    issue, reference = _changed(last["依据"]), {}
    if not issue:
        reference = _interval_cases(Path(last["输入"]), versions=last["判据版本"], check=True, method=last["方法"])["首答"]
        if not isinstance(target, dict) or not all(isinstance(v, list) and all(isinstance(x, str) for x in v)
                                                   for v in target.values()):
            issue = "需逐题提供相容解释列表"
        elif {k: sorted(v) for k, v in target.items()} != reference or last["首答"] != reference:
            issue = "首答、揭示答案与逐项区间复核不一致"
        elif last["性质"] == "演练":
            issue = "演练材料只作回归"
        elif answers.get("未预先揭示") is not True or any(not isinstance(answers.get(k), str)
                or not answers[k].strip() for k in ("独立复核人", "核对依据")):
            issue = "缺少独立核对依据或未预先揭示声明"
        else:
            for subject in last["范围"]:
                counts = [len(reference[k]) for k, group in last["对象"].items() if group == subject]
                if 1 not in counts or not any(n > 1 for n in counts):
                    issue = f"{subject} 须分别核对唯一相容和仍有多种相容解释的观测"
                    break
    expected = set(last["首答"])
    submitted = set(target) if isinstance(target, dict) else set()
    return dict(揭示=answers, 逐项复核=reference, 未通过原因=issue, 判据版本=last["判据版本"],
                覆盖核对=dict(原题数=len(expected), 缺题=sorted(expected-submitted), 增题=sorted(submitted-expected)))


def _step(args, history):
    action, part, method = args.action, args.part, args.method
    same = [r for r in history if r["方法"] == method and r["类别"] == part]
    last = same[-1] if same else None
    problem = {}
    if getattr(args,"case",None):
        import research_agent as agent
        folder = args.methods.parent if args.methods else default_path().parent
        source = agent.latest(folder / "cases" / agent.valid_id(args.case))
        if not source or source["核读"].get("方法",{}).get("方法") != method:
            raise ValueError("原任务未使用此版本的方法")
        question = source["任务书"]
        problem["问题出处"] = dict(任务=args.case, 轮次=source["轮次"], 原问=question["原问"],
                                  原判=source["核读"]["判断"], 变更主张=source["变更主张"])
    if action == "stop":
        return dict(状态="停用", 原因=args.reason, **problem)
    if action == "limit":
        if any(not _decision(last, s)["可用"] for s in args.scope):
            raise ValueError("限缩只能缩小现有适用范围。恢复或扩大范围须先修订并复验")
        proof = {k: last[k] for k in ("依据", "判据版本") if last and k in last}
        return dict(状态="限缩", 原因=args.reason, 范围=args.scope, **proof, **problem)
    if method == FIRST_PAIR:
        folder = str(Path(__file__).resolve().parent / "pcsp_research")
        if folder not in sys.path:
            sys.path.insert(0, folder)
        import capability
    elif method not in (INTERVAL, LINEAR):
        raise ValueError("可执行修订与复验的方法为 first_pair@1、interval@1、linear@1")
    if action == "revise":
        if not last:
            raise ValueError("须先用 stop 或 limit 登记错误及影响范围")
        if method in (INTERVAL, LINEAR):
            if args.archive:
                raise ValueError("区间法请用 --cases 提供原例")
            result = _interval_cases(args.cases, scopes=args.scope, method=method)
        else:
            result = capability.revision(args.archive, args.cases, args.original, part)
            result["范围"] = args.scope or ["新记录"]
        if method == LINEAR and last.get("问题出处"):
            issue = last["问题出处"]
            result["问题出处"] = issue
        return dict(状态="待复验", 原因="修订后须另取材料，先封存首答再揭示",
                    追因=args.cause, 修订=args.change, **result)
    if action == "predict":
        if not last or last["动作"] != "revise":
            raise ValueError("先修订并复查原例、反例和应保留例。已封存的首答不可覆盖")
        changed = _changed(last["依据"])
        if changed:
            raise ValueError(changed)
        seen = [case for row in history for case in row.get("样本", [])]
        result = (_interval_cases(args.input, seen=seen, versions=last["判据版本"], method=method)
                  if method in (INTERVAL, LINEAR) else capability.first_answer(args.input, part, seen))
        result["依据"].update(last["依据"])
        return dict(状态="待复验", 原因="首答已封存，待独立答案揭示", 范围=last["范围"], **result)
    if not last or last["动作"] != "predict":
        raise ValueError("没有待揭示的首答。复验失败后须重新追因、修订并更换材料")
    files = last["依据"]
    result = _interval_reveal(args.answers, last) if method in (INTERVAL, LINEAR) else capability.reveal(args.answers, last)
    issue = _changed(files) or result["未通过原因"]
    return dict(状态="停用" if issue else "已复验", 原因=issue or "首答与复查结果及提供的独立答案相符",
                范围=last["范围"], 依据={**files, str(args.answers.resolve()): digest(args.answers)}, **result)


def _append(path, args):
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = path.with_suffix(path.suffix + ".lock")
    try:
        lock.touch(exist_ok=False)
    except FileExistsError:
        raise ValueError(f"方法记录正在更新，请核对 {lock}") from None
    try:
        rows = _read(path)
        step = _step(args, rows)
        rows.append(dict(时间=datetime.now(timezone.utc).isoformat(), 方法=args.method,
                         类别=args.part, 动作=args.action, **step))
        with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            temp = Path(tmp.name)
        try:
            temp.write_text(json.dumps(dict(格式=1, 记录=rows), ensure_ascii=False, indent=2,
                                       allow_nan=False) + "\n", encoding="utf-8")
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
        return rows[-1]
    finally:
        lock.unlink()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--methods", type=Path, help="项目的 .research-agent/methods.json")
    p.add_argument("--method", type=_text, default=FIRST_PAIR, help="方法名@版本，默认 first_pair@1")
    sub = p.add_subparsers(dest="action", required=True)
    query = sub.add_parser("status", help="读取本项目决定")
    query.add_argument("--scope")
    query.add_argument("--history", action="store_true")
    for action, desc in (("stop", "登记错误并停用"), ("limit", "限缩适用范围"),
                         ("revise", "追因、修订并复核原例"), ("predict", "封存新材料的首次判断"),
                         ("verify", "揭示答案，复验通过后仅恢复指定范围")):
        cmd = sub.add_parser(action, help=desc)
        cmd.add_argument("--part", choices=PARTS, required=True)
        if action in ("stop", "limit"):
            cmd.add_argument("--reason", required=True, type=_text)
            cmd.add_argument("--case", help="保留在项目中发现方法问题的任务与轮次")
        if action in ("limit", "revise"):
            cmd.add_argument("--scope", action="append", required=action == "limit", type=_text)
        if action == "revise":
            cmd.add_argument("--cause", required=True, type=_text)
            cmd.add_argument("--change", required=True, type=_text)
            cmd.add_argument("--original", choices=("终点排序", "首帧照计"), default="终点排序")
            source = cmd.add_mutually_exclusive_group(required=True)
            source.add_argument("--archive", type=Path, help="按归档入口的八组历程复核，提供项目根目录")
            source.add_argument("--cases", type=Path, help="原例列表，含来源、试件族、基础设计和测点")
        if action == "predict":
            cmd.add_argument("--input", required=True, type=Path, help="新材料列表，每条另标属性")
        if action == "verify":
            cmd.add_argument("--answers", required=True, type=Path, help="独立复核人、核对依据、未预先揭示、答案")
    a = p.parse_args(argv)
    if not all(a.method.rpartition("@")[::2]):
        p.error("请用 方法名@版本 指定方法")
    path = a.methods.resolve() if a.methods else default_path()
    try:
        if a.action == "status":
            result = status(path, a.method, a.scope)
            if a.history:
                result["记录"] = [r for r in _read(path) if r["方法"] == a.method]
        else:
            if a.method == FIRST_PAIR and set(getattr(a, "scope", None) or []) - set(SCOPES):
                p.error("首达适用范围须为入口、保护层或新记录")
            result = _append(path, a)
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
        return int(a.action == "verify" and result["状态"] != "已复验")
    except (ValueError, TypeError, KeyError, OSError, OverflowError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
