"""把研究要求和引用逐项落到原始记录与实际稿件。未核的语义不取得交付许可。"""
from decimal import Decimal, ROUND_HALF_UP
import csv
import json
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile, BadZipFile

import research_claims as claims

from research_io import SUMMARY, digest, local, text


def leaves(report, key):
    facts, deps = report["主张"], report["依赖"]
    pending, seen = [key], set()
    while pending:
        k = pending.pop()
        if k in seen:
            continue
        seen.add(k)
        if deps.get(k):
            pending.extend(deps[k])
        elif k in facts and facts[k]["单位"] != "前提":
            yield k, facts[k]["依据"]


def require(plan, report):
    """只把问句中明确提出的要求补入任务书。结构化条件可另加，不能冲掉原问。"""
    question = plan["原问"]
    wants = plan.get("交付要求", [])
    if not isinstance(wants, list):
        raise ValueError("交付要求须逐条列出")
    wants = list(wants)
    positive = re.sub(r"(?:无需|无须|不必|不需要|不用|没有|缺少|不要求|不使用)(?:提供|附|依赖|使用)?(?:实测|实际量测|试验数据)", "", question)
    if re.search(
        r"(?:须附|要求|给出|附上|提供|基于|依据|根据|使用|用|从|按)(?:同一试件的|本组|原始|实际)?(?:实测|实际量测|试验量测|试验数据)|"
        r"实测(?:来源|原始数据|结果为准)|\b(?:using|use|from|require)\s+(?:the\s+)?measured\s+data\b",
        positive,
        re.I,
    ):
        wants.append(dict(主张=plan.get("研究量") or SUMMARY, 等级="实测", 原始记录=True, 同一试件="同一试件" in positive))
    checks = []
    for need in wants:
        if not isinstance(need, dict) or set(need) - {"主张", "等级", "原始记录", "同一试件", "来源"}:
            raise ValueError("交付要求应给出主张及证据条件")
        for name in ("同一试件", "原始记录"):
            if name in need and type(need[name]) is not bool:
                raise ValueError(name + "须为真假值")
        key = text(need["主张"])
        raw = dict(leaves(report, key))
        problems = []
        if key not in report["主张"] or not raw:
            problems.append("缺该量的有效原始依据")
        for k, basis in raw.items():
            if "等级" in need:
                grade = text(need["等级"])
                allowed = {"实测", "试验实测", "现场实测"} if grade == "实测" else {grade}
                if basis.get("等级") not in allowed:
                    problems.append(f"{k} 需要{grade}，现有{basis.get('等级', '等级未定')}")
            if "来源" in need and text(need["来源"]) != basis.get("来源"):
                problems.append(k + " 指定来源未核")
            if need.get("原始记录") and "原值" not in basis.get("原始记录", {}):
                problems.append(k + " 缺原始记录位置与数值复核")
        ids = {v.get("试件编号") for v in raw.values()}
        if need.get("同一试件") and (len(ids) != 1 or not all(ids)):
            problems.append("核对同一试件编号")
        checks.append(dict(要求=need, 追至=sorted(raw), 尚缺=problems))
        if problems:
            report["待补证"].append("补核" + key + "的交付依据 " + "，".join(problems))
            report["交付达到"] = False
    report["交付核对"] = checks
    if "只求读数" in plan:
        keys = plan["只求读数"]
        if (
            not isinstance(keys, list)
            or not keys
            or any(text(k).endswith(SUMMARY) for k in keys)
            or plan.get("目标") != "研究"
            or not plan.get("模型")
        ):
            raise ValueError("只求读数须逐项列出要回答的量")
        from research_inquiry import UNRESOLVED

        if (
            isinstance(report["判断"], list)
            and report["判断"]
            and all(k in report["主张"] and report["主张"][k]["单位"] not in ("前提", "类别") for k in keys)
            and set(report["待补证"]) <= {UNRESOLVED}
            and not plan.get("共用解释")
        ):
            report["交付达到"] = True
            report["待补证"] = []
        elif not all(k in report["主张"] for k in keys):
            report["待补证"].append("补足所求读数 " + "、".join(k for k in keys if k not in report["主张"]))
            report["交付达到"] = False


