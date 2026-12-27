"""只在临时目录模拟资料标记、揭示与接手。这里的通过不代表完成真实盲评。"""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import research_methods as methods

HERE = Path(__file__).resolve().parent


def case(name, frames):
    return dict(id=name, context="单元测试", axis="时间/s", unit="mm", limit=3,
                来源=name, 试件族=name, 基础设计=name, 测点=["左", "右"], frames=frames)


class Inherit(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = methods.default_path(self.root)
        self.base = self.save("原题", [case("反例", [[0,0,0],[1,3,1],[2,4,6]]),
                                    case("保留例", [[0,0,0],[1,2,4],[2,3,5]])])
        self.new = [case("域内", [[0,1,0],[4,1,3],[9,3,5]]), case("域外", [[0,4,0],[4,6,3]])]
        self.truth = dict(独立复核人="模拟身份", 核对依据="测试夹具逐列取值", 未预先揭示=True,
                          答案={"域内": [9, 4, "B"], "域外": "拒判"})
        self.follow = self.save("后题", [case("下一题", [[0,0,0],[5,5,1],[8,5,3]])])

    def save(self, name, data):
        path = self.root / (name + ".json")
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
        return path

    def invoke(self, script, *args, code=0, cwd=None):
        p = subprocess.run([sys.executable, "-B", "-X", "utf8", HERE / script, *args],
                           cwd=cwd or self.root, capture_output=True, encoding="utf8", timeout=20)
        self.assertEqual(p.returncode, code, p.stderr or p.stdout)
        self.assertNotIn("Traceback", p.stderr)
        return p.stderr if code == 2 else json.loads(p.stdout)

    def method(self, *args, **options):
        return self.invoke("research_methods.py", "--methods", self.store, *args, **options)

    def evidence(self, *args, **options):
        return self.invoke("pcsp.py", "evidence", "--资料", self.follow, *args, **options)

    def stop(self, part="工具"):
        self.method("stop", "--part", part, "--reason", "原判断与实测顺序矛盾")

    def revise(self, part="工具"):
        return self.method("revise", "--part", part, "--cause", "终点不含时序",
                           "--change", "逐列核读", "--cases", self.base)

    def predict(self, kind="有限元", part="工具"):
        # 仅模拟外部输入格式。没有向任何项目登记测试资格。
        self.input = self.save("首答材料", [dict(r, 属性=kind) for r in self.new])
        return self.method("predict", "--part", part, "--input", self.input)

    def verify(self, part="工具", code=0):
        return self.method("verify", "--part", part, "--answers", self.save("答案", self.truth), code=code)

    def test_next_session_and_project_boundaries(self):
        self.assertEqual(self.evidence()["顺序"], "A")
        self.assertFalse(self.store.exists())
        self.stop()
        nested = self.root / "下一任务"
        nested.mkdir()
        self.assertIn("停用", self.evidence(cwd=nested, code=2))
        self.assertEqual(set(self.evidence("--仅终点")["主张"]), {"A末值", "B末值"})
        self.invoke("pcsp.py", "research", "--json", "新记录", self.follow, code=2)
        self.invoke("pcsp.py", "evidence", "--逐组", self.follow, code=2)
        self.assertTrue(methods.status(self.store, "first_pair@2")["工具"]["可用"])
        self.assertTrue(methods.status(self.store)["知识"]["可用"])
        self.method("limit", "--part", "工具", "--reason", "绕过复验", "--scope", "新记录", code=2)
        self.assertEqual(self.invoke("pcsp.py", "--methods", self.root / "另一项目.json",
                                     "evidence", "--资料", self.follow)["顺序"], "A")

    def test_scope_does_not_expand_and_knowledge_is_independent(self):
        self.method("limit", "--part", "知识", "--scope", "入口", "--reason", "未确认新对象")
        self.method("limit", "--part", "知识", "--scope", "新记录", "--reason", "扩大范围", code=2)
        self.assertTrue(self.method("status", "--scope", "入口")["知识"]["可用"])
        now = self.evidence()
        self.assertFalse(now["交付达到"])
        self.assertEqual(set(now["主张"]), {"A首达", "B首达", "A末值", "B末值"})
        self.assertNotIn("终点对照", now)
        trace = self.invoke("pcsp.py", "research", "--json", "新记录", self.follow)["下一题"]
        self.assertEqual(trace[-2]["首达坐标"], [5, 8])
        self.assertEqual(trace[-1]["环节"], "J")
        self.stop()
        self.revise("知识")
        self.predict(part="知识")
        self.verify("知识")
        state = self.method("status", "--scope", "新记录")
        self.assertTrue(state["知识"]["可用"])
        self.assertFalse(state["工具"]["可用"])

    def test_restoration_seals_first_answer_and_rechecks_evidence(self):
        self.stop()
        reg = self.revise()
        self.assertEqual(reg["反例"], ["反例"])
        self.assertEqual(reg["应保留例"], ["保留例"])
        self.assertIn("待复验", self.evidence(code=2))
        first = self.predict()
        self.assertEqual(first["首答"], self.truth["答案"])
        self.method("predict", "--part", "工具", "--input", self.input, code=2)
        self.assertEqual(self.verify()["状态"], "已复验")
        self.assertEqual(self.evidence()["顺序"], "A")
        self.assertFalse(methods.status(self.store, scope="保护层")["工具"]["可用"])
        record = self.method("status", "--history")["记录"]
        self.assertEqual([e["动作"] for e in record], ["stop", "revise", "predict", "verify"])
        self.assertEqual(record[2]["首答"], record[3]["揭示"]["答案"])
        self.base.write_text("[]", encoding="utf8")
        self.assertIn("待复验", self.evidence(code=2))

    def test_failure_keeps_original_and_requires_new_material(self):
        self.stop()
        self.revise()
        first = self.predict()
        self.truth["答案"]["域内"][0] = 7
        self.assertEqual(self.verify(code=1)["状态"], "停用")
        self.truth["答案"]["域内"][0] = 9
        self.verify(code=2)
        self.assertEqual(self.method("status", "--history")["记录"][2]["首答"], first["首答"])
        self.revise()
        relabelled = [dict(r, id="另一" + r["id"], 来源="新", 试件族="新", 基础设计="新") for r in self.new]
        self.method("predict", "--part", "工具", "--input", self.save("改名", relabelled), code=2)
        self.evidence(code=2)

    def test_rehearsal_cannot_restore(self):
        self.stop()
        self.revise()
        self.predict("合成")
        self.assertIn("演练", self.verify(code=1)["未通过原因"])
        self.evidence(code=2)

    def test_changed_input_is_rejected(self):
        self.stop()
        self.revise()
        self.predict()
        self.input.write_text("[]", encoding="utf8")
        self.assertEqual(self.verify(code=1)["状态"], "停用")

    def test_incomplete_reveal_or_overlap(self):
        self.stop()
        self.revise()
        rows = deepcopy(self.new)
        rows[0]["基础设计"] = "保留例"
        self.method("predict", "--part", "工具", "--input", self.save("重合", rows), code=2)
        self.predict()
        del self.truth["未预先揭示"]
        self.assertEqual(self.verify(code=1)["状态"], "停用")

    def intervals(self, *args, **options):
        return self.method("--method", "interval@1", *args, **options)

    def specimen(self, name, bounds):
        observations = dict(对象="跨中", 工况="常温", 指标="挠度", 窗口=[1, 5], 单位="mm", 等级="试验")
        raw = self.save(name, dict(observations, 来源=name, 区间=bounds))
        rule = {k: observations[k] for k in ("指标", "窗口", "单位", "等级")}
        rule.update(预测={"甲": [1, 2], "乙": [3, 4]}, 资料=raw.name)
        plan = dict(任务=name, 原问="解释是否相容", 目标="区分解释", 对象="跨中", 工况="常温", 判据=[rule])
        return dict(id=name, 任务书=plan, 来源=name, 试件族=name, 基础设计=name)

    def prepare_intervals(self):
        self.intervals("stop", "--part", "工具", "--reason", "忽略区间重叠")
        rows = [dict(self.specimen("甲一", [1, 1.5]), 旧答=["甲"], 参照=["甲"]),
                dict(self.specimen("乙一", [2, 3]), 旧答=["乙"], 参照=["甲", "乙"])]
        revision = self.intervals("revise", "--part", "工具", "--cause", "把端点接触当作分离",
                                  "--change", "按区间是否相交复核", "--cases", self.save("区间原题", rows))
        self.assertEqual(revision["反例"], ["乙一"])
        self.assertEqual(revision["应保留例"], ["甲一"])
        self.truth["答案"] = {"陌甲": ["乙"], "陌乙": ["乙", "甲"]}
        return [dict(self.specimen("陌甲", [3, 4]), 属性="实测"),
                dict(self.specimen("陌乙", [1.9, 3.1]), 属性="实测")]

    def test_interval_restoration_bound_to_rule_and_evidence(self):
        rows = self.prepare_intervals()
        self.intervals("predict", "--part", "工具", "--input", self.save("区间新题", rows))
        self.intervals("verify", "--part", "工具", "--answers", self.save("区间答案", self.truth))
        plan = self.specimen("下一批", [1, 1.2])["任务书"]
        def available(plan):
            return methods.status(self.store, "interval@1", "跨中", plan=plan)["工具"]["可用"]
        self.assertTrue(available(plan))
        next_run = self.invoke("research_agent.py", "run", self.save("后续任务", plan))
        self.assertEqual(next_run["判断"], ["甲"])
        changed = deepcopy(plan)
        changed["任务"] = "改判据"
        changed["判据"][0]["预测"]["甲"] = [6, 9]
        other = self.invoke("research_agent.py", "run", self.save("另一任务", changed))
        self.assertFalse(other["方法"]["工具"]["可用"])
        self.assertFalse(other["研究目标达到"])
        for key, value in (("指标", "开口"), ("单位", "cm"), ("窗口", [1, 6]), ("预测", {"甲":[0, 1],"乙":[2, 3]})):
            changed = deepcopy(plan)
            changed["判据"][0][key] = value
            self.assertFalse(available(changed))
        self.assertFalse(available(dict(plan, 工况="低温")))
        self.save("陌甲", {})
        self.assertFalse(available(plan))
        self.assertFalse(self.invoke("research_agent.py", "resume", "下一批")["研究目标达到"])

    def test_interval_overlap_and_reveal_failure(self):
        rows = self.prepare_intervals()
        changed = deepcopy(rows)
        changed[0]["任务书"]["判据"][0]["资料"] = "甲一.json"
        self.intervals("predict", "--part", "工具", "--input", self.save("旧资料", changed), code=2)
        rows[0]["属性"] = "合成"
        self.intervals("predict", "--part", "工具", "--input", self.save("演练", rows))
        result = self.intervals("verify", "--part", "工具", "--answers", self.save("区间答案", self.truth), code=1)
        self.assertIn("演练", result["未通过原因"])
        self.assertFalse(self.intervals("status", "--scope", "跨中")["工具"]["可用"])

    def test_interval_needs_an_unresolved_case(self):
        rows = self.prepare_intervals()
        rows[1] = dict(self.specimen("陌乙", [1, 2]), 属性="实测")
        self.truth["答案"]["陌乙"] = ["甲"]
        self.intervals("predict", "--part", "工具", "--input", self.save("无重叠", rows))
        result = self.intervals("verify", "--part", "工具", "--answers", self.save("区间答案", self.truth), code=1)
        self.assertIn("多种", result["未通过原因"])


if __name__ == "__main__":
    unittest.main()
