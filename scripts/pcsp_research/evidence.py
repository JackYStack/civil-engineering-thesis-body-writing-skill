"""可复核的双通道首达记录。按原件取值，逐项审计候选读数。"""
import argparse
import json
from math import isfinite
from decimal import Decimal
from pathlib import Path

import opening
import transfer
from first_pair import first_pair

GOALS = ("首达顺序", "实物起裂", "终点可辨性")
QUESTION = "只看终点开口，能判断哪处先达到初始软化阈值吗？"


def index_check(source, selected):
    """已知同一窗口的原始母集时，检查索引行是否可查，以及有无被漏掉的坐标。"""
    raw = {r[0]: list(r) for r in source}
    if len(raw) != len(source) or not raw:
        raise ValueError("缺少可独立核对的原始坐标")
    seen, bad = set(), []
    for r in selected:
        x = r[0]
        if x in seen or raw.get(x) != list(r):
            bad.append(x)
        seen.add(x)
    return {"错列或重复": bad, "漏取": sorted(raw.keys() - seen), "原始帧数": len(raw)}


def load_record(path=None, sample=None, *, far=None, spring=None, step=None, until=None):
    if path is None:
        if sample is not None:
            raise ValueError("编号须与新资料一起给出")
        key = tuple(d if n is None else n for n, d in zip((far, spring, step), (15, 0, .03)))
        opening.require_project()
        receipt = json.loads((transfer.TRIAL / "复用依据.json").read_bytes())
        if transfer.digest(opening.SOURCE) != receipt["来源摘要"][opening.SOURCE.name]:
            raise ValueError("入口原件与归档版本不符，须复核来源和通道身份")
        rows = opening.histories(opening.SOURCE).get(key)
        if not rows:
            raise ValueError("未归档该边距、弹簧刚度与步长的组合")
        data = dict(id="入口", context="53° BFRP 受拉斜杆，直径10、短端锚深40、保护层10 mm",
                    axis="板间滑移/mm", unit="μm", limit=opening.START,
                    frames=[[r["D"], r["wallUm"], r["edgeUm"]] for r in rows])
        meta = {"来源": opening.SOURCE.relative_to(opening.ROOT).as_posix(),
                "摘要": transfer.digest(opening.SOURCE), "等级": "预设面有限元",
                "另三侧边距/mm": key[0], "每道弹簧/(N/mm)": key[1], "步长/mm": key[2],
                "A": "孔壁/wallUm", "B": "入口外缘/edgeUm"}
    else:
        if any(v is not None for v in (far, spring, step)):
            raise ValueError("外部资料使用自己的工况，不得套用归档参数")
        raw = transfer.inputs(path)
        selected = [r for r in raw if sample is None or r["id"] == sample]
        if len(selected) != 1:
            raise ValueError("请指定唯一的记录编号")
        return external(selected[0], path.name, transfer.digest(path), until)
    return window(data, meta, until)


def external(data, name, digest, until=None):
    if not all(isinstance(row, list) and len(row) == 3 for row in data["frames"]):
        raise ValueError("逐帧提供同一坐标下的 A、B 两列")
    meta = {"来源": name, "摘要": digest, "等级": "提供记录，来源性质待核",
            "A": "第2列", "B": "第3列"}
    return window(data, meta, until)


def window(data, meta, until):
    frames = data["frames"]
    if until is not None:
        try:
            end = next(i for i, row in enumerate(frames) if row[0] == until)
        except StopIteration:
            raise ValueError("截止值须是已有记录坐标") from None
        frames = frames[:end + 1]
    if not frames:
        raise ValueError("缺少记录")
    meta.update(编号=data["id"], 对象=data["context"], 坐标=data["axis"],
                通道单位=data["unit"], 阈值=data["limit"])
    return meta, frames


def same(a, b):
    """JSON 数字按值核对，拒绝把布尔值当作 0 或 1。"""
    if type(a) in (int, float):
        return type(b) in (int, float) and a == b
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    return a == b


def review(actual, draft):
    """任一项均须携带本次的完整依据。不接受未核定的新字段。"""
    if not isinstance(draft, dict) or not draft:
        raise ValueError("核稿文件须为由主张编号索引的对象")
    result = {}
    for key, proposed in draft.items():
        truth = actual.get(key)
        if not truth or not isinstance(proposed, dict):
            result[key] = "无此核定项"
            continue
        mismatch = sorted(k for k in truth.keys() | proposed.keys() if
                          k not in truth or k not in proposed or
                          not same(truth[k], proposed[k]))
        result[key] = "保留" if not mismatch else "退回 " + "、".join(mismatch)
    return result