# 只对明确的单位做同量纲换算。大写 M 和小写 m 不通用。
UNITS = {
    "μm": ("长度", ".001"),
    "mm": ("长度", "1"),
    "cm": ("长度", "10"),
    "m": ("长度", "1000"),
    "N": ("力", "1"),
    "kN": ("力", "1000"),
    "MN": ("力", "1e6"),
    "Pa": ("应力", "1"),
    "kPa": ("应力", "1e3"),
    "MPa": ("应力", "1e6"),
    "GPa": ("应力", "1e9"),
    "mm²": ("面积", "1"),
    "cm²": ("面积", "100"),
    "m²": ("面积", "1e6"),
    "%": ("比值", ".01"),
    "1": ("比值", "1"),
}
NUMBER = r"[+−-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+−-]?\d+)?"
AMOUNT = re.compile(
    r"(?<![0-9A-Za-z.])("
    + NUMBER
    + r")(?:\s*(?:～|~|至|到|–|—|,|，|to|-)\s*("
    + NUMBER
    + r"))?\s*[\]）)]?\s*([a-zA-Zµμ%²³°]+(?:/[a-zA-Zµμ²³]+)?)"
)


def check_numbers(fact, values, unit, places=None):
    try:
        expected = json.loads(str(fact["数值"]), parse_float=Decimal, parse_int=Decimal)
    except (ValueError, TypeError):
        return "待核"
    if isinstance(expected, Decimal):
        expected = [expected, expected]
    if (
        not isinstance(expected, list)
        or len(expected) != 2
        or not all(isinstance(v, Decimal) for v in expected)
    ):
        return "待核"
    if len(values) == 1:
        values = values * 2
    if len(values) != 2:
        return "待核"
    u, v = fact["单位"].replace("µ", "μ"), unit.replace("µ", "μ")
    if u != v:
        if u not in UNITS or v not in UNITS or UNITS[u][0] != UNITS[v][0]:
            return "单位不符"
        expected = [x * Decimal(UNITS[u][1]) / Decimal(UNITS[v][1]) for x in expected]
    if places is not None:
        if type(places) is not int or not 0 <= places <= 12:
            raise ValueError("小数位须在 0 至 12 之间")
        scale = Decimal("1").scaleb(-places)
        expected = [x.quantize(scale, rounding=ROUND_HALF_UP) for x in expected]
    actual = [Decimal(x.replace("−", "-")) for x in values]
    return "已核" if actual == expected else "数值不符"


def document(path):
    """按交付副本读取可见段落。保留表格顺序。带未处理修订的 Word 交回作者。"""
    if path.suffix.lower() in (".md", ".txt", ".tex", ".csv"):
        return path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() != ".docx":
        raise ValueError("该文件须单独核对实际图层或页面")
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    try:
        with ZipFile(path) as pack:
            root = ET.fromstring(pack.read("word/document.xml"))
    except (ET.ParseError, BadZipFile, KeyError) as exc:
        raise ValueError("无法读取 Word 净稿") from exc
    if any(n.tag in {w + "ins", w + "del", w + "moveFrom", w + "moveTo"} for n in root.iter()):
        raise ValueError("Word 正文含未决修订，须核实交付副本")
    return "\n\n".join("".join(x.text or "" for x in p.iter(w + "t")) for p in root.iter(w + "p"))


