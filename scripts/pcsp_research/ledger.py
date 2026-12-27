"""重建当时可知的判断与现行影响，不执行写稿、试验或发布。"""
import argparse
import json
from pathlib import Path

import evidence
import opening

TYPES = {"观测", "认识", "方案", "决定", "执行", "成果", "撤回"}


def entry(key, kind, known, note, *refs, **extra):
    return dict(编号=key, 类别=kind, 知晓=known, 发生=extra.pop("发生", known),
                说明=note, 依赖=list(refs), **extra)


def example():
    """原始数据只读。假设收到迟交的外缘通道异议，演练逐项撤回与重新核实。"""
    facts = evidence.report()["主张"]
    data = opening.histories(opening.COVER, cover=True)
    rows = [data[120, c, .03, 5][-1] for c in (10, 25)]
    peak, area = (" → ".join(f"{r[k]:.2f}" for r in rows) for k in ("maxUm", "damageArea"))
    return [
        entry("W", "观测", 1, "孔壁首达", 读数=facts["A首达"]),
        entry("E", "观测", 1, "外缘首达", 读数=facts["B首达"]),
        entry("O", "认识", 2, "两处记录顺序", "W", "E", 读数=facts["首达差"]),
        entry("H", "方案", 2, "两档边距分别取两处同步表面观测"),
        entry("K", "观测", 2, "保护层开口历程.csv，边距120、步长0.03、5层、滑移1.86 mm，保护层10→25 mm"),
        entry("P", "认识", 2, f"计算最大开口 {peak} μm", "K"),
        entry("A", "认识", 2, f"初始软化面积 {area} mm²", "K"),
        entry("D1", "决定", 3, "沿用既有研究者取舍，保留开口减小", "P", 生效=3, 处置="采纳读数"),
        entry("D2", "决定", 3, "撤下面积也减小的推断", "A", 生效=3, 处置="退回推断"),
        entry("D3", "决定", 3, "保留两种实物解释", "H", 生效=3, 处置="补测再判"),
        entry("CN", "成果", 3, "中文判断中的首达差", "O"),
        entry("EN", "成果", 3, "英文摘要中的首达顺序", "O"),
        entry("FIG", "成果", 3, "图注中的两通道比较", "O"),
        entry("TABLE", "成果", 3, "孔壁独立读数", "W"),
        entry("USE", "执行", 4, "假设曾将图注用于内部汇报", "FIG", 执行=4),
        entry("ERR", "撤回", 6, "假设晚到的通道异议，暂停依赖该列的判断", "E", 发生=1),
        entry("E2", "观测", 7, "演练恢复，重新从原件核读外缘", 读数=evidence.report()["主张"]["B首达"]),
        entry("O2", "认识", 7, "新一轮核对两列", "W", "E2", 读数=evidence.report()["主张"]["首达差"]),
    ]


def moment(value):
    if type(value) is not int or value < 0:
        raise ValueError("时点须为同一起点上的非负整数")
    return value


def replay(events, until=None):
    """按知晓顺序追加。撤回传到依赖它的结论，实际决定与执行只列待复查。"""
    if not isinstance(events, list) or not events:
        raise ValueError("需要按知晓时点排列的事件数组")
    now = moment(events[-1]["知晓"] if until is None else until)
    records, affected, previous = {}, {}, 0
    for row in events:
        key, kind, refs = row["编号"], row["类别"], row["依赖"]
        known, when = moment(row["知晓"]), moment(row["发生"])
        if known < previous or when > known:
            raise ValueError("不能倒填首次知晓或预记尚未发生的事实")
        previous = known
        if known > now:
            continue
        if (not isinstance(key, str) or not key.strip() or key in records or kind not in TYPES
                or not isinstance(row["说明"], str) or not row["说明"].strip()):
            raise ValueError("核对编号、事件类别和依据")
        if (not isinstance(refs, list) or len(set(refs)) != len(refs)
                or any(r not in records or records[r]["类别"] == "撤回" for r in refs)
                or (not refs and kind not in {"观测", "方案"})):
            raise ValueError(f"{key} 缺少在先的有效依据")
        if kind == "决定":
            if (moment(row["生效"]) < when or len(refs) != 1 or
                    row.get("处置") not in {"采纳读数", "退回推断", "补测再判", "暂缓", "撤销采纳"}):
                raise ValueError("按单项记录研究者决定和生效时间")
        if kind == "执行" and not when <= moment(row["执行"]) <= known:
            raise ValueError("实际执行须已发生")
        if kind == "撤回":
            for r in refs:
                affected.setdefault(r, key)
            for ident, record in records.items():
                if record["类别"] != "撤回" and any(r in affected for r in record["依赖"]):
                    affected.setdefault(ident, key)
        elif any(r in affected for r in refs):
            if kind not in ("决定", "执行"):
                raise ValueError(f"{key} 引用了已撤回事项，须重新取证")
            affected[key] = next(affected[r] for r in refs if r in affected)
        records[key] = row

    decisions = {}
    for k, row in records.items():
        if row["类别"] == "决定" and row["生效"] <= now and k not in affected:
            ref = row["依赖"][0]
            if ref not in decisions or records[decisions[ref]]["生效"] <= row["生效"]:
                decisions[ref] = k
    return {"截至": now, "当时记录": records, "影响来源": affected,
            "仍有依据": [k for k, row in records.items() if k not in affected
                       and row["类别"] in ("观测", "认识", "方案", "成果")],
            "当时有效决定": {ref: records[k]["处置"] for ref, k in decisions.items()},
            "待更正成果": [k for k in affected if records[k]["类别"] == "成果"],
            "已发生待补救": [k for k in affected if records[k]["类别"] in ("执行", "决定")],
            "权限": "只回顾记录，未写稿或外发"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path, nargs="?")
    parser.add_argument("--截至", type=int)
    args = parser.parse_args()
    try:
        events = example() if not args.file else json.loads(args.file.read_bytes())
        print(json.dumps({"来源": "读数取自归档，时标和异议为演练" if not args.file else args.file.name,
                          **replay(events, args.截至)}, ensure_ascii=False, indent=2, allow_nan=False))
    except (TypeError, ValueError, KeyError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
