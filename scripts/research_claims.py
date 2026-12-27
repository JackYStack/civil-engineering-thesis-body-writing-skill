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
    return {"引用": uses, "依赖": deepcopy(current.get("依赖", {}))}


def affected_ids(source, uses, draft, current, withdrawn):
    """A missing or withdrawn input invalidates derived claims, not other sources."""
    old = {k for use in uses.values() for k in obj(use, "论断编号")}
    graph = {}
    for data in (draft, current):
        links = data.get("依赖", {})
        if not isinstance(links, dict):
            raise ValueError("依赖须按论断编号给出")
        for key, refs in links.items():
            if (not isinstance(refs, list) or not key.strip()
                    or not all(isinstance(r, str) and r.strip() for r in refs)):
                raise ValueError("每项依赖须给出上游论断编号数组")
            graph.setdefault(key, set()).update(refs)
    known = set(source) | old | set(graph)
    known.update(k for refs in graph.values() for k in refs)
    if set(withdrawn) - known:
        raise ValueError("撤回编号在本次主张和旧引用中均不存在")
    invalid = set(withdrawn) | {k for k in known if missing(source.get(k))}
    pending = set(graph)
    while pending:
        ready = {k for k in pending if not graph[k] & pending}
        if not ready:
            raise ValueError("论断依据出现循环，须回到独立原件核查")
        invalid.update(k for k in ready if graph[k] & invalid)
        pending -= ready
    return invalid


def compare(current, draft, withdrawn=()):
    # Keep the received uses intact. Rechecking a rejected item must not turn it into a pass.
    source = obj(current, "原件核读结果").get("主张")
    if not isinstance(source, dict):
        raise ValueError("缺本次主张")
    uses = obj(obj(draft, "对照文件").get("引用"), "引用位置")
    invalid = affected_ids(source, uses, draft, current, withdrawn)
    affected, passed = {}, {}
    for position, use in uses.items():
        for key, old in use.items():
            new = source.get(key)
            errors = missing(new) or missing(old)
            if key in withdrawn:
                errors = ["依据已撤回"]
            elif key in invalid and not errors:
                errors = ["上游依据缺失或撤回"]
            elif not errors:
                errors = sorted(k for k in new.keys() | old.keys()
                                if k not in new or k not in old or not same(new[k], old[k]))
            if errors:
                affected.setdefault(position, {})[key] = errors
            else:
                passed.setdefault(position, []).append(key)
    return {"引用": uses, "依赖": draft.get("依赖", current.get("依赖", {})),
            "可沿用": passed, "待更正": affected,
            "核对范围": "逐项对照已登记引用与提供的核读结果。原件真实性、文字含义与采纳另核。"}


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
    args = parser.parse_args()
    try:
        if args.应有 and not args.对照:
            raise ValueError("--应有 仅用于 --对照")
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
            result = compare(current, draft, args.撤回)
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
