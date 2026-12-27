"""Check registered claims or locate supplied excerpts in a clean draft. Read-only."""
import argparse
from copy import deepcopy
import json
import math
import sys
from pathlib import Path

from audit_numeric_consistency import unique_pairs, reject_constant


def obj(value, title):
    if not isinstance(value, dict) or not value or any(not k.strip() for k in value):
        raise ValueError(f"需要非空的{title}")
    return value


def missing(record):
    if not isinstance(record, dict):
        return ["缺少该项"]
    bad = []
    value = record.get("数值")
    if not ((type(value) in (int, float) and math.isfinite(value)) or
            (isinstance(value, str) and value.strip())):
        bad.append("数值")
    for key in ("单位", "含义"):
        if not isinstance(record.get(key), str) or not record[key].strip():
            bad.append(key)
    source = record.get("依据")
    if not isinstance(source, dict) or any(
        not isinstance(source.get(k), str) or not source[k].strip()
        for k in ("对象", "来源", "等级")
    ) or not source.get("窗口"):
        bad.append("依据")
    return bad


def same(x, y):
    if type(x) in (int, float):
        return type(y) in (int, float) and x == y
    if type(x) is not type(y):
        return False
    if isinstance(x, dict):
        return x.keys() == y.keys() and all(same(x[k], y[k]) for k in x)
    if isinstance(x, list):
        return len(x) == len(y) and all(same(a, b) for a, b in zip(x, y))
    return x == y


def links(data):
    graph = data.get("依赖", {})
    if not isinstance(graph, dict):
        raise ValueError("依赖须按论断编号给出")
    for key, refs in graph.items():
        if (not isinstance(refs, list) or not isinstance(key, str) or not key.strip()
                or not all(isinstance(r, str) and r.strip() for r in refs)):
            raise ValueError("每项依赖须给出上游论断编号数组")
    return graph


def inputs(claims, key, refs):
    return {r: claims.get(r) for r in [key, *refs]}


def select(current, specs):
    claims = obj(current.get("主张"), "核读结果")
    uses = {}
    for spec in specs:
        place, sep, items = spec.partition("=")
        keys = [s.strip() for s in items.split(",")]
        place = place.strip()
        if not sep or not place or place in uses or not all(keys) or len(keys) != len(set(keys)):
            raise ValueError("逐处指定不重复的位置=编号,编号")
        uses[place] = {k: deepcopy(claims.get(k)) for k in keys}
    graph = links(current)
    # Keep a result together with its inputs even when no location cites the inputs.
    snapshots = {k: inputs(claims, k, refs) for k, refs in graph.items()}
    return {"引用": uses, "依赖": deepcopy(graph), "上游快照": deepcopy(snapshots)}


def affected_ids(source, uses, draft, current, withdrawn):
    """Check each derivation before its consumers, including uncited intermediate values."""
    old = {k for use in uses.values() for k in obj(use, "论断编号")}
    before, after = dict(links(draft)), links(current)
    graph = {k: set(before.get(k, ())) | set(after.get(k, ())) for k in before.keys() | after.keys()}
    snapshots = draft.get("上游快照", {})
    if not isinstance(snapshots, dict):
        raise ValueError("上游快照须按论断编号给出")
    snapshots = dict(snapshots)
    known = set(source) | old | set(graph) | set(draft.get("有效撤回", ()))
    known.update(k for refs in graph.values() for k in refs)
    if withdrawn - known:
        raise ValueError("撤回编号在本次主张和旧引用中均不存在")
    invalid = withdrawn | {k for k in known if missing(source.get(k))}
    stale = set()
    pending = set(graph)
    while pending:
        ready = {k for k in pending if not graph[k] & pending}
        if not ready:
            raise ValueError("论断依据出现循环，须回到独立原件核查")
        for k in ready:
            refs = graph[k]
            if refs & invalid:
                invalid.add(k)
            saved = snapshots.get(k, {})
            if not isinstance(saved, dict):
                raise ValueError("上游快照须保留派生项和直接依据")
            # A changed input with the old result is a mixed revision. Equal results
            # need a new source or recomputation record in their evidence.
            changed = any(not same(saved.get(r), source.get(r)) for r in refs)
            old_result = (isinstance(saved.get(k), dict) and isinstance(source.get(k), dict)
                          and all(same(saved[k].get(f), source[k].get(f)) for f in ("数值", "依据")))
            missing_snapshot = k not in saved and (k in before or any(use.get(k) for use in uses.values()))
            if (refs & stale or set(before.get(k, ())) - set(after.get(k, ()))
                    or missing_snapshot or (changed and old_result)):
                stale.add(k)
            elif k not in invalid:
                # Track the latest verified inputs even if the manuscript is still
                # at an earlier revision. Never overwrite the registered uses.
                before[k] = after.get(k, [])
                snapshots[k] = inputs(source, k, before[k])
        pending -= ready
    return invalid, stale, before, snapshots


