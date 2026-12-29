"""Offline, name-based figure lookup. The registry contains no project paths or figure data."""
from __future__ import annotations

import argparse
import ast
from collections import defaultdict
from functools import lru_cache
import json
from pathlib import Path
import re
import unicodedata
from urllib.parse import urlsplit

LIB = Path(__file__).resolve().parents[1] / "references" / "figures"
QUALIFIED = re.compile(
    r"((?:第[一二三四五六七八九十\d]+[行列幅组]|本[图幅]|该图|子图内|图内|最早|最晚|左上|左下|右上|右下|[a-z]{1,6}\d+[a-z]?)(?:的)?)(.{2,})"
)


def read(name):
    return json.loads((LIB / f"{name}.json").read_text(encoding="utf-8"))


def normalize(word):
    # Preserve spelling variants that actually distinguish objects, e.g. Axis / Axes.
    return re.sub(r"[\s_\-–—·]+", "", unicodedata.normalize("NFKC", word).casefold())


def labels(item):
    """Names for lookup only. Keep inferred plurals out of the cited vocabulary."""
    for label in (item["name"], item["en"], *item["alias"]):
        yield label
        # Limit inflection to known count nouns. Axis / Axes is context-sensitive.
        if re.search(
            r"(?i)\b(?:point|marker|line|arrow|label|bar|source|layer|node|edge|frame|title|subtitle|tick|text|unit|cell|symbol|curve|legend|panel|view|image|scale|field|vector|path|element|border|circle|rectangle|chart|plot|diagram|projection|map|plane|grid|object|font|column|table|block|model|colour|color|value|region|limit|annotation|contour|angle|dimension)$",
            label,
        ):
            yield label + "s"


@lru_cache(maxsize=1)
def registry():
    groups, sources, links, lessons = map(read, ("terms", "sources", "links", "lessons"))
    by_name, keys, contexts = {}, defaultdict(list), {}
    for group in groups:
        title = group["group"]
        if title in contexts:
            raise ValueError(f"重复主题 {title}")
        contexts[title] = [normalize(s) for s in group["context"].split()]
        for item in group["terms"]:
            name = item["name"]
            if name in by_name:
                raise ValueError(f"重名词条 {name}")
            by_name[name] = {**item, "group": title}
            for label in labels(item):
                key = normalize(label)
                if key and name not in keys[key]:
                    keys[key].append(name)
    return by_name, keys, contexts, sources, links, lessons


def audit():
    by_name, keys, contexts, sources, links, lessons = registry()

    def require(ok, obj):
        if not ok:
            raise ValueError(f"图元资料不完整或引用失效 {obj}")

    def valid_url(url):
        u = urlsplit(url)
        return u.scheme == "https" and u.hostname and not u.username and not u.password

    used = set()
    for code, source in sources.items():
        require(
            all(source.get(k) for k in ("kind", "title", "at", "scope", "url"))
            and valid_url(source["url"]),
            code,
        )
    for name, t in by_name.items():
        require(
            all(t.get(k) for k in ("name", "en", "definition", "check", "kind", "group", "refs")),
            name,
        )
        require(set(t["refs"]) <= sources.keys(), name)
        require(any(sources[r]["kind"] not in ("题录", "专著目录") for r in t["refs"]), name)
        used.update(t["refs"])
        require(name in keys[normalize(name)] and name in keys[normalize(t["en"])], name)
    require(used == sources.keys(), sorted(sources.keys() - used))
    for row in links + lessons:
        names = row["terms"]
        require(names and len(names) == len(set(names)) and set(names) <= by_name.keys(), names)
    for row in lessons:
        require(row.get("files") and row.get("observation") and row.get("choice"), row["skill"])
        for f in row["files"]:
            require(
                valid_url(f["url"]) and re.fullmatch(r"[0-9a-f]{64}", f["sha256"]), row["skill"]
            )
            require(
                f["lines"]
                and all(
                    re.fullmatch(r"[1-9]\d*(-[1-9]\d*)?", s)
                    and int(s.split("-")[-1]) >= int(s.split("-")[0])
                    for s in f["lines"]
                ),
                row["skill"],
            )
    require(len({r["skill"] for r in lessons}) == len(lessons), "重复技能")
    require(len({r["topic"] for r in links}) == len(links), "重复联查")
    for row in links:
        if "call" in row:
            module, fun = row["call"].split(".")
            require(re.fullmatch(r"figure_[a-z_]+", module) and row["scope"], row)
            path = Path(__file__).with_name(module + ".py")
            require(
                any(
                    isinstance(n, ast.FunctionDef) and n.name == fun
                    for n in ast.parse(path.read_text(encoding="utf8")).body
                ),
                row["call"],
            )
    return {
        "groups": len(contexts),
        "terms": len(by_name),
        "sources": len(used),
        "skills": len(lessons),
        "skill_files": sum(len(r["files"]) for r in lessons),
        "links": len(links),
        "routines": sum("call" in row for row in links),
        "ambiguous_names": sum(len(v) > 1 for v in keys.values()),
    }


