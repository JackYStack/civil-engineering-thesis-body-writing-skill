"""用本机写作主技能与项目计算程序交叉检查。不加载项目 Skill。"""
import argparse
import json
import subprocess
import sys
import tempfile
from copy import deepcopy
from decimal import Decimal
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
                       "--引用", "英文图注=首达差", "--引用", "图中标注=记录顺序", "--引用", "表格=A首达")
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
        if set(changed["待更正"]) != set(selected["引用"]) or "B首达" in early["主张"]:
            raise ValueError("截止帧改变后不得套用原窗口和未见的外缘首达")
        # 外缘通道失效时，两个通道的差值和外缘自身一起撤回。
        withdrawn = run(current, "--对照", old, "--撤回", "B首达", code=1)
        if withdrawn["可沿用"] != {"正文": ["A首达"], "表格": ["A首达"]}:
            raise ValueError("外缘记录变化不应撤下同窗口的独立孔壁读数")
        edited.write_text(json.dumps(withdrawn), encoding="utf-8")
        handoff = run(current, "--对照", edited, code=1)
        if handoff["有效撤回"] != ["B首达"] or handoff["可沿用"] != withdrawn["可沿用"]:
            raise ValueError("接手续核遗漏了外缘通道的撤回")
        edited.write_text(json.dumps(handoff), encoding="utf-8")
        restored = run(current, "--对照", edited, "--恢复", "B首达=按原件22帧独立核对外缘首达")
        if restored["待更正"] or restored["有效撤回"] or old.read_text(encoding="utf-8") != saved:
            raise ValueError("复核后原引用应可沿用，原件应保留")

        # 只改内存副本，模拟上游先改值、随后重算并分批改稿。
        revision = deepcopy({k: current[k] for k in ("主张", "依赖")})
        revised = revision["主张"]
        revised["B首达"]["数值"] = float(Decimal(str(pair[0])) * Decimal("0.9"))
        partial = run(revision, "--对照", old, code=1)
        if partial["可沿用"] != withdrawn["可沿用"] or set(partial["待重算"]) != {"首达差", "记录顺序"}:
            raise ValueError("混合版本不应放行旧差值或由它推得的记录顺序")
        delta = Decimal(str(revised["B首达"]["数值"])) - Decimal(str(revised["A首达"]["数值"]))
        revised["首达差"]["数值"] = float(delta)
        revised["记录顺序"]["数值"] = "B" if delta < 0 else "A" if delta > 0 else "同帧"
        edited.write_text(json.dumps(partial), encoding="utf-8")
        pending = run(revision, "--对照", edited, "--更新", "正文=B首达,首达差",
                      "--更新", "英文图注=首达差", code=1)
        if set(pending["待更正"]) != {"图中标注"}:
            raise ValueError("改稿后还须复核图内旧顺序")
        edited.write_text(json.dumps(pending), encoding="utf-8")
        run(revision, "--对照", edited, "--更新", "图中标注=记录顺序")
    return {"原件": current["依据"], "首达滑移mm": list(pair), "原预测": current["原预测"],
            "记录预测复核": current["记录预测复核"], "试件起裂先后": current["试件起裂先后"],
            "实物目标已达": current["交付达到"], "错译退回": wrong["待更正"],
            "改窗口需核对": changed["待更正"], "撤外缘后沿用": withdrawn["可沿用"],
            "接手有效撤回": handoff["有效撤回"], "恢复依据": restored["恢复依据"],
            "恢复原引用": True, "模拟改值后待重算": partial["待重算"],
            "模拟改稿后待更正位置": list(pending["待更正"])}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skill", type=Path,
                        default=Path(__file__).resolve().parents[2])
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.skill.resolve()), indent=2, ensure_ascii=False))
    except (ValueError, OSError, KeyError) as exc:
        parser.error(str(exc))