def compare(current, draft, withdrawn=(), *, restored=None):
    # Keep the received uses intact. Rechecking a rejected item must not turn it into a pass.
    source = obj(current, "原件核读结果").get("主张")
    if not isinstance(source, dict):
        raise ValueError("缺本次主张")
    uses = obj(obj(draft, "对照文件").get("引用"), "引用位置")
    previous = draft.get("有效撤回", [])
    if "有效撤回" not in draft:  # Earlier receipts only identified direct withdrawals in the errors.
        previous = [k for use in draft.get("待更正", {}).values() for k, errors in use.items()
                    if errors == ["依据已撤回"]]
    if (not isinstance(previous, list) or isinstance(withdrawn, str)
            or not all(isinstance(k, str) and k.strip() for k in previous)):
        raise ValueError("撤回须给出论断编号列表")
    withdrawn = set(withdrawn)
    restored = {} if restored is None else restored
    if (not isinstance(restored, dict) or restored.keys() - set(previous)
            or restored.keys() & withdrawn
            or not all(isinstance(v, str) and v.strip() for v in restored.values())):
        raise ValueError("仅可恢复已撤回且本轮未再撤回的编号，须逐项说明复核依据")
    active = (set(previous) | withdrawn) - restored.keys()
    invalid, stale, graph, snapshots = affected_ids(source, uses, draft, current, active)
    if restored.keys() & (invalid | stale):
        raise ValueError("恢复项仍缺有效依据或待重算")
    reasons = {k: v for k, v in draft.get("恢复依据", {}).items() if k not in active}
    reasons.update(restored)
    affected, passed = {}, {}
    for position, use in uses.items():
        for key, old in use.items():
            new = source.get(key)
            errors = missing(new) or missing(old)
            if key in active:
                errors = ["依据已撤回"]
            elif key in invalid and not errors:
                errors = ["上游依据缺失或撤回"]
            elif key in stale and not errors:
                errors = ["上游依据变更，须复核派生项"]
            elif not errors:
                errors = sorted(k for k in new.keys() | old.keys()
                                if k not in new or k not in old or not same(new[k], old[k]))
            if errors:
                affected.setdefault(position, {})[key] = errors
            else:
                passed.setdefault(position, []).append(key)
    return {"引用": deepcopy(uses), "依赖": deepcopy(graph), "上游快照": deepcopy(snapshots),
            "有效撤回": sorted(active), "恢复依据": reasons, "待重算": sorted(stale),
            "可沿用": passed, "待更正": affected,
            "核对范围": "逐项对照已登记引用与提供的核读结果。原件真实性、文字含义与采纳另核。"}


def refresh(current, draft, specs):
    """Register only the named, actually revised uses and recheck the entire draft."""
    update = select(current, specs)
    checked = compare(current, draft)
    for place, use in obj(update["引用"], "更新位置").items():
        stale = use.keys() & set(checked["待重算"])
        if stale:
            raise ValueError(f"{place} 仍待重算：{'、'.join(sorted(stale))}")
        checked["引用"].setdefault(place, {}).update(use)
    result = compare(current, checked)
    for place, use in update["引用"].items():
        blocked = use.keys() & result["待更正"].get(place, {}).keys()
        if blocked:
            raise ValueError(f"{place} 仍缺有效依据：{'、'.join(sorted(blocked))}")
    return result