def report(*, question=QUESTION, supplement="", change=None, accepted=False,
           goal="首达顺序", prediction=None, endpoint=False, draft=None, reversal=False, **options):
    if opening.ROOT and options.get("path") is not None and not endpoint:
        transfer.for_task("新记录")
    basis, frames = load_record(**options)
    result = _evaluate(basis, frames, question, supplement, change, accepted, goal,
                       prediction, endpoint, draft)
    if reversal:
        if endpoint or draft is not None or result.get("顺序") not in ("A", "B"):
            raise ValueError("追查换序需要已核定首达方向的完整记录，并与核稿分开")
        from research import bracket
        early, late = ("A", "B") if result["顺序"] == "A" else ("B", "A")
        rows = [dict(D=x, A=a, B=b) for x,a,b in frames]
        result["换序区间"] = bracket(rows, early, late, basis["阈值"])
    return result


def _evaluate(basis, frames, question, supplement="", change=None, accepted=False,
              goal="首达顺序", prediction=None, endpoint=False, draft=None):
    if not question.strip() or goal not in GOALS or (change is not None and change not in GOALS):
        raise ValueError("请提供原问和已知的目标类型")
    if prediction not in (None, "A", "B", "同帧") or (accepted and not change):
        raise ValueError("核对原预测与改题决定")
    active = change if accepted else goal
    raw = frames[-1:] if endpoint else frames
    basis.update(窗口=[raw[0][0], raw[-1][0]], 帧数=len(raw))
    order = None
    model = basis["等级"] == "预设面有限元"
    decision = None
    if endpoint:
        # 用无先验的虚拟检查会错误引入一个起点。这里只检查单次读数。
        if not all(type(n) in (int, float) and isfinite(n) for n in (*raw[0], basis["阈值"])) or basis["阈值"] <= 0:
            raise ValueError("终点读数与正阈值须有效")
    else:
        decision = transfer.require_tool("入口" if model else "新记录")
        order = first_pair(frames, basis["阈值"])
    result = {"原问": question, "补问": supplement, "原目标": goal, "建议改为": change,
              "改题已接受": accepted, "执行目标": active, "单个终点": "无法确定两通道首次达限顺序",
              "依据": basis, "原预测": prediction, "判据": "各列首次 ≥ 阈值的记录坐标，B 减 A，正值为 A 先"}
    if model:
        result["实物"] = "保留两种解释，须核对同条件两处同步裂纹观测与检出误差"
    if model or active == "实物起裂":
        result["试件起裂先后"] = "无法判定"
    claims = {}

    def fact(key, value, unit, meaning):
        claims[key] = {"数值": value, "单位": unit, "含义": meaning, "依据": dict(basis)}

    for i, name in enumerate(("A", "B"), 1):
        fact(name + "末值", raw[-1][i], basis["通道单位"], name + " 在窗口末帧的读数")
    earlier = order.earlier if order else "无历程"
    if order:
        for name, x in zip(("A", "B"), order[:2]):
            if x is not None:
                fact(name + "首达", x, basis["坐标"], name + " 首次达限记录")
        if not decision["知识"]["可用"]:
            result.update(顺序="暂停解释", 交付达到=False, 记录预测复核="暂停解释",
                          下一步="仅保留当前记录的独立读数，另行复验首达关系", 方法资格=decision, 主张=claims)
            result.pop("单个终点")
            result.pop("判据")
            if draft is not None:
                result["逐项核对"] = review(claims, draft)
            return result
        if earlier != "未齐":
            delta = float(Decimal(str(order.first_b)) - Decimal(str(order.first_a)))
            fact("首达差", delta, basis["坐标"], "B 首达减 A 首达")
            fact("记录顺序", earlier, "类别", "按记录帧比较")
            result["依赖"] = {"首达差": ["A首达", "B首达"], "记录顺序": ["首达差"]}
    determinate = earlier in ("A", "B")
    result["顺序"] = earlier
    result["记录预测复核"] = ("未登记" if prediction is None else "无法区分" if earlier in ("未齐", "无历程")
                           else "相符" if prediction == earlier else "反驳")
    if earlier == "同帧":
        result["帧内实际先后"] = "无法区分"
    result["交付达到"] = active == "终点可辨性" or (active == "首达顺序" and determinate)
    if active == "实物起裂":
        result["下一步"] = ("按两档边距核对表面裂纹检出区间" if model else
                         "核实两通道的观测对象、同一试件两处同步裂纹记录及检出误差")
    elif not determinate:
        result["下一步"] = ("按同一工况取同步历程" if endpoint else "提高采样频率" if earlier == "同帧" else
                         "补齐缺少达限记录的通道或延长窗口")
    if determinate:
        end_a, end_b = raw[-1][1:]
        opposed = (earlier == "A" and end_a < end_b) or (earlier == "B" and end_b < end_a)
        result["终点对照"] = ("末值并列" if end_a == end_b else "反序" if opposed else "同向")
        if active != "实物起裂":
            result["下一步"] = ("核对换序区间，检验固定正比例假设" if opposed else
                            "首达已查明。若需解释比例关系，另查各帧比值")
    result["主张"] = claims
    if draft is not None:
        result["逐项核对"] = review(claims, draft)
    return result


