"""新变量、可辨识性、干预、撤回与跨题迁移的行为测试。所有材料只在临时项目中。"""
from contextlib import redirect_stdout
from io import StringIO
import itertools
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import research_agent as agent
import research_methods as methods
import research_model as model


def sensor(combo, cost=1, error=0):
    return dict(单位="mm", 组合=combo, 等级="合成", 参考系="地面", 窗口=[0, 10], 代价=cost, 误差=error)


def network():
    return dict(量={"净挠度": dict(单位="mm", 定义="跨中相对支座读数", 预测={"甲": [1, 2], "乙": [3, 4]}),
                   "刚移": dict(单位="mm", 定义="同步支座下沉")},
                通道={"跨中": sensor({"净挠度": 1, "刚移": 1}), "支座": sensor({"刚移": 1})})


def commission():
    return dict(研究者="委托人", 负责人="前手", 额度=12, 期限=8, 资源=["仪器", "工位"],
                许可=["加一级", "直接读", "备用"], 承诺=["复核读数", "报告未决项"])


def controlled():
    spec = network()
    spec["量"]["净挠度"]["预测"] = {"甲": dict(基值=[1, 2], 斜率=[0, 0]),
                                    "乙": dict(基值=[1, 2], 斜率=[2, 2])}
    spec["控制"] = dict(名称="荷载增量", 单位="kN", 基准=0, 范围=[0, 2])
    spec["通道"]["百分表"] = sensor({"净挠度": 1}, 1)
    return spec


def proposals():
    return {"直接读": dict(水平=1, 可布置=["百分表"], 时段=[1, 3], 资源=["仪器"]),
            "加一级": dict(水平=1, 可布置=["跨中", "支座"], 时段=[1, 3], 资源=["仪器"], 费用=1,
                         分支=[dict(资源=["工位"], 费用=2), dict(资源=[], 费用=1)]),
            "备用": dict(水平=2, 可布置=["跨中", "支座"], 时段=[4, 7], 资源=["仪器"], 费用=6)}


