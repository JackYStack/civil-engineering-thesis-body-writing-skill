"""夹心墙板科研问题的只读复核。先给出区分条件，按需要追加证据，保留分支。"""
from __future__ import annotations

import argparse
import json
from math import isfinite
from pathlib import Path

from first_pair import first_pair
import opening
import transfer


class Study:
    """以一个可观测差量区分解释。上下界均包含端点，不用舍入值判断。"""

    def __init__(self, question, knowledge, relation, hypotheses, criterion):
        self.trace = []
        self.support = None
        for node, text in zip("ABCDE", (question, knowledge, relation, hypotheses, criterion)):
            self.add(node, text)

    def add(self, node, text):
        self.trace.append({"环节": node, "内容": text})
        if node == "J":
            self.support = None

    def evaluate(self, source, observation, bounds, request):
        """取证函数只在到达 F 时调用。返回差量符号，含零或无法区分时停在 J。"""
        self.support = None
        self.add("F", source)
        data = observation()
        interval, note = bounds(data)
        self.add("G", note)
        if interval is not None:
            lo, hi = interval
            if not (isfinite(lo) and isfinite(hi) and lo <= hi):
                raise ValueError("证据界限不符")
            if hi < 0 or lo > 0 or lo == hi == 0:
                self.support = len(self.trace)
                return -1 if hi < 0 else 1 if lo > 0 else 0
        self.add("J", request(data) if callable(request) else request)
        return None

    def conclude(self, claim, consequence):
        if not self.support:
            raise ValueError("本轮没有可作结论的证据")
        self.add("H", claim)
        self.trace[-1]["依据序号"] = self.support
        self.support = None
        self.add("O", consequence)

    def result(self):
        return self.trace


def fix_method(study, folder):
    # 同一份记录可同时支持一个事实并推翻一种推断。两条分支各自引用本轮 G。
    start = len(study.trace)
    study.add("I", "终点开口反映后续张开，缺少首达时序。撤回以终点排序推断首达顺序的做法。")
    try:
        transfer.load(folder, study.add, scope="入口")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        if study.trace[-1]["环节"] != "I":
            study.add("I", f"复用依据不全或已改变。{exc}")
        study.add("K", "停用旧经验。保留首答，核对出错记录与比较口径，改后须另取材料检验。")
    finally:
        for item in study.trace[start:]:
            item["分支"] = "判断方法"
        study.trace[start]["依据序号"] = study.support


def entrance(far=15, spring=0, step=.03, *, folder=transfer.TRIAL, endpoint_only=False):
    """历史反例回放。旧方法、独立的逐列核读和工程解释分别处理。"""
    study = Study(
        "入口两处中，终点开口较大的一处是否也更早达到初始软化阈值？",
        f"53° BFRP 受拉斜杆，直径 10 mm，短端锚深 40 mm，保护层 10 mm。另三侧边距 {far:g} mm，"
        f"每道弹簧 {spring:g} N/mm，步长 {step:g} mm。预设面有限元记录，终点滑移 1.86 mm。",
        "A 为孔壁，B 为入口外缘。若两处开口历程成固定正比例，终点较大的一侧不可能更晚达限。",
        "两点排序一直保持，或先行的一处后来被另一处超过。若两处同帧达限，记录无法分出先后。",
        f"比较两处首次达到 {opening.START:g} μm 的记录滑移。以终点较大侧减较小侧，正差反驳终点推断，负差仅支持本例排序一致。")
    key = (far, spring, step)
    selected = []

    def endpoint():
        histories = opening.histories()
        if key not in histories:
            raise ValueError("没有同边距、约束和步长的入口历程")
        selected.extend(histories[key])
        return selected[-1]

    study.evaluate(opening.SOURCE.name + "，先取终点两处开口", endpoint,
                   lambda r: (None, f'孔壁 {r["wallUm"]:.3f}、外缘 {r["edgeUm"]:.3f} μm。终点没有首达时序。'),
                   "仅知达限发生在已有加载范围内。回查同工况、同阈值下两处的同步加载记录。")
    if endpoint_only:
        return study.result()
    last = selected[-1]
    edge_leads = last["edgeUm"] > last["wallUm"]

    def difference(pair):
        wall, edge = pair
        if None in pair or last["edgeUm"] == last["wallUm"]:
            return None, "两处尚未全部达限或终点并列，无法比较终点排序与首次达限顺序。"
        delta = edge - wall if edge_leads else wall - edge
        return (delta, delta), f"孔壁、外缘首次达限的记录滑移依次为 {wall:g} 和 {edge:g} mm。"

    direction = study.evaluate("同一张表按加载顺序逐列查 wallUm 与 edgeUm",
                               lambda: opening.events(selected)[:2], difference,
                               "补齐两处读数或调整比较问题。")
    if direction is None:
        return study.result()
    if direction == 0:
        study.add("J", "两处同帧达限。若要判断连续时间先后，需提高观测频率。")
        return study.result()
    early_wall = edge_leads == (direction > 0)
    first = "孔壁" if early_wall else "外缘"
    if direction > 0:
        study.trace[-1]["内容"] += "终点较大的一处反而更晚达到初始软化阈值，排除全历程固定正比例解释。"
        fix_method(study, folder)
        # 用原序列确定次序首次反转的位置，不能把两点比较当作全裂面峰值迁移。
        earlier, later = ("wallUm", "edgeUm") if early_wall else ("edgeUm", "wallUm")
        left, right = bracket(selected, earlier, later)
        study.conclude(f"按独立核读的原历程，该模型两处中{first}先达到软化阈值。终点两点排序与达限顺序相反。",
                       f'后达限一侧的开口首次超过先达限一侧时，相邻记录的滑移是 {left:g}、'
                       f'{right:g} mm。两点次序发生变化，开口比随加载改变。'
                       "全裂面峰值迁移和实物起裂各需另查。")
    else:
        study.conclude(f"本工况{first}先达到阈值，终点同侧开口也较大。",
                       "两次排序一致可以保留。仅凭这两次排序不能确定开口比恒定。")
    return study.result()


