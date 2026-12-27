"""用本机写作主技能与项目计算程序交叉检查。不加载项目 Skill。"""
import argparse
from decimal import Decimal
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import evidence
import opening


def verify(skill):
    program = skill / "scripts/research_claims.py"
    if not program.is_file():
        raise ValueError("缺少主技能的引用复核程序，请按写作与科研协同说明检查版本")
    condition = dict(far=120, spring=30000, step=.015)
    current = evidence.report(question="能否从外缘读数推断实物先起裂？", goal="实物起裂",
                              prediction="B", until=.33, **condition)
    rows = [r for r in opening.histories()[120, 30000, .015] if r["D"] <= .33]
    pair = opening.events(rows)[:2]
    facts = current["主张"]
    if (current["交付达到"] or current["试件起裂先后"] != "无法判定"
            or current["记录预测复核"] != "反驳"
            or pair != tuple(facts[k]["数值"] for k in ("A首达", "B首达"))
            or facts["首达差"]["数值"] != float(Decimal(str(pair[1])) - Decimal(str(pair[0])))):
        raise ValueError("核查预设面两列、滑移窗口和证据等级")

    def run(data, *flags, code=0):
        p = subprocess.run([sys.executable, "-B", "-X", "utf8", program, "-", *flags],
                           input=json.dumps(data, ensure_ascii=False).encode("utf-8"),
                           cwd=folder, capture_output=True, timeout=30)
        if p.returncode != code:
            raise ValueError(p.stderr.decode("utf-8", errors="replace") or "引用核对退出状态异常")
        return json.loads(p.stdout)

    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        selected = run(current, "--引用", "正文=A首达,B首达,首达差",
                       "--引用", "英文图注=首达差", "--引用", "表格=A首达")
        saved = json.dumps(selected, ensure_ascii=False)
        old = folder / "原引用.json"
        old.write_text(saved, encoding="utf-8")
        selected["引用"]["英文图注"]["首达差"]["依据"]["等级"] = "实测"
        selected["引用"]["英文图注"]["首达差"]["数值"] *= -1
        edited = folder / "改写.json"
        edited.write_text(json.dumps(selected, ensure_ascii=False), encoding="utf-8")
        wrong = run(current, "--对照", edited, code=1)
        if (set(wrong["待更正"]) != {"英文图注"}
                or set(wrong["待更正"]["英文图注"]["首达差"]) != {"数值", "依据"}):
            raise ValueError("应只退回英文图注的负差和实测标签")
        early = evidence.report(until=.18, **condition)
        changed = run(early, "--对照", old, code=1)
        if set(changed["待更正"]) != {"正文", "英文图注", "表格"} or "B首达" in early["主张"]:
            raise ValueError("截止帧改变后不得套用原窗口和未见的外缘首达")
        # 外缘通道失效时，两个通道的差值和外缘自身一起撤回。
        withdrawn = run(current, "--对照", old, "--撤回", "B首达", code=1)
        if withdrawn["可沿用"] != {"正文": ["A首达"], "表格": ["A首达"]}:
            raise ValueError("外缘记录变化不应撤下同窗口的独立孔壁读数")
        if run(current, "--对照", old)["待更正"] or old.read_text(encoding="utf-8") != saved:
            raise ValueError("原引用未能独立恢复")
    return {"原件": current["依据"], "首达滑移mm": list(pair), "原预测": current["原预测"],
            "记录预测复核": current["记录预测复核"], "试件起裂先后": current["试件起裂先后"],
            "实物目标已达": current["交付达到"], "错译退回": wrong["待更正"],
            "改窗口需核对": changed["待更正"], "撤外缘后沿用": withdrawn["可沿用"],
            "恢复原引用": True}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skill", type=Path,
                        default=Path(__file__).resolve().parents[2])
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.skill.resolve()), indent=2, ensure_ascii=False))
    except (ValueError, OSError, KeyError) as exc:
        parser.error(str(exc))