def load(path):
    raw = sys.stdin.buffer.read() if path == "-" else Path(path).read_bytes()
    return obj(json.loads(raw, object_pairs_hook=unique_pairs, parse_constant=reject_constant,
                          parse_float=finite), "输入")


def finite(text):
    n = float(text)
    if not math.isfinite(n):
        raise ValueError("数值超出范围")
    return n


def locate(text, quotes):
    """Locate exact excerpts in a clean UTF-8 draft with blank-line paragraphs."""
    if not text.strip() or not quotes or any(not q.strip() for q in quotes):
        raise ValueError("需提供净稿和非空的原文短引")
    if len(set(quotes)) != len(quotes):
        raise ValueError("短引重复，改用能区分各处的上下文")
    section, paragraph, in_paragraph = "", 0, False
    found, errors = {}, {}
    for number, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        header, space, title = stripped.partition(" ")
        if space and header in ("#", "##", "###", "####", "#####", "######"):
            section, paragraph, in_paragraph = title.strip(), 0, False
            continue
        if not stripped:
            in_paragraph = False
            continue
        if not in_paragraph:
            in_paragraph = True
            paragraph += 1
        for quote in quotes:
            pos = line.find(quote)
            if pos < 0 or quote in errors:
                continue
            if quote in found or line.find(quote, pos + 1) >= 0:
                found.pop(quote, None)
                errors[quote] = "命中多处，请延长短引或分节核对"
            else:
                found[quote] = {"节": section, "段": paragraph, "行": number}
    for quote in quotes:
        if quote not in found and quote not in errors:
            errors[quote] = "正文未找到，请回看改写、删除或换行"
    return {"已定位": found, "待更正": errors,
            "核对范围": "仅核对所给单行短引。是否遗漏反例及其实际含义由作者或助手连读核实。"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="核读 JSON 或定位用净稿，- 表示标准输入")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--引用", action="append", help="位置=编号,编号，可重复")
    group.add_argument("--对照", help="原有引用 JSON")
    group.add_argument("--定位", action="append", help="净稿原文短引，可重复。以空行分段，可用 Markdown 标题")
    parser.add_argument("--应有", action="append", help="对照时另查预期的 位置=编号,编号，可重复")
    parser.add_argument("--撤回", action="append", default=[], help="已撤回的编号，可重复")
    parser.add_argument("--恢复", action="append", default=[], help="编号=复核依据，可重复")
    parser.add_argument("--更新", action="append", help="已实际改写的位置=编号,编号，可重复")
    args = parser.parse_args()
    try:
        if (args.应有 or args.恢复 or args.更新) and not args.对照:
            raise ValueError("--应有、--恢复、--更新 仅用于 --对照")
        if args.定位:
            if args.撤回:
                raise ValueError("--定位 不能与 --撤回 同用")
            raw = sys.stdin.buffer.read() if args.source == "-" else Path(args.source).read_bytes()
            result = locate(raw.decode("utf-8-sig"), args.定位)
        else:
            if args.source == args.对照 == "-":
                raise ValueError("两个输入不能共用标准输入")
            current = load(args.source)
            draft = load(args.对照) if args.对照 else select(current, args.引用)
            restored = {}
            for spec in args.恢复:
                key, _, reason = spec.partition("=")
                if key.strip() in restored:
                    raise ValueError("恢复编号重复")
                restored[key.strip()] = reason.strip()
            result = compare(current, draft, args.撤回, restored=restored)
            if args.更新:
                result = refresh(current, result, args.更新)
            if args.应有:
                expected = select(current, args.应有)["引用"]
                for position, use in expected.items():
                    for key in use.keys() - result["引用"].get(position, {}).keys():
                        result["待更正"].setdefault(position, {})[key] = ["应有引用未登记"]
                result["核对范围"] += "另核对显式列出的应有引用。"
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
        return 1 if result["待更正"] else 0
    except (OSError, ValueError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