def bracket(rows, first, later, threshold=opening.START):
    """首达一侧领先后，另一侧首次反超的相邻记录。只定位记录中的换序。"""
    started = False
    for a, b in zip(rows, rows[1:]):
        if a[first] >= threshold and a[first] > a[later]:
            started = True
        if started and a[later] <= a[first] and b[later] > b[first]:
            return a["D"], b["D"]
    return None


def restraint(far=15, step=.03):
    study = Study("横向约束会使入口外缘开口超过孔壁的时点推迟吗？",
                  f"沿用入口的 53° 受拉斜杆、10 mm 保护层和 {far:g} mm 边距。步长 {step:g} mm。"
                  "每道弹簧刚度由 0 增至 30000 N/mm。比较到板间滑移 1.86 mm。",
                  "孔壁先达限后，以外缘减孔壁的开口差首次由非正转正的相邻滑移定位换序。"
                  "若约束只将两处开口同乘一个正系数，差值符号不变。",
                  "两档换序区间重合，或横向约束推迟或提前换序。",
                  "有约束区间减无约束区间。下界大于零支持推迟，上界小于零支持提前，区间跨零则难以区分。")

    def read():
        table = opening.histories()
        out = []
        for k in (0, 30000):
            seq = table.get((far, k, step))
            if not seq:
                raise ValueError("缺同边距、步长的约束对照")
            wall, edge = opening.events(seq)[:2]
            if None in (wall, edge) or wall >= edge:
                raise ValueError("本比较以孔壁先达限为前提")
            out.append(bracket(seq, "wallUm", "edgeUm"))
        return out

    def compare(pair):
        u, v = pair
        info = "。".join(tag + ("未见反超" if span is None else f"换序相邻滑移 {span[0]:g}、{span[1]:g} mm")
                        for tag, span in zip(("无约束", "有约束"), pair)) + "。"
        if not u or not v:
            return None, info
        lo, hi = v[0]-u[1], v[1]-u[0]
        return (lo, hi), info + f"区间差为 [{lo:+g}, {hi:+g}] mm。"

    sign = study.evaluate(opening.SOURCE.name, read, compare,
                          "在当前输出范围内不能确定换序推迟量。需超过现有终点的历程或更密的记录。")
    if sign is not None:
        study.conclude("在两处开口连续的假设下，与所见换序对应的过零位置" +
                       {1:"推迟", -1:"提前", 0:"不变"}[sign] + "。",
                       "换序区间分离可排除两处同比缩放。结论只及计算中的两处开口。"
                       if sign else "仍需检查各步的开口比。")
    return study.result()


