"""Behavior changes on counterexamples, recovery and uncertainty. No user project is opened."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import unittest

import research_agent as agent
import research_design as design
import test_research_inquiry as demo

HERE = Path(__file__).resolve().parent


def task():
    return dict(
        应交=["恢复正文", "核实附图"], 已核={"恢复正文": "原件与修订稿的比较"},
        次数=6, 单位="分钟",
        方案={
            "逐份核对": dict(方式="现有", 覆盖={"核实附图": "原图、图序和题名"},
                           投入=dict(一次=0, 单次=4, 维护=0)),
            "自动比图": dict(方式="自动化", 覆盖={"核实附图": "核对图序、原图和题名"},
                           简化="只核受影响的图", 试用="换图和保留图的成对试排",
                           风险="编码变化后复查图源", 诊断="文档和图序", 停止="中断后保留原稿",
                           恢复="回查原图后继续", 投入=dict(一次=22, 单次=1, 维护=2)),
        },
    )


class Choices(unittest.TestCase):
    def setUp(self):
        self.q = task()
        self.manual = self.q["方案"]["逐份核对"]
        self.auto = self.q["方案"]["自动比图"]

    def test_reuse_then_reopen_only_affected(self):
        self.q["已核"]["核实附图"] = "已逐幅复查"
        copy = deepcopy(self.q)
        self.assertFalse(design.work_choice(self.q)["比较"])
        self.assertEqual(copy, self.q)
        del self.q["已核"]["恢复正文"]
        r = design.work_choice(self.q)
        self.assertEqual(r["尚缺"], ["恢复正文"])
        self.assertFalse(r["建议"])

    def test_frequency_maintenance_and_tie(self):
        for n, choice in [(6, "逐份核对"), (8, "逐份核对"), (10, "自动比图")]:
            r = design.work_choice(dict(self.q, 次数=n))
            self.assertEqual(r["建议"], [choice])
            self.assertEqual(r["比较"]["自动比图"]["合计"], str(n+24))
        self.auto["投入"]["维护"] = 9
        self.assertEqual(design.work_choice(dict(self.q, 次数=10))["建议"], ["逐份核对"])

    def test_cheap_automation_without_proof_is_not_recommended(self):
        for k in ("简化", "试用", "风险", "诊断", "停止", "恢复"):
            q = deepcopy(self.q)
            q["次数"] = 100
            del q["方案"]["自动比图"][k]
            r = design.work_choice(q)
            self.assertEqual(r["建议"], ["逐份核对"])
            self.assertEqual(r["比较"]["自动比图"]["缺依据"], [k])

    def test_scope_and_permission_precede_cost(self):
        self.q["次数"] = 100
        self.auto["限制"] = ["外发未授权"]
        self.assertEqual(design.work_choice(self.q)["建议"], ["逐份核对"])
        self.q["应交"].append("独立核查")
        self.assertFalse(design.work_choice(self.q)["建议"])
        self.q["方案"]["双人"] = dict(方式="协作", 覆盖={"核实附图": "原图复读", "独立核查": "另核源表"},
                                     投入=dict(一次=0, 单次=9, 维护=0))
        self.assertFalse(design.work_choice(self.q)["建议"])
        self.q["方案"]["双人"]["新增核查"] = "独立提取原始记录，核对图中样本遗漏"
        self.assertEqual(design.work_choice(self.q)["建议"], ["双人"])

    def test_single_option_does_not_prove_a_saving(self):
        del self.q["方案"]["逐份核对"]
        r = design.work_choice(self.q)
        self.assertEqual(r["建议"], ["自动比图"])
        self.assertFalse(r["有同口径比较"])
        self.q["方案"]["需外发"] = dict(self.manual, 限制=["未获准"])
        self.assertFalse(design.work_choice(self.q)["有同口径比较"])
        self.q["方案"]["手工"] = self.manual
        self.assertTrue(design.work_choice(self.q)["有同口径比较"])

    def test_missing_cost_is_not_zero(self):
        del self.manual["投入"]
        r = design.work_choice(self.q)
        self.assertFalse(r["建议"])
        self.assertCountEqual(r["可行"], self.q["方案"])
        self.assertNotIn("合计", r["比较"]["逐份核对"])
        del self.q["次数"]
        self.assertFalse(design.work_choice(self.q)["建议"])

    def test_cost_and_scope_integrity(self):
        for bad in (-1, True, "5", float("inf")):
            with self.assertRaises(ValueError):
                design.work_choice(dict(self.q, 次数=bad))
            q = deepcopy(self.q)
            q["方案"]["自动比图"]["投入"]["一次"] = bad
            with self.assertRaises(ValueError):
                design.work_choice(q)
        for changes in ({"应交":[]}, {"已核":{"另题":"另一份文件"}}, {"单位":""}, {"应交":["A","A"]}):
            with self.assertRaises(ValueError):
                design.work_choice(dict(self.q, **changes))

    def test_documented_example_and_read_only_cli(self):
        doc = (HERE.parent/"references/architecture/research-agent.md").read_text(encoding="utf8")
        query = json.loads(doc.split("~~~json",1)[1].split("~~~",1)[0])
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as d:
            r = subprocess.run([sys.executable, "-B", "-X", "utf8", str(HERE/"research_agent.py"),
                                "--project", d, "compare", "-"], cwd=d, capture_output=True,
                               input=json.dumps(query).encode(), timeout=30)
            self.assertEqual(r.returncode,0,r.stderr)
            self.assertEqual(json.loads(r.stdout)["建议"],["逐份核对"])
            self.assertEqual(list(Path(d).iterdir()),[])


class FollowThrough(unittest.TestCase):
    def setUp(self):
        self.p = demo.Project()
        self.p.setUp()
        self.addCleanup(self.p.doCleanups)
        self.plan = dict(self.p.plan, 模型=demo.network(), 观测=self.p.obs)

    def step(self, plan=None, **kwargs):
        return agent.summary(self.p.step(plan,**kwargs))

    def test_science_is_complete_but_result_is_not(self):
        first = self.step(dict(self.plan, 应查成果={"摘要":["净挠度"]}))
        self.assertTrue(first["研究目标达到"])
        self.assertFalse(first["工作取舍"]["已登记工作可收尾"])
        self.assertEqual(first["工作取舍"]["未结"], {"成果":["摘要"]})
        line = "跨中净挠度为 2.8～4.0 mm。"
        path = self.p.root/"稿.md"
        path.write_text(line,encoding="utf8")
        entry = {"摘要": dict(引用=["净挠度"], 文件=path.name, 短引=[line])}
        registered = self.step(成果=entry)
        self.assertFalse(registered["工作取舍"]["已登记工作可收尾"])
        ok = self.step(更新=["摘要"])
        self.assertTrue(ok["工作取舍"]["已登记工作可收尾"])
        path.write_text(line.replace("mm","MPa"),encoding="utf8")
        reopened = self.step()
        self.assertFalse(reopened["工作取舍"]["已登记工作可收尾"])
        self.assertEqual(first["判断"],reopened["判断"])
        self.assertEqual(reopened["工作取舍"]["未结"]["成果"],["摘要"])

    def test_all_hypotheses_can_fail_and_evidence_can_reopen(self):
        first = self.step(self.p.bad())
        self.assertFalse(first["判断"])
        self.assertEqual(first["工作取舍"]["当前"],"重审共同前提")
        obs = self.p.pair("重测", [3.2,3.5], [0,0.1])
        changed = self.step(补证={"跨中":obs["跨中"]})
        self.assertEqual(changed["判断"],["乙"])
        self.assertTrue(changed["工作取舍"]["已登记工作可收尾"])

    def test_reuse_feasible_trial_and_react_to_changed_resources(self):
        r = self.step(self.p.work())
        same = self.step()
        self.assertNotEqual(r["工作取舍"]["当前"],same["工作取舍"]["当前"])
        self.assertEqual(same["干预设计"]["可预约"]["行动"],"直接读")
        limited = self.step(委托变更=dict(决定人="委托人", 条件=dict(额度=0), 依据="预算调整"))
        self.assertIsNone(limited["干预设计"]["可预约"])
        self.assertFalse(limited["工作取舍"]["已登记工作可收尾"])
        self.assertFalse(limited["履约"]["预约"])

    def test_current_result_does_not_clear_unresolved_impact(self):
        row = self.p.step(self.plan)
        r = agent.summary(row)
        self.assertTrue(r["研究目标达到"])
        report = dict(row["核读"], 待补证=["回查同源项目的撤回记录"])
        check = design.next_step(self.plan, {}, report, {}, {}, {}, {})
        self.assertFalse(check["已登记工作可收尾"])
        self.assertEqual(check["未结"]["依据"],report["待补证"])
        self.assertEqual(r["原问"],self.plan["原问"])

    def test_duplicate_failure_and_new_evidence(self):
        item = dict(self.p.bad(), 判据=[dict(self.p.bad()["判据"][0],
                     预测={"甲":[5,7],"乙":[6,9]})])
        first = self.step(item)
        again = self.step()
        self.assertNotEqual(first["工作取舍"]["当前"],again["工作取舍"]["当前"])
        self.assertFalse(again["工作取舍"]["已登记工作可收尾"])
        self.assertTrue(again["待补证"])
        changed = self.p.pair("补测", [5.2,5.4], [0,0.1])
        last = self.step(补证={"跨中":changed["跨中"]})
        self.assertTrue(last["工作取舍"]["已登记工作可收尾"])
        self.assertEqual(last["判断"],["甲"])

    def test_booking_does_not_count_as_fulfilment(self):
        self.step(self.p.work())
        r = self.step(预约=dict(编号="试1", 行动="直接读", 测点=["百分表"], 授权依据="演练"))
        self.assertEqual(r["工作取舍"]["未结"]["已有预约"], ["试1"])
        self.assertFalse(r["工作取舍"]["已登记工作可收尾"])
        self.assertIn("复核读数", r["工作取舍"]["未结"]["承诺"])

    def test_human_hold_is_not_silently_overridden(self):
        ok = self.step(self.plan)
        self.assertTrue(ok["工作取舍"]["已登记工作可收尾"])
        pending = self.step(决定={"净挠度":"暂缓"})
        self.assertEqual(pending["工作取舍"]["未结"]["待定主张"], ["净挠度"])
        self.assertFalse(pending["工作取舍"]["已登记工作可收尾"])
        self.assertTrue(self.step(决定={"净挠度":"采纳读数"})["工作取舍"]["已登记工作可收尾"])


if __name__=="__main__":
    unittest.main(verbosity=2)