def lookup(word, context="", *, include=False):
    """Return all exact senses. Broad text search yields suggestions, never an inferred edit."""
    by_name, keys, contexts, sources, links, lessons = registry()
    q, hint = normalize(word), normalize(context)
    qualifier = ""
    if q and q not in keys:
        # Retain qualified labels (e.g. a panel position or series id). Do not
        # strip arbitrary prefixes or infer a new concept from a single character.
        m = QUALIFIED.fullmatch(q)
        if m and m[2] in keys:
            qualifier, q = m.groups()
            hint += qualifier
    exact = bool(q and q in keys)
    names = list(keys.get(q, ()))
    if not names and len(q) > 1:
        names = list(
            dict.fromkeys(name for label, found in keys.items() if q in label for name in found)
        )

    def score(name):
        title = by_name[name]["group"]
        item = by_name[name]
        direct = max((len(s) for s in item.get("cues", []) if normalize(s) in hint), default=0)
        domain = max(
            (len(s) for s in contexts[title] + [normalize(title)] if s and s in hint and s != q),
            default=0,
        )
        return 100 * direct + domain

    names.sort(key=lambda n: (-score(n), normalize(n) != q))
    results = []
    for name in names:
        item = {**by_name[name]}
        related = [b for b in links if name in b["terms"]]
        item["also"] = list(dict.fromkeys(n for b in related for n in b["terms"] if n != name))
        item["routines"] = [
            {k: b[k] for k in ("topic", "call", "scope")} for b in related if "call" in b
        ]
        if include:
            item["sources"] = {ref: sources[ref] for ref in item["refs"]}
            item["lessons"] = [r for r in lessons if name in r["terms"]]
        results.append(item)
    status = (
        ("ambiguous" if len(names) > 1 else "match")
        if exact
        else ("related" if names else "unknown")
    )
    return {
        "status": status,
        "query": word,
        "context": context,
        "qualifier": qualifier,
        "matches": results,
    }


def read_guide(path):
    """Read this skill's JSON or offline name diagram, never execute page scripts."""
    path = Path(path)
    text = path.read_text(encoding="utf-8-sig")
    if path.suffix.casefold() not in (".html", ".htm"):
        return json.loads(text)
    from math import isfinite
    import xml.etree.ElementTree as et

    pages = []

    # figure_elements.write_guide produces self-contained SVG sections. Only
    # consume the rendered labels and centres, not markup outside those sections.
    def part(element, tag, name):
        node = element.find(f"{tag}[@class='{name}']")
        if node is None:
            raise ValueError("名称图缺少 " + name)
        return node

    sections = re.finditer(r'<section id="(p[0-9]+)">(<svg\b[^>]*>.*?</svg>)</section>', text, re.S)
    for section in sections:
        svg = et.fromstring(section[2])
        ref = part(svg, "text", "tag").text
        title = part(svg, "text", "title").text
        if not ref or not title:
            raise ValueError("缺少图号或图名")
        items = []
        vx, vy, w, h = map(float, svg.attrib["viewBox"].split())
        image = svg.find("image")
        if image is None or not all(map(isfinite, (vx, vy, w, h))) or min(w, h) <= 0:
            raise ValueError("名称图缺少有效的图幅范围")
        x, y, width, height = [float(image.attrib[n]) for n in ("x", "y", "width", "height")]
        if not all(map(isfinite, (x, y, width, height))) or min(width, height) <= 0:
            raise ValueError("名称图缺少有效的原图范围")
        for pin in svg.findall("g[@class='pin']"):
            circle = part(pin, "circle", "end")
            u, v = (float(circle.attrib[k]) for k in ("cx", "cy"))
            if not (x - 1e-6 <= u <= x + width + 1e-6 and y - 1e-6 <= v <= y + height + 1e-6):
                raise ValueError(f"{ref} 的指认点超出原图")
            name = part(pin, "text", "term").text
            desc = part(pin, "text", "desc").text
            if not name or not desc or pin.get("data-name") != f"{ref}的{name}":
                raise ValueError(f"{ref} 的指认信息不一致")
            items.append(
                dict(
                    name=name,
                    explain=desc,
                    number=part(pin, "text", "num").text,
                    xy=[(u - x) / width, (v - y) / height],
                )
            )
        if not items:
            raise ValueError(f"{ref} 缺少指认点")
        pages.append(
            dict(
                file=path.name + "#" + section[1],
                ref=ref,
                title=title,
                items=items,
                xy_basis="原图左上角为原点，向右、向下为正，宽和高各为 1",
            )
        )
    if not pages or len(pages) != text.count('<section id="p'):
        raise ValueError("仅可读取 figure_elements 生成的完整名称图，或改用元素定位 JSON。")
    return pages


