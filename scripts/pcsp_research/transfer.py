"""只复用双通道取数关系。旧例、封存的首次预测及独立答案都可复查。"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import first_pair
import opening
from pcsp_paths import permissions

TRIAL = opening.ROOT / "03_研究记录/夹心墙板科研智能体实测/接续/研究循环" if opening.ROOT else None
RULE = Path(first_pair.__file__)
SCOPE = "完整同步、同量纲、同一正阈值、严格递增加载坐标。只判记录顺序，同帧不分先后。"
LESSON = "按原记录分别查 A、B 首个达限坐标。不能由终点大小推定首次达限顺序。"


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def require_tool(scope):
    decision = permissions(scope)
    tool = decision["工具"]
    if not tool["可用"]:
        raise ValueError(f'{decision["方法"]} 工具在{scope}不可用（{tool["状态"]}）。'
                         f'{tool["原因"]}。可核对独立末值或人工逐列取数')
    return decision


def order(series, *, scope="保护层"):
    require_tool(scope)
    return first_pair.first_pair(((r["D"], r["wallUm"], r["edgeUm"]) for r in series), opening.START)


def replay(groups, *, scope="入口"):
    """对照原按列核读程序。两档边距分别包含被推翻的例子和应保留的例子。"""
    kept, changed = [], []
    for key, series in groups.items():
        old = opening.events(series)[:2]
        observation = order(series, scope=scope)
        if None in old or observation[:2] != old or observation.earlier != "A":
            raise ValueError(f"原例 {key} 的孔壁和外缘首达记录与原核读不符")
        last = series[-1]
        if last["edgeUm"] == last["wallUm"]:
            raise ValueError(f"终点两处相等，不能复现该对照 {key}")
        (changed if last["edgeUm"] > last["wallUm"] else kept).append(key)
    if len(changed) != 4 or len(kept) != 4 or any(k[0] != 15 for k in changed):
        raise ValueError("原有反例和保留例没有分别复现")
    return len(changed), len(kept)


def inputs(source):
    data = json.loads(source.read_bytes())
    if not isinstance(data, list) or not data:
        raise ValueError("需要一组或多组同步记录")
    seen = set()
    for r in data:
        if (not isinstance(r, dict) or not all(isinstance(r.get(k), str) and r[k].strip()
                                             for k in ("id", "context", "unit", "axis"))
                or r["id"].strip() in seen or not isinstance(r.get("frames"), list)):
            raise ValueError("样本编号重复或缺少量测条件、记录")
        seen.add(r["id"].strip())
    return data


def predict(folder, *, scope="新记录"):
    # 此步只使用输入。首次预测在答案交付前另行提交，不随重放更新。
    require_tool(scope)
    source = folder / "迁移输入.json"
    out = {r["id"]: list(first_pair.first_pair(r["frames"], r["limit"])) for r in inputs(source)}
    return {"算法摘要": digest(RULE), "输入摘要": digest(source), "预测": out}


def verify(folder=TRIAL, *, scope="新记录"):
    result = predict(folder, scope=scope)
    saved = json.loads((folder / "首次预测.json").read_bytes())
    if saved != result:
        raise ValueError("算法、输入或结果与首次预测不符。原题只可回归，改过的方法需另取新材料")
    predictions = result["预测"]
    answers = json.loads((folder / "迁移答案.json").read_bytes())
    if not isinstance(answers, dict) or answers.keys() != predictions.keys() or len(answers) < 4:
        raise ValueError("迁移试题与答案不齐")
    misses = [key for key,answer in answers.items() if
              answer != predictions[key] or any(type(x) not in (int, float) for x in answer[:2])]
    if misses:
        raise ValueError(f"首次预测未通过 {misses}，保留原预测，回查量测条件和方法")
    if {x[2] for x in predictions.values()} != {"A", "B", "同帧"}:
        raise ValueError("迁移材料未覆盖两种顺序和同帧")
    return len(answers)


def qualify(folder=TRIAL, log=None, *, scope="入口"):
    """按 L→M 顺序复核。任一处失败均不签发复用依据。"""
    if not require_tool(scope)["知识"]["可用"]:
        raise ValueError("项目已暂停沿用首达关系，仅可独立核读当前材料")

    def step(node, note):
        if log is not None:
            log(node, note)

    step("K", LESSON)
    try:
        changed, kept = replay(opening.histories(), scope=scope)
        step("L", f"核对首次达限的两个坐标，{changed} 组纠正终点排序，{kept} 组保留原方向。")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        step("L", "旧例或反例复核中断。")
        step("I", str(exc))
        raise
    try:
        n = verify(folder, scope=scope)
        step("M", f"复核封存的 {n} 组合成观测，首达坐标与顺序均和独立答案相符。")
        files = [RULE, opening.SOURCE, *(folder / name for name in
                 ("迁移前约定.md", "迁移输入.json", "首次预测.json", "迁移答案.json"))]
        return {"方法": LESSON, "条件": SCOPE, "旧例纠正": changed, "旧例保留": kept,
                "合成材料": n, "来源摘要": {f.name: digest(f) for f in files}}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        step("M", "迁移复核中断。")
        step("I", str(exc))
        raise


def load(folder=TRIAL, log=None, *, scope="保护层"):
    """复核记录发生变化时停用旧经验，不撤掉能独立读取的原始量。"""
    receipt = qualify(folder, log, scope=scope)
    saved = json.loads((folder / "复用依据.json").read_bytes())
    if receipt != saved:
        raise ValueError("依据已变动，停止沿用旧方法，先复核改变的来源")
    if log is not None:
        log("N", f"取得本地方法。{SCOPE}")
    return receipt


def for_task(scope, folder=TRIAL):
    """使用旧关系须核查复用依据。暂停引用时只允许计算当前记录的数值。"""
    if not require_tool(scope)["知识"]["可用"]:
        return None
    return load(folder, scope=scope) if folder else {"方法": LESSON, "条件": SCOPE}


if __name__ == "__main__":
    # 只向终端显示当前复核结果。归档由维护者保留，禁止重写首次预测。
    opening.require_project()
    print(json.dumps(qualify(), ensure_ascii=False, indent=2))
