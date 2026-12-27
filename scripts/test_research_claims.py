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