def identify_guide(pages, word="", context=""):
    """Locate the original object first. Resolve its graphical role separately."""
    answer = []
    q = normalize(word)
    hint = normalize(context)
    for page in pages:
        ref = page.get("ref") or page["file"]
        for i, item in enumerate(page["items"], 1):
            name = item["name"]
            full = normalize(ref + "的" + name)
            key = normalize(name)
            requested = normalize(item.get("term", name))
            if q and q not in full and q not in requested:
                continue
            text = " ".join(
                (ref, page.get("context", ""), page.get("title", ""), item.get("explain", ""))
            )
            if hint and hint not in normalize(text):
                continue
            response = lookup(item.get("term", name), text)
            answer.append(
                {
                    "ref": ref,
                    "file": page["file"],
                    "number": item.get("number", f"{i:02}"),
                    "name": name,
                    "explain": item.get("explain", ""),
                    "location": "exact" if not q or q in (key, full, requested) else "partial",
                    "xy": item["xy"],
                    "xy_basis": page.get("xy_basis", "按源清单坐标"),
                    "status": response["status"],
                    "qualifier": response["qualifier"],
                    "terms": [t["name"] for t in response["matches"]],
                }
            )
    return sorted(answer, key=lambda x: x["location"] != "exact")


def describe(data, details=False):
    status = data["status"]
    if status == "unknown":
        return "尚未收录。先凭原图、源对象和专业出处认定对象。"
    lines = []
    if data.get("qualifier"):
        lines.append("保留限定　" + data["query"])
    if status == "ambiguous":
        lines.append("有多个含义。按本图对象与作用核对，顺序仅供定位。")
    elif status == "related":
        lines.append("以下为相近名称，请核对所指对象。")
    for t in data["matches"]:
        lines.append(f"{t['name']} · {t['en']}  [{t['kind']} / {t['group']}]")
        lines.extend([t["definition"], "改图核对　" + t["check"]])
        if t["also"]:
            lines.append("联查　" + "、".join(t["also"]))
        lines.extend("适用检查　" + r["call"] + "  " + r["scope"] for r in t["routines"])
        if details:
            for code, ref in t["sources"].items():
                lines.append(f"{code}　{ref['title']} · {ref['at']}  {ref['url']}")
                lines.append(ref["scope"])
            lines.extend(
                r["skill"] + "　" + r["observation"] + "　取舍　" + r["choice"] for r in t["lessons"]
            )
        else:
            lines.append("依据　" + " / ".join(t["refs"]))
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("name", nargs="?")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--discipline", "--专业", action="store_true", help="查土木和基础学科图元、场景与案例")
    mode.add_argument("--group", help="按主题列词条")
    mode.add_argument("--audit", action="store_true")
    mode.add_argument("--source", help="按来源编号查出处与关联对象")
    mode.add_argument("--guide", type=Path, help="查元素定位 JSON 或本技能生成的 HTML 名称图。可按原名与图号筛选")
    p.add_argument("--context", default="")
    p.add_argument("--details", action="store_true", help="显示原始出处和技能经验")
    p.add_argument("--json", action="store_true")
    a = p.parse_args()
    if a.discipline:
        import figure_atlas

        figure_atlas.run(a)
        return
    terms, _, contexts, sources, _, _ = registry()
    if a.audit:
        data = audit()
    elif a.guide:
        data = identify_guide(read_guide(a.guide), a.name or "", a.context)
    elif a.source:
        code = a.source.upper()
        if code not in sources:
            p.error("未收录该来源编号")
        data = {**sources[code], "terms": [n for n, t in terms.items() if code in t["refs"]]}
    elif a.group or not a.name:
        data = {
            k: [n for n, t in terms.items() if t["group"] == k]
            for k in contexts
            if not a.group or a.group in k
        }
        if not a.json:
            for k, rows in data.items():
                print(k, len(rows), "、".join(rows) if a.group else "")
            return
    else:
        data = lookup(a.name, a.context, include=a.details)
        if not a.json:
            print(describe(data, a.details))
            return
    print(json.dumps(data, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
