"""Search the local figure atlas without running browser code or contacting external services."""
from __future__ import annotations

import json
from pathlib import Path
import unicodedata

ATLAS = Path(__file__).resolve().parents[1] / "references/figures/atlas/index.html"


def load():
    html = ATLAS.read_text(encoding="utf-8")
    _, tag, tail = html.partition('<script type="application/json" id="bundle">')
    body, end, _ = tail.partition("</script>")
    if not tag or not end:
        raise ValueError("图元库不完整，请检查 references/figures/atlas/index.html")
    return json.loads(body)


def norm(s):
    return unicodedata.normalize("NFKC", s).casefold().strip()


def match_rows(db, name, context):
    query = norm(name)
    words = query.split()
    hints = norm(context).split()
    ranks = {"研究图元": 0, "案例": 1, "场景": 2, "工程制图": 3}
    matches = []
    for i, (key, kind, title, alias, facts, scope, role, refs, group) in enumerate(db["rows"]):
        labels = norm(" ".join([key, title, alias]))
        scenes = [db["scenes"][s] for s in scope.split()]
        roles = [db["roles"][r][0] for r in role.split()]
        text = norm(
            " ".join(
                [
                    kind,
                    scope,
                    refs,
                    group,
                    *roles,
                    *(s[0] + " " + s[1] for s in scenes),
                    *facts.values(),
                ]
            )
        )
        if query and query == norm(key):
            if any(hint not in labels and hint not in text for hint in hints):
                return []
            return [db["rows"][i]]
        if any(w not in labels and w not in text for w in words + hints):
            continue
        if query and query in (norm(title), *norm(alias).split("·")):
            rank = 1
        elif words and all(w in labels for w in words):
            rank = 2
        else:
            rank = 3
        matches.append((rank, ranks.get(kind, 4), len(title), i))
    return [db["rows"][i] for *_, i in sorted(matches)]


def describe(db, row, index, details):
    key, kind, title, alias, facts, scope, role, refs, group = row
    result = {"编号": key, "名称": title, "类型": kind}
    if alias:
        result["别名或分类"] = alias
    result["场景"] = " / ".join(s + " " + db["scenes"][s][1] for s in scope.split())
    for field, value in facts.items():
        if field not in result:
            result[field] = value
        elif value != result[field] and field != "场景":
            result["原表" + field] = value
    if kind == "研究图元":
        scene = db["scenes"][scope]
        method = db["roles"][role]
        result.update(空间基准=method[1], 可调部分=method[2], 适用条件=scene[5])
        trial = db["item_trials"].get(key)
        if trial:
            result.update(本项失效推演=trial["失效推演"], 纠正与复核=trial["纠正与复核"])
        direct = [n for n in db["links"].get(key, []) if index[n][1] == "案例"]
        if direct:
            result["直接案例"] = "、".join(direct)
            n = "例." + db["primary_cases"][key]
            case = index[n][4]
            result["首例"] = f"{n} · {case['取材']} · {case['主题']}"
            result["例中结果"] = case["结果"]
            result["复核与边界"] = case["复核与边界"]
        if details:
            result["易混对读"] = db["distinctions"].get(key, [])
    if kind == "场景" or (kind == "研究图元" and details):
        scene = db["scenes"][scope]
        result.update(场景布置=scene[4], 适用条件=scene[5], 场景失效推演=scene[6], 场景复核=scene[7])
        result["联查"] = [
            question + "　" + "、".join(index[k][2] for k in ids.split())
            for s, question, ids in db["units"]
            if scope == s and (kind == "场景" or key in ids.split())
        ]
    if kind == "案例":
        pages = db["case_pages"].get(facts["案例"], [])
        if pages:
            result["选例页码"] = "、".join(pages)
        if details and facts["案例"] in db["calculations"]:
            result["复算"] = db["calculations"][facts["案例"]]
    if refs:
        result["依据"] = refs
    if details:
        sources = refs.split()
        sources.extend(x for r in role.split() for x in db["roles"][r][7].split())
        result["资料与方法"] = {
            k: " · ".join(x for x in db["refs"][k] if x) for k in dict.fromkeys(sources)
        }
    return {k: v for k, v in result.items() if v}


def search(db, name="", context="", details=False, limit=8):
    if not (name or context):
        return {
            "学科与场景数": {
                domain: sum(s[0] == domain for s in db["scenes"].values())
                for domain in dict.fromkeys(s[0] for s in db["scenes"].values())
            }
        }
    rows = match_rows(db, name, context)
    index = {r[0]: r for r in db["rows"]}
    return {"命中": len(rows), "结果": [describe(db, r, index, details) for r in rows[:limit]]}


def run(args):
    data = search(load(), args.name or "", args.context, args.details)
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    elif "学科与场景数" in data:
        for name, n in data["学科与场景数"].items():
            print(name, n)
    elif not data["命中"]:
        print("未找到符合条件的条目。请核对图元名称或专业范围。")
    else:
        print(f"命中 {data['命中']} 条，显示 {len(data['结果'])} 条。可用编号或 --context 缩小范围。")
        for row in data["结果"]:
            print()
            for k, v in row.items():
                if isinstance(v, dict):
                    print(k)
                    for code, ref in v.items():
                        print("  ", code, ref)
                elif isinstance(v, list):
                    for entry in v:
                        print(k, "　".join(entry.values()) if isinstance(entry, dict) else entry)
                else:
                    print(k, v)
