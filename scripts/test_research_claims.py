"""Cross-location and distribution tests with synthetic records."""
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import install_agent
import research_claims as claims


def case():
    ref = dict(对象="梁甲", 来源="原表第4行", 等级="计算", 窗口=[0, 12])
    return {"主张": {
        "D": dict(数值=3.2, 单位="mm", 含义="跨中向下挠度", 依据=ref),
        "P": dict(数值=12, 单位="kN", 含义="施加荷载", 依据=dict(ref, 来源="原表第1行"))}}


class Uses(unittest.TestCase):
    def setUp(self):
        self.now = case()
        self.old = copy.deepcopy(claims.select(self.now, ["正文=D,P", "英文=D", "图注=P"]))

    def test_partial_withdrawal_and_recovery(self):
        previous = copy.deepcopy(self.old)
        result = claims.compare(self.now, self.old, ["D"])
        self.assertEqual(result["可沿用"], {"正文": ["P"], "图注": ["P"]})
        self.assertEqual(set(result["待更正"]), {"正文", "英文"})
        self.assertEqual(self.old, previous)
        self.assertFalse(claims.compare(self.now, previous)["待更正"])
        handoff = claims.compare(self.now, json.loads(json.dumps(result)))
        self.assertEqual(handoff["有效撤回"], ["D"])
        self.assertEqual(handoff["可沿用"], result["可沿用"])
        legacy = {k: result[k] for k in ("引用", "待更正", "依赖")}
        self.assertEqual(claims.compare(self.now, legacy)["有效撤回"], ["D"])
        for reason in ({"D": " "}, {"D": True}, {"P": "查表"}, ["D"]):
            with self.assertRaises(ValueError):
                claims.compare(self.now, handoff, restored=reason)
        with self.assertRaises(ValueError):
            claims.refresh(self.now, handoff, ["正文=D"])
        why = {"D": "复核原表第4行的跨中测点"}
        with self.assertRaises(ValueError):
            claims.compare(self.now, handoff, ["D"], restored=why)
        with self.assertRaises(ValueError):
            claims.compare({"主张": {}}, handoff, restored=why)
        recovered = claims.compare(self.now, handoff, restored=why)
        self.assertEqual(recovered["有效撤回"], [])
        self.assertFalse(recovered["待更正"])
        self.assertEqual(claims.compare(self.now, recovered)["恢复依据"], why)
        again = claims.compare(self.now, recovered, ["D"])
        self.assertFalse(again["恢复依据"])
        self.assertEqual(again["有效撤回"], ["D"])

    def test_mixed_revisions_and_position_specific_updates(self):
        data = self.now["主张"]
        data["T"] = dict(data["D"], 数值=1.6, 含义="挠度与限值之比", 单位="1")
        data["Q"] = dict(data["D"], 数值="超限", 含义="限值判定", 单位="类别")
        self.now["依赖"] = {"T": ["D"], "Q": ["T"]}
        old = claims.select(self.now, ["正文=P,D", "英文=T", "图注=Q", "小结=Q"])
        only_q = claims.select(self.now, ["小结=Q"])
        data["D"]["数值"] = 1
        mixed = claims.compare(self.now, old)
        self.assertEqual(mixed["可沿用"], {"正文": ["P"]})
        self.assertEqual(set(mixed["待重算"]), {"Q", "T"})
        self.assertFalse(claims.compare(self.now, only_q)["可沿用"])
        edited = claims.refresh(self.now, mixed, ["正文=D", "附表=D"])
        self.assertEqual(edited["可沿用"], {"正文": ["P", "D"], "附表": ["D"]})
        for spec in ("英文=T", "图注=Q", "附图=Q"):
            with self.assertRaises(ValueError):
                claims.refresh(self.now, edited, [spec])
        data["Q"]["数值"] = "未超限"
        with self.assertRaises(ValueError):
            claims.refresh(self.now, edited, ["图注=Q"])  # 中间值仍旧
        data["T"]["数值"] = .5
        checked = claims.refresh(self.now, edited, ["英文=T", "图注=Q"])
        self.assertEqual(set(checked["待更正"]), {"小结"})
        fixed = claims.refresh(self.now, checked, ["小结=Q"])
        self.assertFalse(claims.compare(self.now, fixed)["待更正"])
        self.assertEqual(old["引用"]["正文"]["D"]["数值"], 3.2)
        data["D"]["数值"] = 1.2
        self.assertEqual(set(claims.compare(self.now, fixed)["待重算"]), {"Q", "T"})

    def test_changed_source_requires_new_support_even_for_equal_result(self):
        self.now["依赖"] = {"D": ["P"]}
        old = claims.select(self.now, ["正文=D"])
        hold = claims.compare(self.now, old, ["P"])
        self.now["主张"]["P"]["依据"]["来源"] = "复测表第2行"
        checked = claims.compare(self.now, hold, restored={"P": "已核复测表"})
        self.assertEqual(checked["待重算"], ["D"])
        self.now["主张"]["D"]["含义"] = "挠度"
        with self.assertRaises(ValueError):
            claims.refresh(self.now, checked, ["正文=D"])
        self.now["主张"]["D"]["依据"]["复算"] = "按复测表第2行重查挠度曲线"
        self.assertFalse(claims.refresh(self.now, checked, ["正文=D"])["待更正"])
        del self.now["依赖"]
        self.assertFalse(claims.compare(self.now, old)["可沿用"])
        self.assertFalse(claims.compare(case(), {"引用": self.old["引用"]})["待更正"])

    def test_new_evidence_before_and_between_draft_edits(self):
        draft = claims.select({"主张": {"P": self.now["主张"]["P"]}}, ["附图=D"])
        self.now["依赖"] = {"D": ["P"]}
        first = claims.refresh(self.now, draft, ["附图=D"])
        self.now["主张"]["P"]["数值"] = 15
        self.now["主张"]["D"]["数值"] = 4
        second = claims.compare(self.now, first)
        self.assertIn("附图", second["待更正"])
        self.now["主张"]["P"]["数值"] = 18
        with self.assertRaises(ValueError):
            claims.refresh(self.now, second, ["附图=D"])  # 不得沿用15 kN下的读数

    def test_change_in_only_one_translation(self):
        for field, value in [("数值", -3.2), ("含义", "跨中向上挠度"), ("单位", "μm")]:
            temp = copy.deepcopy(self.old)
            temp["引用"]["英文"]["D"][field] = value
            self.assertEqual(claims.compare(self.now, temp)["待更正"], {"英文": {"D": [field]}})

    def test_same_value_different_basis(self):
        for field, value in [("等级", "实测"), ("对象", "梁乙"), ("窗口", [0, 10]), ("来源", "表六")]:
            new = case()
            new["主张"]["D"]["依据"][field] = value
            result = claims.compare(new, self.old)
            self.assertEqual(set(result["待更正"]), {"正文", "英文"})
            self.assertIn("图注", result["可沿用"])

    def test_bad_inputs_are_not_writable(self):
        for value in (None, True, float("nan")):
            self.now["主张"]["P"]["数值"] = value
            self.assertIn("图注", claims.compare(self.now, self.old)["待更正"])
        self.now["主张"]["P"]["数值"] = 12.0
        self.assertFalse(claims.compare(self.now, self.old)["待更正"])
        del self.now["主张"]["D"]
        self.assertIn("英文", claims.compare(self.now, self.old)["待更正"])
        with self.assertRaises(ValueError):
            claims.compare(self.now, self.old, ["Z"])
        with self.assertRaises(ValueError):
            claims.select(self.now, ["正文=P", "正文=D"])
        with self.assertRaises(ValueError):
            claims.compare(self.now, {"引用": {}})

    def test_removing_an_input_stops_dependent_uses_only(self):
        self.now["主张"]["T"] = dict(self.now["主张"]["P"], 含义="另一个输入")
        self.now["依赖"] = {"D": ["T"], "P": ["D"]}
        uses = claims.select(self.now, ["图注=P"])
        old = copy.deepcopy(uses)
        self.assertIn("图注", claims.compare(self.now, uses, ["T"])["待更正"])
        self.assertFalse(claims.compare(self.now, old)["待更正"])
        self.now["依赖"]["T"] = ["P"]
        with self.assertRaises(ValueError):
            claims.compare(self.now, old)

    def test_quotes_follow_paragraph_moves_and_reject_stale_or_duplicate_words(self):
        q = "两组排序相反"
        old = "# 结果\n\n正文。\n\n两组排序相反。"
        self.assertEqual(claims.locate(old, [q])["已定位"][q], {"节": "结果", "段": 2, "行": 5})
        new = old.replace("两组排序相反。", "## 复核\n两组排序相反。")
        self.assertEqual(claims.locate(new, [q])["已定位"][q], {"节": "复核", "段": 1, "行": 6})
        for text in (old.replace(q, "改写"), old + q, old + "\n\n" + q, "# " + q):
            check = claims.locate(text, [q])
            self.assertNotIn(q, check["已定位"])
            self.assertIn(q, check["待更正"])
        self.assertIn("AA", claims.locate("AAA", ["AA"])["待更正"])
        for invalid in ([" "], [q, q]):
            with self.assertRaises(ValueError):
                claims.locate(old, invalid)

    def test_missing_location_and_omitted_claim(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = Path(tmp) / "审查.json"
            del self.old["引用"]["正文"]["P"]
            del self.old["引用"]["英文"]
            old.write_text(json.dumps(self.old), encoding="utf-8")
            command = [sys.executable, "-B", "-X", "utf8", claims.__file__, "-", "--对照", str(old),
                       "--应有", "正文=D,P", "--应有", "英文=D"]
            result = subprocess.run(command, input=json.dumps(self.now).encode(), capture_output=True)
            self.assertEqual(result.returncode, 1, result.stderr)
            data = json.loads(result.stdout)
            self.assertEqual(set(data["待更正"]), {"英文", "正文"})
            self.assertEqual(set(data["待更正"]["正文"]), {"P"})
            self.assertEqual(data["可沿用"]["正文"], ["D"])

    def test_plain_body_cli(self):
        command = [sys.executable, "-B", "-X", "utf8", claims.__file__, "-", "--定位", "墙身",
                   "--定位", "墙顶"]
        for text, code in [("# 审查\r\n两处墙顶相同。\r\n\r\n墙身不同。", 0), ("仅墙身", 1)]:
            p = subprocess.run(command, input=text.encode("utf-8-sig"), capture_output=True)
            self.assertEqual(p.returncode, code, p.stderr)
            self.assertIn("墙身", json.loads(p.stdout)["已定位"])

    def test_exported_runtime_without_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package = install_agent.payload(install_agent.SOURCE, "codex")
            for name, raw in package.items():
                target = root / name
                target.parent.mkdir(exist_ok=True, parents=True)
                target.write_bytes(raw)
            command = [sys.executable, "-B", "-X", "utf8", "scripts/research_claims.py",
                       "-", "--引用", "结果=D,P"]
            for flags, code in [([], 0), (["--撤回", "D"], 1)]:
                p = subprocess.run(command + flags, input=json.dumps(self.now).encode(),
                                   capture_output=True, cwd=root)
                self.assertEqual(p.returncode, code, p.stderr)
                self.assertIn("P", json.loads(p.stdout)["可沿用"]["结果"])


if __name__ == "__main__":
    unittest.main()
