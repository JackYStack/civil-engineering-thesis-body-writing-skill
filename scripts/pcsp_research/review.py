"""可见任务与查验控制。此模块只处理候选、已给回执和预算，无权自行揭示结果。"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from math import isfinite

from response import Case, FAIL, OPEN, PASS, UNSEEN

FAST = "快速"
FEWER = "减量"


@dataclass(frozen=True)
class Option:
    code: str
    count: int
    utilization: float

    def __post_init__(self):
        if not self.code or self.count < 1 or not isfinite(self.utilization) or self.utilization < 0:
            raise ValueError("候选编号、件数或初筛利用率无效")


@dataclass(frozen=True)
class Task:
    name: str
    case: Case
    options: tuple[Option, ...]

    def __post_init__(self):
        if not self.options or len({x.code for x in self.options}) != len(self.options):
            raise ValueError(f"{self.name} 候选为空或重复")

    def rank(self, goal):
        def priority(option):
            fast = (option.utilization, option.count, option.code)
            if goal == FAST:
                return fast
            if goal == FEWER:
                return (0, option.count, *fast) if option.utilization <= 1 else (1, *fast)
            raise ValueError("目标须为快速或减量")
        return sorted(self.options, key=priority)


class Review:
    """单用户顺序会话。已知证据与停止状态分离，可在同一工况下更换目标。"""

    def __init__(self, task, budget):
        if type(budget) is not int or budget < 0:
            raise ValueError("查验预算须为非负整数")
        self.task = task
        self.budget = budget
        self.options = {o.code: o for o in task.options}
        self.records = {}
        self.pending = None
        self.cancelled = False

    @property
    def left(self):
        return self.budget - len(self.records)

    def request(self, code, reason):
        if self.cancelled:
            raise ValueError("本次复核已取消")
        if code not in self.options or not reason.strip():
            raise ValueError("候选不属于本任务或缺少查验依据")
        if self.pending:
            raise ValueError("先核对上一笔回执")
        if code in self.records:
            return self.records[code]
        if self.left <= 0:
            raise ValueError("本次查验预算已用尽")
        self.pending = code, reason
        return None

    def receive(self, code, result):
        if code in self.records:
            if result != self.records[code]:
                raise ValueError("同一候选收到不一致回执，停止更新")
            return
        if not self.pending or code != self.pending[0]:
            raise ValueError("回执与最近一次请求不符")
        if result.get("判定") not in (PASS, FAIL, OPEN):
            raise ValueError("回执缺少有效判定")
        self.records[code] = dict(result)
        self.pending = None

    def decide(self, goal):
        order = self.task.rank(goal)
        states = {o.code: self.records.get(o.code, {}).get("判定", UNSEEN) for o in order}
        passed = [o for o in order if states[o.code] == PASS]
        best = min(passed, key=lambda o: o.count) if passed else None
        # 已核未决不能重复消耗查验数，但可能阻止认定最少件数。
        relevant = [o for o in order if not best or (goal == FEWER and o.count < best.count)]
        unseen = [o for o in relevant if states[o.code] == UNSEEN]
        uncertain = any(states[o.code] == OPEN for o in relevant)
        next_code = None
        if self.cancelled:
            reason = "已取消"
        elif self.pending:
            reason = "待核对回执"
        elif unseen and self.left:
            reason = "继续查验"
            next_code = unseen[0].code
        elif unseen:
            reason = "预算到限"
        elif uncertain:
            reason = "证据不足"
        elif best:
            reason = "达到目标"
        else:
            reason = "候选均未通过"
        return dict(任务=self.task.name, 目标=goal, 条件=asdict(self.task.case),
                    候选状态=states, 后续=reason, 下次查验=next_code, 剩余次数=self.left,
                    已核通过案=best.code if best else None,
                    最低件数已证实=bool(goal == FEWER and best and not uncertain and not unseen))