def cell(path, fact, spec):
    if path.suffix.lower() != ".csv":
        return "须核 CSV 表"
    match, columns = spec["筛选"], spec["列"]
    if (
        not isinstance(match, dict)
        or not match
        or not isinstance(columns, list)
        or len(columns) not in (1, 2)
    ):
        raise ValueError("按唯一行筛选，给出值列或上下界两列")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        table = csv.DictReader(stream)
        fields = table.fieldnames or []
        if (
            len(set(fields)) != len(fields)
            or len(set(columns)) != len(columns)
            or (set(match) | set(columns) | {spec["单位列"]}) - set(fields)
        ):
            return "表头待核"
        rows = [r for r in table if all(r[k] == text(v) for k, v in match.items())]
    if len(rows) != 1:
        return "表行不唯一或缺失"
    values = [(rows[0][k] or "").strip() for k in columns]
    if any(not re.fullmatch(NUMBER, x) for x in values):
        return "数值列待核"
    return check_numbers(fact, values, text(rows[0][spec["单位列"]]), spec.get("小数位"))


def explanation(key, answer, passage):
    if key == "记录顺序":
        names = re.findall(r"([AB])\s*(?:先达|先达到|先于|最先达|first reached)", passage)
        if "同帧" in passage or "same frame" in passage:
            names.append("同帧")
    else:
        if re.search(r"不相容|不符合|未相容|不成立|并非|不能|\b(?:not|incompatible|inconsistent)\b", passage, re.I):
            return "待核"
        names = re.findall(r"(?:只有|仅有|仅|唯有)\s*([^。，；、\s]+?)(?:与[^。，；]*?)?(?:相容|符合)", passage)
        names.extend(
            re.findall(r"\bonly\s+([\w-]+)\s+(?:(?:is|was)\s+)?(?:compatible|consistent)\b", passage, re.I)
        )
    if not names:
        return "待核"
    return "已核" if all(n == answer for n in names) else "解释不符"


def contrast(fact, passage, pair, places):
    """按已验证的两通道差值核对方向，允许调换主语并同时调换高低。"""
    if not isinstance(pair, list) or len(pair) != 2 or pair[0] == pair[1] or not all(text(a) for a in pair):
        raise ValueError("作差须按被减项和减项顺序给出两个量")
    weights = {pair[0]: 1, pair[1]: -1}
    if not any(path["权重"] == weights for path in fact["依据"].get("换算", [])):
        return "差值定义待核"
    clean = passage.replace(" ", "")
    reading = []
    for order, (a, b) in enumerate((pair, pair[::-1])):
        for direction, sense in (("高", 1), ("大", 1), ("多", 1), ("低", -1), ("小", -1), ("少", -1)):
            expr = re.escape(a) + "比" + re.escape(b) + direction
            if expr not in clean:
                continue
            match = AMOUNT.match(clean.split(expr)[1])
            if match is None:
                return "待核"
            vals = [n for n in match.groups()[:2] if n]
            if any(n[0] in "-−+" for n in vals):
                return "待核"
            if sense * (-1 if order else 1) < 0:
                vals = ["-" + n for n in reversed(vals)]
            reading.append(check_numbers(fact, vals, match.group(3), places))
    return reading[0] if len(reading) == 1 else "待核"