def reuse(far=75, cover=15, step=.03, layers=5, *, folder=transfer.TRIAL):
    title = f"换到边距 {far:g} mm、保护层 {cover:g} mm 后，哪一处先达到初始软化阈值？"
    try:
        record = transfer.for_task("保护层", folder)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return [{"环节":"A", "内容":title}, {"环节":"B", "内容":f"暂不借用旧经验。{exc}"},
                {"环节":"I", "内容":"核查失效来源。仍可独立核对当前工况的原始记录。"}]
    def read():
        table = opening.histories(opening.COVER, cover=True)
        seq = table.get((far, cover, step, layers))
        if not seq:
            raise ValueError("无匹配的保护层工况")
        return transfer.order(seq)

    if record is None:
        return readings_only(title, opening.COVER.name, read(), "mm")
    study = Study(title, f'从复用依据读取方法。{record["方法"]}{record["条件"]}',
                  f"53° 斜杆，无横向弹簧，步长 {step:g} mm，径向 {layers} 层。分别查孔壁与入口外缘。",
                  "孔壁先达限、外缘先达限，或当前采样分辨率无法区分。",
                  f"孔壁首达滑移减外缘首达滑移。统一按 {opening.START:g} μm 比较。")

    def compare(pair):
        a, b, _ = pair
        if None in (a, b):
            return None, "两处尚未全部达限。"
        return (a-b, a-b), f"孔壁 {a:g}、外缘 {b:g} mm。"

    sign = study.evaluate(opening.COVER.name, read, compare, "需补齐同条件的观测。")
    if sign == 0:
        study.add("J", "记录同帧。分辨先后需更密的采样。")
    elif sign is not None:
        study.conclude(("孔壁" if sign < 0 else "入口外缘") + "在模型记录中先达限。",
                       "这是换保护层后的新取数结果。模型阈值顺序不能直接确定实物起裂顺序。")
    return study.result()


def readings_only(title, source, pair, axis):
    return [{"环节": "A", "内容": title}, {"环节": "F", "内容": source},
            {"环节": "G", "内容": f"独立核读（{axis}）", "首达坐标": list(pair[:2])},
            {"环节": "J", "内容": "暂停引用旧知识，仅保留当前记录的数值。"}]


def new_records(path, *, folder=transfer.TRIAL):
    """对另给的同步记录复用首达方法。只读归档，结果不回写迁移材料。"""
    record = transfer.for_task("新记录", folder)
    results = {}
    for r in transfer.inputs(path):
        title = f'{r["id"]} 两通道哪一处先记录到达限？'
        if record is None:
            results[r["id"]] = readings_only(title, str(path), first_pair(r["frames"], r["limit"]), r["axis"])
            continue
        study = Study(title,
                      f'{r["context"]} {record["方法"]}{record["条件"]}',
                      f'坐标为{r["axis"]}。两处共用阈值 {r["limit"]} {r["unit"]}。',
                      "A 先、B 先，或记录不足以区分。",
                      "比较 B 减 A 的首达坐标差。正值 A 先，负值 B 先，同帧不推断帧内先后。")

        def compare(pair):
            a, b, _ = pair
            note = f'A 首达为 {a if a is not None else "未见"}，B 首达为 {b if b is not None else "未见"}。'
            if None in (a, b) or a == b:
                return None, note
            return (b-a, b-a), note

        sign = study.evaluate(str(path), lambda: first_pair(r["frames"], r["limit"]),
                              compare, lambda pair: "两处同帧，须提高采样频率。" if pair.earlier == "同帧"
                              else "达限记录未齐。可延长观测范围。")
        if sign is not None:
            study.conclude(("A" if sign > 0 else "B") + " 通道先记录到达限。",
                           "判断限于给定观测序列和阈值，破坏原因需另取证。")
        results[r["id"]] = study.result()
    return results


