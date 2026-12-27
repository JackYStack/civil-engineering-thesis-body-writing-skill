"""对导出技能做独立试用。临时目录中没有项目脚本、档案和外部曲线。"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import install_agent


class Portable(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.base = Path(cls.tmp.name)
        cls.skill = cls.base / "独立安装"
        install_agent.install(install_agent.SOURCE, cls.skill, "claude-code")
        cls.command = [sys.executable, "-B", "-X", "utf8", cls.skill / "scripts/pcsp.py"]

    def launch(self, *args, status=0):
        p = subprocess.run([*self.command, *args], cwd=self.base, capture_output=True, timeout=20)
        self.assertEqual(p.returncode, status, p.stderr.decode("utf8", errors="replace"))
        self.assertNotIn(b"Traceback", p.stderr)
        return p.stdout if not status else p.stderr

    def material(self, *series):
        path = self.base / "新观测.json"
        data = [dict(id=str(i), context="合成同步记录，A左B右", axis="时间/s", unit="μm", limit=2,
                     frames=values) for i, values in enumerate(series)]
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
        return path

    def test_package_contains_runtime_only(self):
        scripts = {p.relative_to(self.skill).as_posix() for p in (self.skill / "scripts").rglob("*") if p.is_file()}
        self.assertEqual(scripts, install_agent.TOOLS)
        self.assertFalse(any(self.skill.rglob("*.csv")))
        self.assertTrue((self.skill / "references/workflows/pcsp-calculation.md").is_file())

    def test_result_against_counterexample_and_censoring(self):
        path = self.material([[0, 0, 0], [1, 2.1, 1.4], [2, 2.9, 2.2], [4, 3.1, 4.2]])
        args = ["evidence", "--资料", path, "--正文依据"]
        end = json.loads(self.launch(*args, "--仅终点"))
        self.assertEqual(set(end["主张"]), {"A末值", "B末值"})
        self.assertEqual(end["主张"]["B末值"]["数值"], 4.2)
        raw = self.launch(*args)
        full = json.loads(raw)
        self.assertEqual(full["顺序"], "A")
        self.assertEqual(full["终点对照"], "反序")
        self.assertEqual(full["主张"]["首达差"]["数值"], 1)
        self.assertEqual(set(full), {"依据", "主张", "依赖", "顺序", "终点对照"})
        early = json.loads(self.launch(*args, "--截至", "1"))
        self.assertNotIn("B首达", early["主张"])
        self.assertEqual(early["顺序"], "未齐")
        check = subprocess.run([*self.command[:4], self.skill / "scripts/research_claims.py",
                                "-", "--引用", "正文=A首达,首达差", "--撤回", "B首达"],
                               cwd=self.base, input=raw, capture_output=True, timeout=20)
        self.assertEqual(check.returncode, 1, check.stderr)
        self.assertEqual(json.loads(check.stdout)["可沿用"], {"正文": ["A首达"]})

    def test_tie_missing_and_inverse(self):
        path = self.material([[0,0,0],[2,2.9,2.2]], [[0,0,0],[1,None,2.4]],
                             [[0,0,0],[1,0,2],[3,3,2]])
        batch = json.loads(self.launch("evidence", "--逐组", path))
        self.assertEqual(batch["0"]["顺序"], "同帧")
        self.assertFalse(batch["0"]["交付达到"])
        self.assertIn("配对退回", batch["1"])
        self.assertEqual(batch["1"]["B"]["独立首达"], 1)
        self.assertEqual(batch["2"]["主张"]["首达差"]["数值"], -2)

    def test_same_frame_checks_the_record_only(self):
        path = self.material([[0, 0, 0], [2, 2.9, 2.2]])
        args = ["evidence", "--资料", path]
        for prediction, expected in (("A", "反驳"), ("B", "反驳"), ("同帧", "相符")):
            with self.subTest(prediction=prediction):
                report = json.loads(self.launch(*args, "--原预测", prediction))
                self.assertEqual(report["原预测"], prediction)
                self.assertEqual(report["记录预测复核"], expected)
                self.assertEqual(report["顺序"], "同帧")
                self.assertEqual(report["帧内实际先后"], "无法区分")
                self.assertFalse(report["交付达到"])
                self.assertFalse({"预测复核", "试件起裂先后", "实物"} & report.keys())
        facts = json.loads(self.launch(*args, "--原预测", "A", "--正文依据"))
        self.assertEqual(set(facts), {"依据", "主张", "依赖", "顺序"})
        self.assertEqual([facts["主张"][k]["数值"] for k in ("A首达", "B首达", "首达差")], [2, 2, 0])

    def test_record_agreement_does_not_decide_cracking(self):
        path = self.material([[0, 0, 0], [1, 2.1, 1.4], [2, 2.9, 2.2]])
        args = ["evidence", "--资料", path, "--目标", "实物起裂"]
        for prediction, expected in (("A", "相符"), ("B", "反驳")):
            with self.subTest(prediction=prediction):
                report = json.loads(self.launch(*args, "--原预测", prediction))
                self.assertEqual(report["记录预测复核"], expected)
                self.assertEqual(report["试件起裂先后"], "无法判定")
                self.assertFalse(report["交付达到"])
                self.assertNotIn("边距", report["下一步"])
        for window in (["--仅终点"], ["--截至", "1"]):
            report = json.loads(self.launch(*args, "--原预测", "A", *window))
            self.assertEqual(report["记录预测复核"], "无法区分")
            self.assertEqual(report["试件起裂先后"], "无法判定")
        self.assertEqual(self.launch(*args, "--原预测", "A", "--正文依据"),
                         self.launch("evidence", "--资料", path, "--正文依据"))

    def test_curve_loading_and_holdout(self):
        path = self.base / "梁甲.csv"
        args = ["curve", path, "--对象", "梁甲", "--使用荷载", "9", "--等级", "合成"]
        path.write_text("荷载kN,挠度mm\n0,0\n6,3\n12,9\n5,4\n15,16", encoding="utf-8-sig")
        r = json.loads(self.launch(*args))
        self.assertEqual(r["主张"]["首达挠度"]["数值"], 6)
        self.assertEqual(r["主张"]["首达挠度"]["依据"]["取值数据行"], [2,3])
        self.assertEqual(r["主张"]["已观测最高荷载"]["数值"], 15)
        self.assertNotIn("承载力", r["主张"])
        for text in ("10,2\n8,4\n10,6", "0,0\n8,1"):
            path.write_text("荷载kN,挠度mm\n" + text, encoding="utf8")
            self.assertNotIn("首达挠度", json.loads(self.launch(*args))["主张"])
        for text in ("荷载kN,挠度mm\n0,0\n9,", "荷载N,挠度mm\n0,0", "荷载kN,挠度mm\n0,NaN"):
            path.write_text(text, encoding="utf8")
            self.launch(*args, status=2)

    def test_no_implicit_archive_or_answers(self):
        self.assertIn(b"--project", self.launch("evidence", status=2))
        self.launch("--project", self.base / "missing", "claims", status=2)
        criteria = json.loads(self.launch("research", "--json", "实物", "--仅判据"))
        self.assertEqual([e["环节"] for e in criteria["实物"]], list("ABCDE"))
        path = self.material([[0,0,0],[1,0,2],[3,3,2]])
        series = json.loads(self.launch("research", "--json", "新记录", path))
        self.assertIn("B", series["0"][-2]["内容"])
        self.launch("inclined", "60", "100", "2.54", "--opening", "0.20")
        self.assertTrue(json.loads(self.launch("protocol"))["历次核对"])


if __name__ == "__main__":
    unittest.main()