class Project(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = methods.default_path(self.root)
        self.plan = dict(任务="梁1", 原问="哪种解释与变形相容", 对象="梁", 工况="加载一", 研究量="净挠度")
        self.raw = dict(参考系="地面", 窗口=[0, 10], 单位="mm", 等级="合成", 对象="梁", 工况="加载一")
        self.obs = self.pair("初", [6, 7], [3, 3.2])

    def put(self, name, value):
        path = self.root / (name + ".json")
        path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf8")
        return path.name

    def pair(self, prefix, mid, base, **kwargs):
        return {k: self.put(prefix+k, dict(self.raw, 指标=k, 来源=prefix+k, 区间=value, **kwargs))
                for k, value in (("跨中", mid), ("支座", base))}

    def step(self, plan=None, key="梁1", **kwargs):
        folder = self.store.parent / "cases" / (plan["任务"] if plan else key)
        previous = agent.latest(folder)
        row = agent.advance(self.root, previous, plan, kwargs)
        row["轮次"] = previous.get("轮次", 0) + 1
        agent.publish(folder, row)
        return row

    def bad(self):
        rule = dict(指标="跨中", 窗口=[0, 10], 单位="mm", 等级="合成", 资料=self.obs["跨中"],
                    预测={"甲": [1, 2], "乙": [3, 4]})
        return dict(self.plan, 目标="区分解释", 判据=[rule])

    def work(self, name="梁1"):
        return dict(self.plan, 任务=name, 模型=controlled(), 干预=proposals(), 委托=commission())

    def test_all_fail_new_variable_then_new_premise(self):
        self.assertEqual(self.step(self.bad())["核读"]["判断"], [])
        r = self.step(补证={"支座": "未到.json"})["核读"]
        self.assertEqual(r["判断"], [])
        self.assertIn("支座", str(r["待补证"]))
        r = self.step(补证=self.obs)["核读"]
        self.assertEqual(r["补问"][0]["候选量与必要区间相交"]["支座"], ["乙"])
        self.assertEqual(r["判断"], [])
        r = self.step(修订=dict(原因="支座同步下沉", 模型=network()))["核读"]
        self.assertEqual(r["判断"], ["乙"])
        self.assertEqual(r["初判"]["判断"], [])
        self.assertEqual(r["检验性质"], "已有材料回查")
        self.assertEqual(json.loads(r["主张"]["净挠度"]["数值"]), [2.8, 4])
        self.assertNotIn("净挠度", self.step(撤回=["支座"])["核读"]["主张"])
        with self.assertRaises(ValueError):
            self.step(恢复={"支座": dict(原件=self.obs["跨中"], 依据="错源")})
        r = self.step(恢复={"支座": dict(原件=self.obs["支座"], 依据="核实同一支座")})
        self.assertEqual(r["核读"]["判断"], ["乙"])

    def test_open_question_groups_materials_and_finds_scoped_relation(self):
        idea = self.put("假说", dict(对象="梁", 工况="加载一", 模型=network()))
        other = self.put("另题", dict(对象="梁", 工况="加载二", 模型=controlled()))
        plan = dict(任务="初问", 原问=self.plan["原问"], 研究量="净挠度", 材料=list(self.obs.values()), 知识库=[other, idea])
        r = self.step(plan)
        self.assertEqual(r["任务书"]["对象"], "梁")
        self.assertIn("关系依据1", r["核读"]["依赖"]["相容解释"])
        self.assertEqual(r["核读"]["判断"], ["乙"])
        self.put("假说", dict(对象="梁", 工况="加载一", 模型=controlled()))
        self.assertFalse(self.step(key="初问")["核读"]["交付达到"])

    def test_existing_material_revisited_after_refutation(self):
        idea = self.put("假说", dict(对象="梁", 工况="加载一", 模型=network()))
        plan = dict(self.bad(), 材料=list(self.obs.values()), 知识库=[idea])
        r = self.step(plan)["核读"]
        self.assertEqual(r["判断"], ["乙"])
        self.assertEqual(r["初判"]["判断"], [])
        self.assertEqual(r["检验性质"], "已有材料回查")
        self.assertEqual(self.step()["核读"]["判断"], ["乙"])

    def test_disambiguate_without_cherry_picking(self):
        names = [*self.obs.values(), *self.pair("旁", [2, 3], [3, 4], 对象="桁架").values()]
        plan = dict(任务="初问", 原问="如何建立同组测量", 材料=names)
        potential = self.step(plan)["核读"]
        self.assertFalse(potential["主张"])
        self.assertFalse(potential["交付达到"])
        r = self.step(dict(self.plan, 模型=network(), 材料=names))["核读"]
        self.assertEqual(r["判断"], ["乙"])
        doubles = self.pair("副", [1, 1], [0, 0])
        multiple = self.step(dict(self.plan, 任务="同名", 模型=network(), 材料=names+list(doubles.values())))
        self.assertFalse(multiple["核读"]["交付达到"])

    def test_joint_constraints_and_conflicting_measurements(self):
        spec = network()
        spec["量"]["刚移"]["预测"] = {"甲": [0, 0], "乙": [0, 0]}
        r = self.step(dict(self.plan, 模型=spec, 观测={"跨中": self.obs["跨中"]}))["核读"]
        self.assertEqual(r["判断"], [])
        self.assertIn("共同前提", str(r["待补证"]))
        spec["通道"]["冗余"] = sensor({"刚移": 1})
        conflict = self.put("反例", dict(self.raw, 指标="冗余", 区间=[1, 1], 来源="另一量测"))
        r = self.step(修订=dict(原因="补一通道", 模型=spec), 补证=dict(self.obs, 冗余=conflict))["核读"]
        self.assertNotIn("相容解释", r["主张"])
        self.assertEqual(set(r["主张"]), {"支座", "跨中", "冗余"})
        self.assertFalse(r["交付达到"])

    def test_no_mixed_experiment_scale_or_reference(self):
        for key, value in (("对象", "梁乙"), ("等级", "实测"), ("窗口", [2, 4]), ("单位", "μm"),
                           ("参考系", "随动")):
            spec = self.pair("改", [6, 7], [3, 3.2], **{key: value})
            r = self.step(dict(self.plan, 任务=key, 模型=network(), 观测=spec))["核读"]
            self.assertNotIn("净挠度", r["主张"])
            self.assertIn(key, str(r["待补证"]))
        bad = network()
        bad["通道"]["支座"]["单位"] = "μm"
        with self.assertRaises(ValueError):
            self.step(dict(self.plan, 模型=bad))
        with self.assertRaises(ValueError):
            self.step(dict(self.plan, 模型=network(), 观测={"跨中":"../越界.json"}))

    def test_unique_quote_must_still_match(self):
        file = self.root / "定义.txt"
        file.write_text("两端同步下沉", encoding="utf8")
        relation = dict(network(), 依据=[dict(原件=file.name, 短引="同步下沉", 用途="定义共同位移")])
        r = self.step(dict(self.plan, 模型=relation, 观测=self.obs))
        self.assertTrue(r["核读"]["交付达到"])
        file.write_text("两端不同步下沉", encoding="utf8")
        for _ in range(2):
            self.assertFalse(self.step()["核读"]["交付达到"])
        self.assertIn("支座", self.step()["核读"]["主张"])

    def test_most_economical_identifying_set_and_feedback(self):
        r = self.step(self.work())
        self.assertEqual(r["核读"]["干预设计"]["可预约"]["测点"], ["百分表"])
        r = self.step(反馈={"直接读": dict(依据="安装冲突", 可布置=[])})
        best = r["核读"]["干预设计"]["可预约"]
        self.assertEqual(best["费用"], 5)
        self.assertEqual(best["测点"], ["支座", "跨中"])
        self.assertEqual(best["测法"][0]["权重"], {"跨中": 1, "支座": -1})
        r = self.step(交接=dict(移交="前手", 接手="乙", 资源=["仪器"]))
        self.assertEqual(r["核读"]["干预设计"]["可预约"]["行动"], "备用")
        r = self.step(交接=dict(移交="乙", 接手="丙", 资源=[]))
        self.assertIsNone(r["核读"]["干预设计"]["可预约"])
        self.assertEqual(len(r["履约"]["交接"]), 2)
        self.assertEqual(r["履约"]["未履行"], commission()["承诺"])

    def test_resource_conflict_no_double_booking_repeat_or_overdraft(self):
        self.step(self.work())
        req = dict(编号="a", 行动="直接读", 测点=["百分表"], 授权依据="测试预约")
        self.step(预约=req)
        other = self.step(self.work("梁2"))
        self.assertEqual(other["核读"]["干预设计"]["可预约"]["行动"], "备用")
        with self.assertRaises(ValueError):
            self.step(key="梁2", 预约=req)
        with self.assertRaises(ValueError):
            self.step(预约=req)
        self.step(委托变更=dict(决定人="委托人", 依据="撤回", 条件=dict(许可=[])))
        late = dict(编号="a", 发生=2, 知晓=7, 状态="完成", 依据="迟报", 实耗=1, 执行人="前手")
        r = self.step(实况=late)
        self.assertEqual(r["履约"]["余额"], 11)
        self.assertIn("a", r["履约"]["待补救"])
        with self.assertRaises(ValueError):
            self.step(实况=late)
        self.assertEqual(self.step(key="梁2")["核读"]["干预设计"]["可预约"]["行动"], "直接读")
        with self.assertRaises(ValueError):
            self.step(依据轮次=1, 履行={"复核读数": "旧版"})

    def test_closed_intervals_prevent_false_discrimination(self):
        spec = controlled()
        for v in spec["通道"].values():
            v["误差"] = .5
        opts = proposals()
        r = self.step(dict(self.work(), 模型=spec, 干预=opts))
        self.assertEqual(r["核读"]["干预设计"]["可预约"]["行动"], "备用")
        with self.assertRaises(ValueError):
            self.step(反馈={"备用": dict(水平=9, 依据="改题")})
        with self.assertRaises(ValueError):
            self.step(委托变更=dict(决定人="接手者", 依据="擅改", 条件=dict(额度=77)))

    def test_exact_projection_vs_enumerating_all_corners(self):
        for a, b in itertools.product([-2, -.1, .2, 3], repeat=2):
            A = {"u": {"x": 1, "y": a}, "v": {"y": b}}
            weights = model.solve(A, "x")
            obs = {"u": [-.3, 1.6], "v": [.1, .3]}
            bounds = model.combine(weights, obs)
            corners = [u - a*v/b for u, v in itertools.product(*obs.values())]
            self.assertAlmostEqual(min(corners), bounds[0])
            self.assertAlmostEqual(max(corners), bounds[1])
            spec = {"量": {"x": {}, "y": {}}, "通道": {k: {"组合": v} for k, v in A.items()}}
            self.assertFalse(model.compatible(spec, obs, {"x": [bounds[1]+.1, bounds[1]+2]}))
            self.assertTrue(model.compatible(spec, obs, {"x": [bounds[0], bounds[1]]}))

    def test_precommitted_records_not_posthoc_validation(self):
        q = dict(self.plan, 模型=network())
        self.step(q)
        self.step()
        r = self.step(补证=self.obs)["核读"]
        self.assertEqual(r["预登记轮次"], 1)
        self.assertEqual(r["判断"], ["乙"])
        new = network()
        new["量"]["净挠度"]["预测"]["甲"] = [2, 3]
        r = self.step(修订=dict(原因="重估界限", 模型=new))["核读"]
        self.assertIsNone(r["预登记轮次"])
        self.assertEqual(r["检验性质"], "已有材料回查")

    def test_shared_withdrawal_reaches_derived_uses(self):
        uses = {"正文": {"引用": ["相容解释"]}, "表": {"引用": ["跨中"]}, "英文图注": {"引用": ["净挠度"]}}
        q = dict(self.plan, 模型=network(), 观测=self.obs, 成果=uses)
        self.step(q)
        self.step(dict(q, 任务="另一处"))
        self.step(撤回=["支座"])
        check = self.step(key="另一处")
        self.assertIn("支座", check["同源撤回"])
        self.assertEqual(set(check["对照"]["可沿用"]), {"表"})
        self.assertFalse(check["核读"]["交付达到"])
        self.step(恢复={"支座": dict(原件=self.obs["支座"], 依据="复读支座与跨中同一窗口")})
        self.assertEqual(set(self.step(key="另一处")["对照"]["可沿用"]), set(uses))

    def method(self, *args, code=0):
        with redirect_stdout(StringIO()) as buf:
            rc = methods.main(["--methods", str(self.store), "--method", methods.LINEAR, *args])
        self.assertEqual(rc, code)
        return json.loads(buf.getvalue())

    def entry(self, key, delta, synthetic=False):
        # 仅在隔离夹具中模拟提供者字段。该身份和标签没有科研效力。
        spec = network()
        kind = "合成" if synthetic else "有限元"
        for sensor in spec["通道"].values():
            sensor["等级"] = kind
        obs = self.pair(key, delta, [0, 0], 等级=kind)
        return dict(id=key, 来源=key, 试件族=key, 基础设计=key, 任务书=dict(self.plan, 模型=spec, 观测=obs))

    def qualify(self, synthetic=False, omit=False):
        samples = [dict(self.entry("错", [3, 4], synthetic), 旧答=["甲"], 参照=["乙"]),
                   dict(self.entry("留", [1, 2], synthetic), 旧答=["甲"], 参照=["甲"])]
        part = ["--part", "知识"]
        self.method("stop", *part, "--reason", "遗漏参考系")
        path = self.root / self.put("修订", samples)
        self.method("revise", *part, "--cause", "省略支座", "--change", "推导相对量", "--cases", str(path))
        fresh = [dict(self.entry("新1", [3, 3.5], synthetic), 属性="有限元"),
                 dict(self.entry("新2", [1, 3.5], synthetic), 属性="有限元")]
        file = self.root / self.put("首答", fresh)
        result = self.method("predict", *part, "--input", str(file))
        answers = {"新1": ["乙"], "新2": ["乙", "甲"]}
        self.assertEqual(result["首答"], answers)
        if omit:
            del answers["新2"]
        proof = dict(答案=answers, 未预先揭示=True, 独立复核人="临时夹具", 核对依据="受控端点测试")
        path = self.root / self.put("揭示", proof)
        return self.method("verify", *part, "--answers", str(path), code=int(synthetic or omit))

    def test_revised_method_really_used_on_a_different_reading(self):
        self.assertEqual(self.qualify()["状态"], "已复验")
        obs = self.pair("再换", [4.6, 4.9], [3, 3.2], 等级="有限元")
        row = self.step(dict(self.plan, 观测=obs))
        self.assertIn("沿用", row["任务书"])
        self.assertEqual(row["核读"]["判断"], ["甲"])
        self.assertNotIn("沿用", self.step(dict(self.plan, 任务="域外", 工况="加载二", 观测=obs))["任务书"])
        self.put("揭示", {"失效": True})
        r = self.step()["核读"]
        self.assertFalse(r["方法"]["知识"]["可用"])
        self.assertEqual(set(r["主张"]), set(obs))
        self.assertNotIn("沿用", self.step(dict(self.plan, 任务="再次接手", 观测=obs))["任务书"])

    def test_rehearsal_does_not_certify(self):
        self.assertIn("演练", self.qualify(synthetic=True)["未通过原因"])

    def test_reference_denominator_cannot_shrink(self):
        result = self.qualify(omit=True)
        self.assertEqual(result["状态"], "停用")
        self.assertEqual(result["覆盖核对"]["缺题"], ["新2"])

    def test_project_transaction_and_crash_before_commit(self):
        with agent.transaction(self.root):
            with self.assertRaises(ValueError):
                with agent.transaction(self.root):
                    self.fail("重复占用")
        self.assertFalse((self.store.parent / "cases.lock").exists())
        with self.assertRaises(ValueError):
            with agent.transaction(self.root):
                raise ValueError("中断")
        with agent.transaction(self.root):
            self.step(self.work())


    def test_interventions_have_their_own_conditions_and_frozen_predictions(self):
        q = self.work()
        q["共用解释"] = dict(依据="受控演练的同一弹性分支", 保持=["试件", "零点", "支承"])
        q["干预"]["加一级"]["复核工况"] = "加载二"
        q["观测"] = self.pair("基", [1, 2], [0, 0], 控制=dict(名称="荷载增量", 单位="kN", 水平=0))
        old = self.step(q)
        self.assertEqual(old["核读"]["判断"], ["甲", "乙"])
        obs = self.pair("新", [3, 3.5], [0, 0], 工况="加载二", 控制=dict(名称="荷载增量", 单位="kN", 水平=1))
        r = self.step(反馈={"加一级": dict(记录=obs, 依据="另取同一件第二级资料")})["核读"]
        self.assertEqual(r["干预核查"]["加一级"]["性质"], "本地先登记后核读")
        self.assertEqual(r["原工况判断"], ["甲", "乙"])
        self.assertEqual(r["判断"], ["乙"])
        self.assertTrue(r["交付达到"])
        self.assertEqual(self.step()["核读"]["判断"], ["乙"])
        self.assertFalse(self.step(撤回=["加一级/跨中"])["核读"]["交付达到"])
        q.pop("共用解释")
        q["干预"]["加一级"]["记录"] = obs
        q["任务"] = "仅对照"
        r = self.step(q)["核读"]
        self.assertNotIn("跨工况相容解释", r["主张"])
        self.assertEqual(r["判断"], ["甲", "乙"])

    def test_contrast_sign_includes_zero_in_both(self):
        spec = network()
        spec["量"]["净挠度"]["预测"] = {"甲": {"上界": 0}, "乙": {"下界": 0}}
        for i, expected in ((-1, ["甲"]), (0, ["甲", "乙"]), (1, ["乙"])):
            obs = self.pair(str(i), [i, i], [0, 0])
            r = self.step(dict(self.plan, 任务="偏差"+str(i), 模型=spec, 观测=obs))["核读"]
            self.assertEqual(r["判断"], expected)

    def test_two_assignments_explain_exactly_the_same_reading(self):
        from fractions import Fraction
        obs = self.pair("同读数", [6, 6], [0, 0])
        r = self.step(dict(self.plan, 模型=network(), 观测={"跨中": obs["跨中"]}))["核读"]
        examples = r["相容状态示例"]
        self.assertEqual(set(examples), {"甲", "乙"})
        self.assertNotEqual(examples["甲"]["刚移"], examples["乙"]["刚移"])
        for sample in examples.values():
            self.assertEqual(sum(Fraction(v) for v in sample.values()), 6)

    def test_csv_locator_rejects_reversed_or_forged_observation(self):
        raw = self.root / "同步.csv"
        raw.write_text("帧,甲,乙\n1,6.25,3.05\n2,2,1\n", encoding="utf8")
        spec = network()
        for key, col in (("跨中", "甲"), ("支座", "乙")):
            spec["通道"][key].update(列=col, 筛选={"帧": "1"})
            path = self.root / self.obs[key]
            value = json.loads(path.read_bytes())
            value["原始记录"] = dict(列=col, 位置="第1帧", 原件=raw.name, 摘要=agent.digest(raw), 筛选={"帧":"1"})
            path.write_text(json.dumps(value), encoding="utf8")
        q = dict(self.plan, 模型=spec, 观测=self.obs)
        self.assertEqual(self.step(q)["核读"]["判断"], ["乙"])
        path = self.root / self.obs["支座"]
        value = json.loads(path.read_bytes())
        value["原始记录"]["列"] = "甲"
        value["区间"] = [6.25, 6.25]
        path.write_text(json.dumps(value), encoding="utf8")
        self.assertFalse(self.step()["核读"]["交付达到"])
        raw.write_text("帧,甲,乙\n1,6.25,3.05\n", encoding="utf8")
        self.assertNotIn("跨中", self.step()["核读"]["主张"])

    def test_decisions_and_past_distribution_are_independent(self):
        file = self.root / "图注.md"
        file.write_text("同一窗口仅乙相容", encoding="utf8")
        uses = {"图注": dict(引用=["相容解释"], 文件=file.name, 短引=["仅乙相容"])}
        plan = dict(self.plan, 委托=commission(), 模型=network(), 观测=self.obs, 成果=uses)
        self.step(plan)
        approval = {"图注": dict(许可="同意发布", 生效=4, 决定人="委托人", 依据="演练")}
        with self.assertRaises(ValueError):
            self.step(决定={"跨中":"采纳读数"}, 成果处置=approval)
        with self.assertRaises(ValueError):
            self.step(决定={"相容解释":"采纳读数"})
        r = self.step(决定={"相容解释":"采纳推断"}, 成果处置=approval)
        self.assertNotIn("已使用", r["成果处置"]["图注"])
        release = dict(发生=5, 知晓=6, 文件版本=agent.digest(file), 依据="演练使用")
        self.step(已使用={"图注":release})
        r = self.step(撤回=["支座"])
        self.assertTrue(r["成果处置"]["图注"]["需补救"])
        self.assertEqual(r["成果处置"]["图注"]["许可"], "待重审")
        self.assertEqual(r["成果处置"]["图注"]["已使用"][0]["发生"], 5)
        self.step(成果补救={"图注":"演练追回"})
        self.assertFalse(self.step()["成果处置"]["图注"]["需补救"])

    def test_revised_source_does_not_move_withdrawal_to_a_different_file(self):
        base = dict(self.plan, 模型=network(), 观测=self.obs)
        self.step(base)
        self.step(dict(base, 任务="同源"))
        self.step(撤回=["支座"])
        case = self.pair("他", [6, 7], [3.1, 3.2])
        self.step(补证=case)
        self.assertIn("支座", self.step(key="同源")["同源撤回"])
        self.assertIn("相容解释", self.step(key="同源")["失效主张"])
        self.assertNotIn("支座", self.step(dict(base, 任务="另一源", 观测=case))["同源撤回"])

    def test_infer_intervention_without_supplied_levels(self):
        spec = controlled()
        spec["控制"]["范围"] = [-2, 2]
        spec["通道"]["百分表"]["误差"] = .1
        report = self.step(dict(self.plan, 模型=spec))["核读"]
        design = report["干预设计"]
        self.assertIsNone(design["可预约"])
        ranges = [r for r in design["判别范围"] if "百分表" in r["测法"]]
        self.assertEqual({tuple(v["范围"]) for v in ranges}, {(-2, "-3/5"), ("3/5", 2)})
        self.assertIn([False, True], [r["包含端点"] for r in ranges])
        self.assertIn([True, False], [r["包含端点"] for r in ranges])
        self.assertTrue(any(r["可分对数"] for r in design["备选"]))
        self.assertFalse(any(r["可分对数"] for r in design["备选"] if r["水平"] == 0))

    def test_piecewise_bounds_agree_with_forward_prediction(self):
        from fractions import Fraction
        import research_design as design
        spec = controlled()
        spec["控制"].update(基准=1, 范围=[-3, 4])
        path = next(t for t in model.formulas(spec) if t["权重"] == {"百分表":1})
        for slope in ((-2, 1), (-1, -.5), (0, 0), (.25, .75), (.5, 2)):
            spec["量"]["净挠度"]["预测"]["乙"]["斜率"] = list(slope)
            for error in [0, .125, .5]:
                path["最坏误差半宽"] = error
                spec["通道"]["百分表"]["误差"] = error
                expected = model.intervention_ranges(spec, [path], ["甲", "乙"])
                for u in (i / 8 for i in range(-24, 33)):
                    def covers(entry):
                        lo, hi = map(Fraction, entry["范围"])
                        a, b = entry["包含端点"]
                        return (lo < u or (a and lo == u)) and (hi > u or (b and hi == u))
                    actual = design.distinguish(path, model.predictions(spec, u), ["甲", "乙"])
                    self.assertEqual(bool(actual), any(covers(r) for r in expected))

    def test_raw_question_adds_sources_and_defines_scope_without_starting_over(self):
        first = self.step(dict(任务="梁1", 原问="为什么跨中不能直接说明净挠度"))
        self.assertFalse(first["核读"]["交付达到"])
        second = self.step(补证=self.obs)
        self.assertEqual(second["任务书"]["对象"], "梁")
        self.assertEqual(set(second["核读"]["主张"]), {"支座", "跨中"})
        card = self.put("量测关系", dict(对象="梁", 工况="加载一", 模型=network()))
        final = self.step(界定=dict(研究量="净挠度"), 补查=dict(知识库=[card]))
        self.assertEqual(final["核读"]["判断"], ["乙"])
        self.assertEqual(final["任务书"]["原问"], first["任务书"]["原问"])
        with self.assertRaises(ValueError):
            self.step(界定=dict(对象="另一个对象"))

    def test_incomplete_record_preserves_the_other_observation_and_selects_missing_one(self):
        (self.root / self.obs["支座"]).write_text("{", encoding="utf8")
        r = self.step(dict(self.plan, 模型=network(), 观测=self.obs))["核读"]
        self.assertIn("跨中", r["主张"])
        self.assertNotIn("支座", r["主张"])
        self.assertEqual(r["后续任务"][0]["可选最小补测组"], [["支座"]])
        self.assertEqual(r["反思"]["评价"]["未定位"], ["支座"])

if __name__ == "__main__":
    unittest.main()