def region(far=120, step=.03, layers=5, slip=1.86):
    study = Study("保护层从 10 增至 25 mm 后，原范围内的初始软化面积怎样变化？",
                  f"53° 受拉斜杆，无横向弹簧，边距 {far:g} mm，步长 {step:g} mm，径向 {layers} 层，滑移 {slip:g} mm。",
                  "按同坐标、守恒、非负面积权重分区。共同区变化等于厚组总量减薄组总量，再减厚组新增区已软化面积 E。",
                  "软化可能更多集中在新增区，也可能更多扩展到共同区。",
                  "共同区变化上界小于零支持减小，下界大于零支持增大，跨零则需要 E。")
    def get():
        table = opening.histories(opening.COVER, cover=True)
        return opening.common_area(*opening.pair_at(table, far, step, layers, slip))

    sign = study.evaluate(opening.COVER.name, get,
                          lambda s: ((s.lower, s.upper), f"共同区变化的算术界限约为 [{s.lower:+.2f}, {s.upper:+.2f}] mm²。"),
                          lambda result: f"新增区面积 E 尚缺。若 E 大于 {result.threshold} mm² 则减小，小于则增大，相等时持平。需提取分区权重与节点历程。")
    if sign is not None:
        study.conclude("共同区面积" + {-1:"减小", 0:"持平", 1:"增大"}[sign] + "。",
                       "当前方向可由总量和几何容量确定，仍不能据此定位单条裂纹。")
    return study.result()

