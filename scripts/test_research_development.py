"""用实际的反例和保留例检查研究输入、取证、稿件与交接。临时目录仅用于合成测试。"""
from copy import deepcopy
import json
from pathlib import Path
import unittest

import research_agent as agent
import test_research_inquiry as demo


class Study(unittest.TestCase):
    def setUp(self):
        p = self.p = demo.Project()
        p.setUp()
        self.addCleanup(p.doCleanups)
        self.q = dict(p.plan, 模型=demo.network(), 观测=p.obs)

    def evidence(self, key, **updates):
        path = self.p.root / self.p.obs[key]
        item = json.loads(path.read_bytes())
        item.update(updates)
        path.write_text(json.dumps(item), encoding="utf8")

    def same_source(self):
        p = self.p
        raw = p.root / "同步.csv"
        raw.write_text("帧,甲,乙\n1,6.25,3.05\n2,6.50,3.00\n", encoding="utf8")
        for k, col in [("跨中", "甲"), ("支座", "乙")]:
            self.q["模型"]["通道"][k].update(列=col)
            self.evidence(k, 原始记录=dict(列=col, 位置="帧1", 原件=raw.name, 摘要=agent.digest(raw), 筛选={"帧": "1"}))
        p.step(self.q)
        obs = dict(p.obs, 支座="另存.json")
        (p.root / obs["支座"]).write_bytes((p.root / p.obs["支座"]).read_bytes())
        p.step(dict(self.q, 任务="副本", 观测=obs))
        other = json.loads((p.root / obs["支座"]).read_bytes())
        other["原始记录"].update(位置="帧2", 筛选={"帧": "2"})
        other_file = p.put("另一帧", other)
        p.step(dict(self.q, 任务="另帧", 观测=dict(p.obs, 支座=other_file)))

    def test_same_source_different_copy_but_not_other_cells(self):
        self.same_source()
        p = self.p
        p.step(撤回=["支座"])
        copy = p.step(key="副本")
        self.assertFalse(copy["核读"]["交付达到"])
        self.assertNotIn("支座", copy["核读"]["主张"])
        self.assertIn("跨中", copy["核读"]["主张"])
        self.assertTrue(p.step(key="另帧")["核读"]["交付达到"])
        p.step(恢复={"支座": dict(原件=p.obs["支座"], 依据="复核原表同一帧")})
        self.assertTrue(p.step(key="副本")["核读"]["交付达到"])

    def test_copy_only_error(self):
        self.same_source()
        self.p.step(撤回=["支座"], 仅撤转录=["支座"])
        self.assertTrue(self.p.step(key="副本")["核读"]["交付达到"])

    def test_batch_mismatch_preserves_readings(self):
        self.evidence("跨中", 批次="a")
        self.evidence("支座", 批次="b")
        r = self.p.step(self.q)["核读"]
        self.assertEqual(set(r["主张"]), {"跨中", "支座"})
        self.assertFalse(r["交付达到"])
        self.assertIn("批次", str(r["待补证"]))
        self.evidence("支座", 批次="a")
        self.assertTrue(self.p.step()["核读"]["交付达到"])

    def test_caption_first_registration(self):
        good = "跨中净挠度为 2.8～4.0 mm，只有乙与记录相容。"
        for i, value in enumerate([good, good.replace("2.8～4.0", "28～40"), good.replace("乙", "甲")]):
            f = self.p.root / f"图注{i}.md"
            f.write_text(value, encoding="utf8")
            uses = {"图注": dict(引用=["相容解释", "净挠度"], 文件=f.name, 短引=[value])}
            r = self.p.step(dict(self.q, 任务=f"稿{i}", 成果=uses))
            self.assertEqual("图注" in r["成果待复核"], i != 0)

    def test_measured_requirement_and_simulation(self):
        a = self.p.step(dict(self.q, 原问="请用同一试件的实际量测给出净挠度区间，须附实测来源。"))["核读"]
        self.assertEqual(a["判断"], ["乙"])
        self.assertFalse(a["交付达到"])
        self.assertTrue(a["后续任务"])
        b = self.p.step(dict(self.q, 任务="演练", 原问="只在合成数据上比较两种预测"))["核读"]
        self.assertTrue(b["交付达到"])

    def test_separation_without_recovering_either_component(self):
        p = self.p
        states = {k: dict(定义=k, 单位="mm", 预测={"甲": [0.1, 0.2], "乙": [0.4, 0.5]}) for k in ("杆变形", "锚端")}
        m = dict(量=states, 通道={"总位移": demo.sensor({"杆变形": 1, "锚端": 1}, error=0.05)})
        q = dict(
            p.plan,
            模型=m,
            研究量="杆变形",
            委托=demo.commission(),
            干预={"直接读": dict(可布置=["总位移"], 时段=[1, 3], 资源=["仪器"])},
        )
        r = p.step(q)["核读"]
        self.assertEqual(r["干预设计"]["可预约"]["测点"], ["总位移"])
        src = p.put("总量", dict(p.raw, 指标="总位移", 来源="试算", 区间=[0.85, 0.95]))
        r = p.step(补证={"总位移": src})["核读"]
        self.assertEqual(r["判断"], ["乙"])
        self.assertNotIn("杆变形", r["主张"])
        other = deepcopy(q)
        other["任务"] = "等价"
        other["模型"]["量"]["锚端"]["预测"] = {"甲": [0.4, 0.5], "乙": [0.1, 0.2]}
        self.assertIsNone(p.step(other)["核读"]["干预设计"]["可预约"])

    def test_tool_stop_releases_dependent_booking(self):
        p = self.p
        p.step(p.work())
        p.step(预约=dict(编号="a", 行动="直接读", 测点=["百分表"], 授权依据="演练"))
        p.method("stop", "--part", "工具", "--reason", "测量方程待核")
        r = p.step()
        self.assertFalse(r["履约"]["预约"])
        self.assertEqual(r["履约"]["预留"], 0)
        self.assertEqual(r["履约"]["余额"], demo.commission()["额度"])

    def test_panels_placed_at_same_width(self):
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        import figure_quality

        for n in (1, 2, 3):
            fig = Figure(figsize=(80 * n / 25.4, 66 / 25.4), dpi=160)
            FigureCanvasAgg(fig)
            for k in range(n):
                ax = fig.add_axes([(k + 0.175) / n, 0.21, 0.74 / n, 0.71])
                ax.plot([0.0, 1.0, 2.0], [1, 2, 3.0], color="navy")
                ax.set(xlabel="Slip (mm)", ylabel="Load (kN)", xticks=[0, 1, 2], yticks=[1, 2, 3])
                ax.tick_params(labelsize=8)
            self.assertFalse(figure_quality.geometry(fig))
        ax.set_position([0.94, 0.3, 0.03, 0.38])
        self.assertTrue(figure_quality.geometry(fig))

    def test_linked_batches_need_real_anchor_and_event(self):
        p = self.p
        for k, v in [("跨中", "a"), ("支座", "b")]:
            self.evidence(k, 批次=v, 加载事件="峰前", 试件编号="梁A")
        ref = p.root / "时钟.md"
        ref.write_text("两个采集卡共用一个时钟，取峰前帧。", encoding="utf8")
        self.q["模型"]["依据"] = [
            dict(
                原件=ref.name,
                短引="共用一个时钟",
                用途="对时",
                窗口=[0, 10],
                对象="梁",
                工况="加载一",
                同步事件="峰前",
                同步批次={"跨中": "a", "支座": "b"},
            )
        ]
        self.assertTrue(p.step(self.q)["核读"]["交付达到"])
        self.evidence("支座", 加载事件="卸载")
        self.assertFalse(p.step()["核读"]["交付达到"])
        self.evidence("支座", 加载事件="峰前")
        ref.write_text("同步待核。", encoding="utf8")
        self.assertFalse(p.step()["核读"]["交付达到"])

    def test_joint_predictions_shared_nuisance(self):
        # 两个通道各自无界，联立后可抵消干扰，仍然不能单独反求甲、乙的各分量。
        from research_model import observable_pairs, predictions, formulas

        states = {k: dict(定义=k, 单位="mm", 预测={"甲": [0.1, 0.2], "乙": [0.4, 0.5]}) for k in ("杆", "锚")}
        states["偏移"] = dict(定义="共同偏移", 单位="mm")
        m = dict(
            量=states,
            通道={
                "总读数": demo.sensor({"杆": 1, "锚": 1, "偏移": 1}, error=0.05),
                "参考": demo.sensor({"偏移": 1}, error=0.05),
            },
        )

        def groups():
            return list(observable_pairs(m, predictions(m), list(m["通道"]), ["甲", "乙"]))

        self.assertFalse([p for p in formulas(m) if p["量"] in ("杆", "锚")])
        self.assertEqual(groups(), [(frozenset(["总读数", "参考"]), ["甲", "乙"])])
        m["通道"]["参考"]["误差"] = 0.15
        self.assertFalse(groups())  # 闭区间恰好相切

    def test_requirements_follow_every_branch(self):
        p = self.p
        self.same_source()
        for key in p.obs:
            self.evidence(key, 等级="试验实测", 试件编号="梁A")
            self.q["模型"]["通道"][key]["等级"] = "试验实测"
        q = dict(self.q, 任务="合格例", 原问="请用同一试件的实际量测给出净挠度区间，须附实测来源。")
        r = p.step(q)["核读"]
        self.assertTrue(r["交付达到"])
        self.assertEqual(r["交付核对"][0]["追至"], sorted(p.obs))
        self.assertTrue(p.step(dict(self.q, 任务="无需", 原问="无需实测，只比较读数"))["核读"]["交付达到"])
        q = dict(q, 任务="不符例", 交付要求=[dict(主张="净挠度", 来源="未采信的另一套仪器")])
        r = p.step(q)["核读"]
        self.assertTrue(r["判别达到"])
        self.assertFalse(r["交付达到"])

    def test_english_table_and_unregistered_claims(self):
        p = self.p
        f = p.root / "两稿.md"
        t = p.root / "表.csv"
        clause = "Net deflection ranged from 2800 to 4000 μm. Only 乙 was consistent with the model."
        f.write_text(clause + "\n\n净位移为 28～40 mm。", encoding="utf8")
        t.write_text("部位,下界,上界,单位\n跨中,0.28,0.4,cm\n支座,0,3,mm\n", encoding="utf8")
        use = {
            "图注": dict(引用=["相容解释", "净挠度"], 文件=f.name, 短引=[clause], 核对={"净挠度": dict(名称="Net deflection")}),
            "表": dict(引用=["净挠度"], 文件=t.name, 核对={"净挠度": dict(筛选={"部位": "跨中"}, 列=["下界", "上界"], 单位列="单位")}),
        }
        plan = dict(self.q, 成果=use, 查找遗漏=[dict(文件=f.name, 主张="净挠度", 名称=["净位移", "Net deflection"])])
        r = p.step(plan)
        self.assertEqual(set(r["核读"]["成果核对"]["图注"].values()), {"已核"})
        self.assertEqual(r["核读"]["漏登候选"], [dict(文件=f.name, 行=3, 主张="净挠度")])
        self.assertNotIn("表", r["成果待复核"])
        self.assertFalse(r["核读"]["成果复核完成"])
        f.write_text(clause, encoding="utf8")
        fixed = p.step(更新=["图注"])
        self.assertTrue(fixed["核读"]["成果复核完成"])
        t.write_text(t.read_text(encoding="utf8").replace("cm", "kN"), encoding="utf8")
        check = p.step(更新=["表"])
        self.assertEqual(check["核读"]["成果核对"]["表"]["净挠度"], "单位不符")
        self.assertEqual(set(check["对照"]["可沿用"]), {"图注"})

    def test_word_real_text_and_uncertainty(self):
        from zipfile import ZipFile

        f = self.p.root / "表格.docx"
        xml = '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:tbl><w:tr><w:tc><w:p><w:r><w:t>净挠</w:t></w:r><w:r><w:t>度为 2.8～4.0 mm。</w:t></w:r></w:p></w:tc></w:tr></w:tbl></w:body></w:document>'
        with ZipFile(f, "w") as doc:
            doc.writestr("word/document.xml", xml)
        use = {"表": dict(引用=["净挠度"], 文件=f.name, 短引=["净挠度为 2.8～4.0 mm。"])}
        self.assertTrue(self.p.step(dict(self.q, 成果=use))["核读"]["成果复核完成"])
        with ZipFile(f, "w") as doc:
            doc.writestr("word/document.xml", xml.replace("<w:body>", "<w:body><w:del/>"))
        self.assertIn("修订", self.p.step(更新=["表"])["成果待复核"]["表"])

    def test_no_promotion_by_correct_numbers_or_incomplete_quotes(self):
        for i, phrase in enumerate(
            ["试验表明净挠度为 2.8～4.0 mm。", "净挠度不等于 2.8～4.0 mm。", "净挠度在材料中有说明。", "净挠度为 2.8～4.0 MPa。"]
        ):
            f = self.p.root / f"中文{i}.md"
            f.write_text(phrase, encoding="utf8")
            use = {"段": dict(引用=["净挠度"], 文件=f.name, 短引=[phrase])}
            r = self.p.step(dict(self.q, 任务=f"文{i}", 成果=use))
            self.assertTrue(r["核读"]["判别达到"])
            self.assertFalse(r["核读"]["成果复核完成"])
            self.assertTrue(r["核读"]["后续任务"])

    def test_numeric_question_can_be_answered_with_ambiguous_mechanism(self):
        self.q["模型"]["量"]["净挠度"]["预测"]["甲"] = [2, 3]
        r = self.p.step(dict(self.q, 原问="仅计算净挠度区间", 只求读数=["净挠度"]))["核读"]
        self.assertEqual(len(r["判断"]), 2)
        self.assertTrue(r["交付达到"])
        self.assertFalse(r["判别达到"])
        self.assertFalse(r["后续任务"])

    def test_value_of_information_quantity_and_inference_are_different(self):
        p = self.p
        self.q["模型"]["通道"]["直接"] = demo.sensor({"净挠度": 1})
        self.q["观测"]["直接"] = p.put("直接", dict(p.raw, 指标="直接", 来源="另一传感器", 区间=[3.1, 3.5]))
        result = p.step(self.q)["核读"]["证据作用"]
        group = {v["同源组"][0]: v for v in result["逐组复算"]}
        self.assertEqual(group["跨中"]["作用"], "本次判断不变")
        self.assertEqual(group["直接"]["作用"], "量值约束改变")
        self.assertEqual(group["直接"]["量值变化"]["区间放宽至"], [2.8, 4.0])
        self.evidence("直接", 区间=[1.9, 3.5])
        r = p.step()["核读"]["证据作用"]["逐组复算"]
        self.assertEqual([v["重新相容"] for v in r if v["同源组"] == ["支座"]], [["甲"]])

    def test_contribution_with_shared_source(self):
        self.same_source()
        r = self.p.step()["核读"]["证据作用"]["逐组复算"]
        self.assertEqual(len(r), 1)
        self.assertEqual(set(r[0]["同源组"]), {"跨中", "支座"})
        self.assertEqual(r[0]["重新相容"], ["甲"])

    def test_free_space_respects_lines_and_does_not_force_a_note(self):
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        import figure_quality

        fig = Figure(figsize=(80 / 25.4, 60 / 25.4), dpi=150)
        FigureCanvasAgg(fig)
        ax = fig.subplots()
        ax.axhline(0.5, color="navy")
        ax.set(ylim=(0, 1))
        note = figure_quality.free_label(ax, "unload", near=(0.5, 0.5), fontsize=9)
        self.assertIsNotNone(note)
        self.assertGreater(abs(note.get_position()[1] - 0.5), 0.04)
        self.assertIsNone(figure_quality.free_label(ax, "more data " * 15))
        self.assertEqual(len(ax.texts), 1)
        ax.axvspan(0, 1, color="grey")
        self.assertIsNone(figure_quality.free_label(ax, "stop"))

    def cyclic(self):
        p = self.p
        spec = dict(
            名称="滑移",
            单位="mm",
            响应量="锚力",
            峰位=1,
            包络=[[0, 0, 0], [1, 8, 10], [2, 4, 4]],
            基准=[0, 1, 2],
            试探峰=[2],
            候选={"可逆": "沿包络", "割线": {"残余系数": [0, 0]}},
        )
        sensor = dict(demo.sensor({"锚力": 1}, error=0.1), 单位="kN")
        model = dict(历程=spec, 量={"锚力": dict(单位="kN", 定义="末点力")}, 通道={"力计": sensor})

        def observe(name, path, value, case):
            data = dict(
                p.raw,
                单位="kN",
                工况=case,
                指标="力计",
                来源="合成加载" + name,
                区间=value,
                控制=dict(名称="滑移", 单位="mm", 水平=path),
            )
            return p.put(name, data)

        q = dict(
            p.plan,
            研究量="锚力",
            模型=model,
            观测={"力计": observe("峰后", [0, 1, 2], [3.9, 4.1], "加载一")},
            共用解释=dict(依据="演练共用包络", 保持=["同一受检对象与尺度"]),
        )
        return q, observe

    def test_derived_unloading_and_prospective_intervention(self):
        plan, observe = self.cyclic()
        p = self.p
        first = p.step(plan)
        self.assertEqual(first["核读"]["判断"], ["可逆", "割线"])
        derived = first["核读"]["回程推导"]["候选"][0]
        self.assertEqual(derived["建议路径"], [0, 2, 1])
        self.assertEqual(derived["最大净间隔"], "29/5")
        self.assertEqual(derived["分段可分区间"][0]["范围"][0], "1/30")
        self.assertEqual(derived["分段可分区间"][-1]["范围"][1], "59/30")
        self.assertFalse(first["核读"]["干预设计"]["可预约"])
        option = first["任务书"]["干预"]["回程1"]
        file = observe("回程", [0, 2, 1], [1.95, 2.05], option["复核工况"])
        result = p.step(反馈={"回程1": dict(依据="回程模拟", 记录={"力计": file})})["核读"]
        self.assertEqual(result["判断"], ["割线"])
        self.assertEqual(result["干预核查"]["回程1"]["性质"], "本地先登记后核读")
        self.assertTrue(result["交付达到"])
        r = p.step(撤回=["回程1/力计"])
        self.assertFalse(r["核读"]["交付达到"])
        self.assertEqual(r["核读"]["原工况判断"], ["可逆", "割线"])
        self.assertIn("跨工况相容解释", r["失效主张"])
        self.assertNotIn("相容解释", r["失效主张"])

    def test_reversal_needs_path_not_just_last_coordinate(self):
        q, observe = self.cyclic()
        opt = self.p.step(q)["任务书"]["干预"]["回程1"]
        f = observe("错程", [0, 1], [1.95, 2.05], opt["复核工况"])
        r = self.p.step(反馈={"回程1": dict(依据="同末值", 记录={"力计": f})})["核读"]
        self.assertFalse(r["交付达到"])
        self.assertIn("控制", str(r["待补证"]))

    def test_uncertainty_can_remove_all_separation(self):
        q, _ = self.cyclic()
        q["模型"]["通道"]["力计"]["误差"] = 3
        r = self.p.step(q)["核读"]
        self.assertEqual(r["回程推导"]["候选"][0]["分段可分区间"], [])
        self.assertFalse(r["干预设计"]["可预约"])

    def test_residual_reload_and_extremes(self):
        import research_model as m

        q, _ = self.cyclic()
        model = q["模型"]
        model["历程"]["候选"]["残余"] = dict(残余系数=[0.5, 1])
        m.validate(model)
        self.assertEqual(m.predictions(model, [0, 2, 0.3])["锚力"]["残余"], [0, 0])
        y = m.predictions(model, [0, 2, 0.3, 1])["锚力"]["残余"]
        self.assertEqual(y[0], 0)
        self.assertAlmostEqual(y[1], 4 / 3)
        self.assertEqual(m.predictions(model, [0, 2, 0.3, 2])["锚力"]["残余"], [4, 4])
        for path in ([0, -1], [0, 2.1, 1], [1, 2]):
            with self.assertRaises(ValueError):
                m.predictions(model, path)
        model["历程"]["包络"][-1] = [2, 13, 14]
        with self.assertRaises(ValueError):
            m.validate(model)

    def test_series_crossings_and_windows(self):
        import audit_numeric_consistency as core

        ids = ["a", "b", "c", "d", "e"]
        x = [0, 0.08, 0.12, 0.09, 0.14]
        y = [0, 2, 4, 3, 6]
        run = lambda **item: core.event_reading(ids, x, y, item)
        event = run(operation="first_interpolation", target=0.1)
        self.assertEqual(float(event["value"]), 3)
        self.assertEqual(event["crossings"], 2)
        self.assertEqual(event["rows"], ["b", "c"])
        for bracket in (["a", "b"], ["d", "e"], ["a", "c"]):
            with self.assertRaises(core.AuditError):
                run(operation="first_interpolation", target=0.1, bracket=bracket)
        self.assertEqual(run(operation="first_reached", target=0.1)["value"], "4")
        peak = run(operation="peak", range=["a", "d"])
        self.assertTrue(peak["higher_outside"])
        self.assertEqual(peak["rows"], ["c"])
        y[3] = 4
        self.assertEqual(run(operation="peak", range=["a", "d"])["rows"], ["c", "d"])

    def test_series_observation_against_raw_file(self):
        from research_inquiry import original

        root = self.p.root
        raw = root / "试件.csv"
        raw.write_text(
            "试件,帧,位移,力\nA,1,0,0\nA,2,.08,2\nB,3,.15,100\nA,3,.12,4\nA,4,.13,6\n", encoding="utf8"
        )
        q = dict(帧列="帧", 横轴="位移", 事件=dict(operation="first_interpolation", target=0.1))
        link = dict(原件=raw.name, 摘要=agent.digest(raw), 位置="试件A", 列="力", 筛选={"试件": "A"}, 取数=q)
        self.assertIsNone(original(root, link, [4, 4]))
        v = original(root, link, [3, 3])
        self.assertEqual(v["读数依据"]["rows"], ["2", "3"])
        q["事件"] = dict(operation="peak", range=["1", "3"])
        self.assertTrue(original(root, link, [4, 4])["读数依据"]["higher_outside"])

    def test_derived_sign_is_tied_to_equation(self):
        for i, phrase in enumerate(
            ["跨中比支座高 2.8～4.0 mm。", "支座比跨中低 2800～4000 μm。", "支座比跨中高 2.8～4.0 mm。", "跨中比支座低 2.8～4.0 mm。"]
        ):
            f = self.p.root / f"差{i}.md"
            f.write_text(phrase, encoding="utf8")
            use = {"正文": dict(引用=["净挠度"], 文件=f.name, 短引=[phrase], 核对={"净挠度": dict(作差=["跨中", "支座"])})}
            r = self.p.step(dict(self.q, 任务=f"差{i}", 成果=use))
            self.assertEqual(r["核读"]["成果复核完成"], i < 2)

    def test_unit_after_specimen_number_and_negated_claim(self):
        from research_outputs import judge

        r = self.p.step(self.q)["核读"]
        self.assertEqual(
            judge(r, "净挠度", "Deflection of specimen 23-4 was 2.8–4.0 mm.", {"名称": "Deflection"}), "已核"
        )
        self.assertNotEqual(judge(r, "相容解释", "只有乙与资料不相容。", {}), "已核")

    def test_short_quote_inherits_actual_sentence(self):
        f = self.p.root / "短句.md"
        short = "净挠度为 2.8～4.0 mm"
        use = {"正文": dict(文件=f.name, 引用=["净挠度"], 短引=[short])}
        for i, prefix in enumerate(["试验表明", "并非", "合成算例中，"]):
            f.write_text("前句另有数据。" + prefix + short + "。", encoding="utf8")
            r = self.p.step(dict(self.q, 任务=f"截取{i}", 成果=use))
            self.assertEqual(r["核读"]["成果复核完成"], i == 2)

    def test_copied_observation_without_separate_source(self):
        p = self.p
        p.step(self.q)
        (p.root / "另存.json").write_bytes((p.root / p.obs["支座"]).read_bytes())
        copy = dict(self.q, 任务="转存", 观测=dict(p.obs, 支座="另存.json"))
        p.step(copy)
        p.step(撤回=["支座"])
        r = p.step(key="转存")
        self.assertEqual(r["同源撤回"], {"支座": ["梁1"]})
        self.assertNotIn("支座", r["核读"]["主张"])

    def test_one_channel_with_wrong_specimen_cannot_be_used(self):
        p = self.p
        self.evidence("跨中", 试件编号="梁2")
        rule = dict(
            指标="跨中", 单位="mm", 窗口=[0, 10], 等级="合成", 资料=p.obs["跨中"], 试件编号="梁1", 预测={"甲": [6, 7], "乙": [0, 1]}
        )
        r = p.step(dict(p.plan, 判据=[rule]))["核读"]
        self.assertNotIn("跨中", r["主张"])
        self.assertFalse(r["交付达到"])


if __name__ == "__main__":
    unittest.main()