def judge(report, key, passage, spec):
    fact = report["主张"][key]
    if "语句" in spec:
        short = text(spec["语句"])
        if passage.count(short) != 1:
            return "指定语句未唯一定位"
        passage = next((line for line in passage.splitlines() if short in line), "")
    if re.search(r"并非|并不|不相容|不符合|不应|未能|\bnot\b", passage, re.I):
        return "待核"
    if any(text(k) not in passage for k in spec.get("条件", [])):
        return "关键条件未定位"
    if re.search(
        r"实测(?:表明|显示|为|值)|试验(?:证实|表明|显示)|\b(?:experiments? (?:show|confirm)|measured)\b", passage, re.I
    ):
        raw = dict(leaves(report, key))
        if not raw or any(v.get("等级") not in {"实测", "试验实测", "现场实测"} for v in raw.values()):
            return "证据等级不符"
    if "作差" in spec:
        return contrast(fact, passage, spec["作差"], spec.get("小数位"))
    if fact["单位"] == "类别":
        return explanation(key, fact["数值"], passage)
    name = text(spec.get("名称", key))
    found = []
    for block in re.split(r"[。；;\n，]|(?<!\d)\.(?!\d)", passage):
        if name not in block:
            continue
        if block.count(name) > 1 or re.search(
            r"不等于|并非|(?:小|大|高|低)于|至多|至少|[<>≤≥]|\b(?:above|below|not)\b", block, re.I
        ):
            return "待核"
        tail = block.split(name, 1)[-1]
        # 试件编号可含数字和短横线。先剔除明确的编号，保留相邻位置和单位。
        tail = re.sub(
            r"(?:\b(?:specimen|sample|test)\s+(?:No\.\s*)?|试件(?:编号)?\s*)"
            r"[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*(?![A-Za-z0-9])",
            " ",
            tail,
            flags=re.I,
        )
        for match in AMOUNT.finditer(" " + tail):
            found.append(
                check_numbers(fact, [n for n in match.groups()[:2] if n], match.group(3), spec.get("小数位"))
            )
    return found[0] if len(found) == 1 else "待核"


def sentences(content, located):
    # 短引用作定位。取同句前后文，避免把否定、证据等级或另一数值截掉。
    lines = content.splitlines()
    spans = {}
    for quote, place in located.items():
        i = place["行"] - 1
        line = lines[i]
        start = line.index(quote)
        end = start + len(quote)
        stops = [m.end() for m in re.finditer(r"[。！？!?；;]|(?<!\d)\.(?=\s|$)", line)]
        left = max([p for p in stops if p <= start] or [0])
        right = min([p for p in stops if p >= end] or [len(line)])
        spans[(i, left, right)] = line[left:right]
    return "\n".join(spans.values())


def review(path, use, report):
    specs = use.get("核对", {})
    if not isinstance(specs, dict) or specs.keys() - set(use["引用"]):
        raise ValueError("逐项核对须引用已登记主张")
    quotes = use.get("短引", [])
    located = {}
    context = ""
    if "短引" in use:
        if not isinstance(quotes, list):
            raise ValueError("给出短引列表")
        content = document(path)
        result = claims.locate(content, quotes)
        if result["待更正"]:
            raise ValueError("短引缺失或不唯一，需重读修订稿")
        located = result["已定位"]
        context = sentences(content, located)
    statuses = {}
    for k in use["引用"]:
        spec = specs.get(k, {})
        if not isinstance(spec, dict) or spec.keys() - {"名称", "语句", "筛选", "列", "单位列", "条件", "小数位", "作差"}:
            raise ValueError("核对项须注明名称、语句、条件或表格位置")
        if k not in report["主张"]:
            statuses[k] = "依据待复核"
        elif "列" in spec:
            statuses[k] = cell(path, report["主张"][k], spec)
        else:
            statuses[k] = judge(report, k, context, spec)
    return statuses, located


def omissions(root, plan, report):
    """限题内给出的文件和术语，报告未覆盖句段。漏登候选由助手连读判断。"""
    results = []
    for request in plan.get("查找遗漏", []):
        key, names = text(request["主张"]), request["名称"]
        if not isinstance(names, list) or not names or not all(text(n) for n in names):
            raise ValueError("逐项给出同义名称")
        file = local(root, request["文件"])
        covered = {
            q
            for p, use in plan.get("成果", {}).items()
            if use.get("文件") == request["文件"] and key in use["引用"]
            for q in report.get("文内定位", {}).get(p, {})
        }
        try:
            mark = digest(file)
            for i, line in enumerate(document(file).splitlines(), 1):
                for q in covered:
                    line = line.replace(q, "")
                if any(n in line for n in names):
                    results.append(dict(文件=request["文件"], 行=i, 主张=key))
            if digest(file) != mark:
                raise ValueError("稿件已变")
        except (OSError, ValueError) as exc:
            results.append(dict(文件=request["文件"], 主张=key, 待核=str(exc)))
    return results