def batch(path):
    """拒绝失效的配对，继续处理其它组。单列读数不授予配对判断。"""
    transfer.for_task("新记录")
    output = {}
    digest = transfer.digest(path)
    for data in transfer.inputs(path):
        name = data["id"]
        try:
            result = _evaluate(*external(data, path.name, digest), "比较两列首次达限的记录坐标")
            output[name] = {k: result[k] for k in ("依据", "顺序", "主张", "交付达到")}
        except (TypeError, ValueError, KeyError) as exc:
            item = {"配对退回": str(exc), "来源": path.name, "摘要": digest,
                    "交付达到": False}
            output[name] = item
            rows, limit = data["frames"], data.get("limit")
            if (not rows or type(limit) not in (int, float) or not isfinite(limit) or limit <= 0
                    or any(not isinstance(r, list) or len(r) != 3 for r in rows)):
                continue
            transfer.require_tool("新记录")
            for i, channel in enumerate(("A", "B"), 1):
                try:
                    single = first_pair([(r[0], r[i], r[i]) for r in rows], limit)
                    item[channel] = {"独立首达": single.first_a, "坐标": data["axis"],
                                     "阈值": limit, "通道单位": data["unit"],
                                     "窗口": [rows[0][0], rows[-1][0]]}
                except (TypeError, ValueError) as err:
                    item[channel] = {"独立核对": str(err)}
    if digest != transfer.digest(path):
        raise ValueError("读数期间源文件发生变化")
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--原问", default=QUESTION)
    parser.add_argument("--补问", default="")
    parser.add_argument("--目标", choices=GOALS, default=GOALS[0])
    parser.add_argument("--建议改为", choices=GOALS)
    parser.add_argument("--接受改题", action="store_true")
    parser.add_argument("--原预测", choices=["A", "B", "同帧"], help="只核对两通道首次达限的记录顺序")
    parser.add_argument("--仅终点", action="store_true")
    parser.add_argument("--换序", action="store_true", help="追查首达后两点首次反超的相邻记录坐标")
    for name in ("边距", "约束", "步长", "截至"):
        parser.add_argument("--" + name, type=float)
    parser.add_argument("--资料", type=Path)
    parser.add_argument("--编号")
    parser.add_argument("--逐组", type=Path, help="新资料 JSON，分组保留可核的单列读数")
    parser.add_argument("--核稿", type=Path)
    parser.add_argument("--正文依据", action="store_true", help="保留事实、窗口、阈值及可辨性，分离内部核查事项")
    a = parser.parse_args()
    try:
        if a.逐组:
            if a != parser.parse_args(["--逐组", str(a.逐组)]):
                parser.error("--逐组 单独使用，限定工况请指定 --资料 与 --编号")
            print(json.dumps(batch(a.逐组), ensure_ascii=False, indent=2, allow_nan=False))
            return
        draft = json.loads(a.核稿.read_bytes()) if a.核稿 else None
        if a.核稿 and draft is None:
            parser.error("核稿文件不能为空")
        if a.正文依据 and a.核稿:
            parser.error("核稿时须保留差错明细，请单独运行 --正文依据")
        if a.资料 and a.原问 == QUESTION:
            a.原问 = "比较提供记录中两列首次达限的坐标"
        output = report(question=a.原问, supplement=a.补问, goal=a.目标, change=a.建议改为,
                        accepted=a.接受改题, prediction=a.原预测, endpoint=a.仅终点, reversal=a.换序,
                        far=a.边距, spring=a.约束, step=a.步长, until=a.截至,
                        path=a.资料, sample=a.编号, draft=draft)
        if a.正文依据:
            output = {k: output[k] for k in ("依据", "主张", "依赖", "顺序", "终点对照", "换序区间") if k in output}
        print(json.dumps(output, ensure_ascii=False, indent=2, allow_nan=False))
        if any(v != "保留" for v in output.get("逐项核对", {}).values()):
            raise SystemExit(1)
    except (OSError, TypeError, ValueError, KeyError, OverflowError) as e:
        parser.error(str(e))


if __name__ == "__main__":
    main()