def physical(path=None, *, criteria_only=False):
    study = Study("改变另三侧边距后，实物表面外缘是否仍先于孔壁检出裂纹？",
                  "53° BFRP 受拉斜杆，杆径 10 mm，锚深 40 mm，保护层 10 mm。比较 15、120 mm 边距，固定其他条件。",
                  "用同一检出标准下最后未见和首次稳定检出的滑移区间比较。差值取外缘减孔壁。",
                  "两档均外缘领先，或只在窄域外缘领先而扩域孔壁领先。也可能两者都不符。",
                  "每档分别要求外缘与孔壁检出区间严格分离。重复试件的先后须一致。")
    if criteria_only:
        if path is not None:
            raise ValueError("仅列判据时不能同时揭示观测")
        return study.result()
    source = opening.SOURCE.parents[1] / "研究判断.md" if opening.ROOT else None

    def scope():
        lines = source.read_text(encoding="utf-8-sig").splitlines()
        return next((line for line in lines if line.startswith("**试验依据")), None)

    def audit(note):
        if not note:
            return None, "缺少已登记的试验依据，须重核原始资料。"
        # 人工核过的试验范围只配合这一段依据使用。换资料后不能沿用旧结论。
        from hashlib import sha256
        if sha256(note.encode()).hexdigest() != "a2475f0283db187d6771439dee4574a599407945df9f6a807839366102ad9790":
            return None, "归档试验依据已有变化，停用旧判断，须按新资料核对两处测点。"
        return None, "郝庆多等的拉拔荷载及端滑移、Liu 等的双剪单杆剪力和板间滑移，均未给出两处同步检出区间。"

    if source is not None:
        study.evaluate("三维肋面与劈裂/" + source.name + " 的试验依据及第 4 节量测范围", scope, audit,
                       "需要两档试件的同步表面观测。等待实测期间保留两种解释。")
    elif path is None:
        opening.require_project()
    if path is None:
        return study.result()
    signs = {}
    origin = []

    def compare(rows):
        pairs = {15: [], 120: []}
        seen = set()
        for row in rows:
            key, far = row["试件"], row["边距mm"]
            if not isinstance(key, str) or not key.strip() or key.strip() in seen or far not in pairs:
                raise ValueError("试件重复、缺失或边距不符")
            seen.add(key.strip())
            a, b = row["外缘区间mm"]
            c, d = row["孔壁区间mm"]
            if (not all(type(x) in (int, float) and isfinite(x) for x in (a,b,c,d))
                    or not 0 <= a < b or not 0 <= c < d):
                raise ValueError(f"{key} 的检出区间应由相邻可比的滑移读数组成")
            pairs[far].append((a-d, b-c))
        spans = []
        for far, intervals in pairs.items():
            if len(intervals) < 2:
                return None, f"边距 {far} mm 缺少重复试件。"
            lo, hi = min(i[0] for i in intervals), max(i[1] for i in intervals)
            if lo <= 0 <= hi:
                return None, f"边距 {far} mm 检出区间接触、重叠或各试件顺序不一致。"
            signs[far] = -1 if hi < 0 else 1
            spans.append(f"边距 {far} mm 共 {len(intervals)} 件，外缘减孔壁的区间包络为 [{lo:+g}, {hi:+g}] mm。")
        return (lo, hi), "".join(spans)

    def read():
        data = json.loads(Path(path).read_bytes())
        if data["工况"] != {"倾角度":53, "直径mm":10, "锚深mm":40, "保护层mm":10}:
            raise ValueError("实测材料与研究条件不符")
        if not all(data.get(k) is True for k in ("同批仅改变边距","同步且同检出标准","两处可见")):
            raise ValueError("两档试件、观测覆盖或检出条件不可比")
        if (data.get("属性") not in ("实测", "合成") or not isinstance(data.get("出处"), str)
                or not data["出处"].strip()):
            raise ValueError("须说明资料属性与出处")
        origin.append("合成演示，不改实物判断。" if data["属性"] == "合成" else "按提供者标注的实测资料。")
        study.add("F", origin[0] + f'出处为{data["出处"]}。')
        return data["记录"]

    sign = study.evaluate(str(path), read, compare, "已有观测仍无法区分，保留未决。")
    if sign is not None:
        if signs[15] > 0:
            study.add("I", origin[0] + "窄域孔壁先检出，两种解释的共同前提均不满足。")
            study.add("K", "撤回窄域必然外缘领先的假定。回查边界、可见性与裂纹检出判据。")
        else:
            study.conclude(origin[0] + ("两档均外缘先检出。" if sign < 0 else "外缘优势只见于窄域，扩域孔壁先检出。"),
                           "结论限于所给资料的表面检出次序。内部起裂与完全软化另行取证。")
    return study.result()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--json", action="store_true")
    sub = ap.add_subparsers(dest="topic", required=True)
    sub.add_parser("回放")
    sub.add_parser("新记录").add_argument("文件", type=Path)
    edge = sub.add_parser("入口")
    edge.add_argument("--边距", type=float, default=15)
    edge.add_argument("--约束", type=float, default=0)
    edge.add_argument("--步长", type=float, default=.03)
    edge.add_argument("--仅终点", action="store_true")
    spring = sub.add_parser("约束")
    spring.add_argument("--边距", type=float, default=15)
    spring.add_argument("--步长", type=float, default=.03)
    for name, far in (("复用",75), ("共同区",120)):
        cmd = sub.add_parser(name)
        cmd.add_argument("--边距", type=float, default=far)
        cmd.add_argument("--步长", type=float, default=.03)
        cmd.add_argument("--层数", type=int, default=5)
        if name == "复用":
            cmd.add_argument("--保护层", type=float, default=15)
        else:
            cmd.add_argument("--滑移", type=float, default=1.86)
    actual = sub.add_parser("实物").add_mutually_exclusive_group()
    actual.add_argument("--观测", type=Path)
    actual.add_argument("--仅判据", action="store_true", help="只列研究问题和判据，不读历史报告或观测")
    args = ap.parse_args()
    try:
        if args.topic not in ("新记录", "实物"):
            opening.require_project()
        if args.topic == "回放":
            results = {"入口":entrance(), "复用":reuse(), "约束":restraint(),
                       "步长减半":restraint(step=.015), "宽边界":restraint(120),
                       "宽边界步长减半":restraint(120,.015), "加载早期":region(slip=.6),
                       "加载终点":region(), "实物":physical()}
        elif args.topic == "新记录":
            results = new_records(args.文件)
        elif args.topic == "入口":
            results = {"入口":entrance(args.边距, args.约束, args.步长, endpoint_only=args.仅终点)}
        elif args.topic == "约束":
            results = {"约束":restraint(args.边距, args.步长)}
        elif args.topic == "复用":
            results = {"复用":reuse(args.边距, args.保护层, args.步长, args.层数)}
        elif args.topic == "共同区":
            results = {"共同区":region(args.边距, args.步长, args.层数, args.滑移)}
        else:
            results = {"实物":physical(args.观测, criteria_only=args.仅判据)}
    except (ValueError, KeyError, TypeError, OSError, AttributeError) as exc:
        ap.error(str(exc))
    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2, allow_nan=False))
    else:
        for topic, trace in results.items():
            print("\n" + topic)
            for i, item in enumerate(trace, 1):
                link = f'（据第 {item["依据序号"]} 项）' if "依据序号" in item else ""
                print(i, item["环节"], ("【" + item["分支"] + "】" if "分支" in item else "") + link + item["内容"])


if __name__ == "__main__":
    main()
