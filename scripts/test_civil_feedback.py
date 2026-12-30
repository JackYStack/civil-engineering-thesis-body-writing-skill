"""以全新目录和进程验证作用域、撤回、复验与接续。"""
from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import civil_feedback as f
from feedback_hooks import respond
from correction_checks import check


class Loop(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.home = base / "project-rules" / ".local"
        self.root, self.other = base / "甲" / "论文", base / "乙" / "论文"
        for folder in self.root, self.other:
            folder.mkdir(parents=True)
            (folder / ".git").mkdir()
            (folder / "AGENTS.md").write_text("仅本课题使用双栏", encoding="utf-8")
        self.run_cli("register")
        (self.root / "甲.txt").write_text("原始材料甲", encoding="utf-8")
        (self.root / "乙.txt").write_text("独立材料乙", encoding="utf-8")
        self.data = {
            "before": [8, 18], "fixed": [18, 18], "counter": [21, 22], "transfer": [34, 34]
        }
        self.write_data()
        cases = {k: dict(file="observations.json", at=[k], source="乙.txt" if k == "transfer" else "甲.txt")
                 for k in self.data}
        for key in "before", "counter":
            cases[key]["fails"] = "value"
        self.item = dict(scope="global", topic="data", key="load-total", cause="漏项",
                         when="同一荷载级", rule="合计后和独立读数比对", check="value", cases=cases)

    def write_data(self):
        obs = {k: dict(actual=a, expected=b, tolerance=0.1) for k,(a,b) in self.data.items()}
        (self.root / "observations.json").write_text(f.encode(obs), encoding="utf-8")

    def run_cli(self, *args, root=None):
        return f.command(f.cli(["--root", str(root or self.root), *args]), self.home)

    def learn(self, item=None, *args):
        (self.root / "item.json").write_text(f.encode(item or self.item), encoding="utf-8")
        return self.run_cli("learn", "item.json", *args)[0]

    def hook(self, prompt, event="UserPromptSubmit", root=None, **kw):
        return respond(dict(session_id="s", turn_id="t", cwd=str(root or self.root),
                            prompt=prompt, hook_event_name=event, **kw), self.home)

    def preferences(self, *items):
        (self.root/"prefs.json").write_text(f.encode(items), encoding="utf-8")
        return self.run_cli("register", "prefs.json")

    def test_frame_matches_the_plot_not_the_page(self):
        strokes = [[1, 2, 1, 8], [1, 2, 7, 2], [7, 8, 1, 8], [7, 8, 7, 2]]
        for lines, expected in [(strokes, "ok"), (strokes[:3], "open-frame"),
                                (strokes[:3] + [[8, 9, 8, 1]], "open-frame")]:
            self.assertEqual(check("curve_frame", dict(rect=[1, 2, 7, 8], strokes=lines), {}), expected)

    def test_legend_position_uses_actual_bounds_and_clearance(self):
        data = dict(edges=[7, 11, 66, 56], legend=[44, 12, 65, 19], edge_mm=1,
                    candidates=[dict(key="lower right/1", blocked_by=[]),
                                dict(key="lower right/2", blocked_by=["threshold"])], conflicts=[])
        self.assertEqual(check("legend_position", data, {}), "ok")
        data["legend"] = [8, 45, 29, 55]
        self.assertEqual(check("legend_position", data, {}), "preference")
        data["candidates"][0]["blocked_by"].append("peak")
        self.assertEqual(check("legend_position", data, {}), "ok")
        data["conflicts"].append("plateau")
        self.assertEqual(check("legend_position", data, {}), "collision")
        with self.assertRaises(ValueError):
            check("legend_position", dict(data, candidates=[]), {})

    def test_functional_scope_and_nested_repository_boundary(self):
        a = dict(key="panels", topic="figures", when="本章绘图时", rule="按可用图宽分栏")
        b = dict(key="vocabulary", topic="writing", when="讨论材料时", rule="使用试验原表的材料名称")
        p = Path(self.preferences(a, b)["snapshot"])
        for s in ("双栏", "AGENTS.md", "自动提交"):
            self.assertNotIn(s, p.read_text(encoding="utf-8"))
        self.assertIn(a["rule"],p.read_text(encoding="utf-8"))
        self.assertEqual([x["key"] for x in self.run_cli("context","--topic","figures")["active"]],["panels"])
        self.assertNotIn(b["rule"], f.encode(self.hook("修改图例位置")))
        self.assertIn(b["rule"], f.encode(self.hook("正文与图例如何配合")))
        self.assertFalse(self.hook("以后工作区的配置改成这个"))
        self.assertFalse(self.run_cli("inbox"))
        self.assertNotIn("snapshot", self.run_cli("context",root=self.other))
        self.assertFalse(self.run_cli("context",root=self.other)["active"])
        sub = self.root / "chapter"
        sub.mkdir()
        self.assertIn("snapshot", self.run_cli("context", root=sub))
        (sub / ".git").mkdir()
        self.assertNotIn("snapshot", self.run_cli("context", root=sub))

    def test_no_mirroring_from_legacy_registration(self):
        p = Path(self.run_cli("context")["snapshot"])
        p.write_text("过期副本",encoding="utf-8")
        with closing(sqlite3.connect(self.home/"rules.sqlite3")) as db, db:
            db.execute("ALTER TABLE projects ADD COLUMN files TEXT")
            db.execute("UPDATE projects SET files=?", (f.encode(["AGENTS.md"]),))
        doc = self.root/"AGENTS.md"
        doc.write_text("与技能无关的工作区命令",encoding="utf-8")
        self.run_cli("context")
        first = p.read_bytes()
        self.assertNotIn("命令",first.decode())
        self.assertNotIn("过期副本",first.decode())
        doc.unlink()
        self.run_cli("context")
        self.assertEqual(p.read_bytes(),first)
        self.run_cli("register")
        with closing(sqlite3.connect(self.home/"rules.sqlite3")) as db:
            self.assertIsNone(db.execute("SELECT files FROM projects").fetchone()[0])

    def test_registration_is_scoped_and_cannot_override_evidence(self):
        a = dict(key="panel",topic="format",when="排组图时",rule="每格一张图")
        with self.assertRaises(ValueError):
            self.run_cli("register", "AGENTS.md")
        for bad in (dict(a,topic="all"),dict(a,topic="git"),dict(a,scope="global"),dict(a,rule="a\nb")):
            with self.assertRaises(ValueError):
                self.preferences(bad)
        self.preferences(a)
        self.preferences(a)
        self.assertEqual(len(self.run_cli("history")),1)
        self.assertEqual(self.run_cli("context")["active"][0]["basis"],"author")
        self.run_cli("retire","1","版式改变")
        self.assertFalse(self.run_cli("context")["active"])
        self.run_cli("restore","1")
        self.assertEqual(self.run_cli("context")["active"][0]["rule"],a["rule"])
        self.learn(dict(self.item, key="panel",scope="project",topic="format",cases={}))
        with self.assertRaises(ValueError):
            self.preferences(a)
        self.assertEqual(self.run_cli("context")["pending"],["panel"])
        self.assertFalse(self.run_cli("context")["active"])

    def test_author_preference_is_local(self):
        item = dict(self.item, scope="project", topic="format", check="text",
                    cases={"fixed": {"file":"AGENTS.md"}}, options={"require":["双栏"]})
        self.assertEqual("active", self.learn(item)["status"])
        self.assertTrue(self.run_cli("context", "--topic", "format")["active"])
        self.assertFalse(self.run_cli("context", "--topic", "figures")["active"])
        self.assertFalse(self.run_cli("context", root=self.other)["active"])

    def test_promotion_and_idempotency(self):
        first = self.learn()
        self.assertEqual("active", first["status"])
        self.assertEqual(first, self.learn())
        self.assertEqual(len(self.run_cli("history")), 1)
        remote = self.run_cli("context", root=self.other)
        self.assertEqual(remote["active"][0]["rule"], self.item["rule"])
        for private in ("甲.txt", "漏项", "observations", "双栏"):
            self.assertNotIn(private, f.encode(remote))

    def test_a_new_python_process_consumes_the_updated_skill(self):
        self.learn()
        installed = self.home.parent.parent / "scripts"
        installed.mkdir()
        for name in ("civil_feedback", "correction_checks", "research_io", "feedback_hooks"):
            shutil.copy(Path(__file__).with_name(name + ".py"), installed)
        def fresh():
            result = subprocess.check_output([sys.executable, "-I", "-B", "-X", "utf8",
                str(installed / "civil_feedback.py"), "context"], cwd=self.other)
            return json.loads(result)["active"]
        self.assertEqual(fresh()[0]["key"], self.item["key"])
        (self.root / "乙.txt").write_text("修订了原件", encoding="utf-8")
        self.assertFalse(fresh())
        self.assertEqual("stale", self.run_cli("history")[-1]["state"])
        self.assertIn(self.item["key"], self.run_cli("context")["pending"])

    def test_no_transfer_from_duplicates_or_self_attestation(self):
        for change in ("missing", "duplicate", "fake", "same", "reason", "escape"):
            item = deepcopy(self.item)
            if change == "missing":
                del item["cases"]["transfer"]
            if change == "duplicate":
                item["cases"]["transfer"]["at"] = ["fixed"]
            if change == "fake":
                item["cases"]["fixed"] = {"passed": True}
            if change == "same":
                (self.root / "重命名.txt").write_bytes((self.root / "甲.txt").read_bytes())
                item["cases"]["transfer"]["source"] = "重命名.txt"
            if change == "reason":
                item["cases"]["counter"]["fails"] = "wrong-reason"
            if change == "escape":
                item["cases"]["fixed"]["file"] = "../outside.json"
            with self.subTest(change=change):
                self.assertEqual("pending", self.learn(item)["status"])
                self.assertFalse(self.run_cli("context")["active"])

    def test_rejected_update_quarantines_prior_rule_and_restore_rechecks(self):
        a = self.learn()
        revised = deepcopy(self.item)
        del revised["cases"]["transfer"]
        self.assertEqual("pending", self.learn(revised)["status"])
        self.assertFalse(self.run_cli("context")["active"])
        b = self.run_cli("restore", str(a["version"]))[0]
        self.assertEqual("active", b["status"])
        self.run_cli("retire", str(b["version"]), "核对来源")
        self.assertFalse(self.run_cli("context")["active"])
        self.data["fixed"] = [18, 19]
        self.write_data()
        self.assertEqual("pending", self.run_cli("restore", str(a["version"]))[0]["status"])
        self.assertFalse(self.run_cli("context")["active"])

    def test_no_foreign_paths_or_invalid_content(self):
        with self.assertRaises(ValueError):
            self.run_cli("register", "../bad.md")
        with self.assertRaises(ValueError):
            self.learn(dict(self.item, rule="参照 abc/def.md"))
        with self.assertRaises(ValueError):
            self.learn(dict(self.item, rule="原文\n改动"))
        with self.assertRaises(ValueError):
            self.learn(dict(self.item, scope="unknown"))

    def test_scoped_hook_and_one_bounded_reminder(self):
        self.assertFalse(self.hook("改成双栏", root=self.other))
        self.assertFalse(self.hook("你好"))
        self.assertFalse(self.hook("暂停，不要再修改图"))
        self.assertFalse(self.hook("盲评，这张图哪里不对"))
        self.hook("图例应该放在哪里？")
        self.assertFalse(self.hook("说明一下图例位置")["hookSpecificOutput"].get("decision"))
        self.assertFalse(self.run_cli("inbox"))
        msg = self.hook("点线应该不是只有峰值有点，之前画的是对的，怎么现在画这样")
        uid = self.run_cli("inbox")[0]["id"]
        self.assertIn(uid, f.encode(msg))
        self.assertEqual(self.hook("", "Stop")["decision"], "block")
        self.assertFalse(self.hook("", "Stop", stop_hook_active=True))
        self.assertFalse(self.hook("", "Stop"))
        self.learn(None, "--event", uid)
        self.assertFalse(self.run_cli("inbox"))
        self.assertFalse(self.hook("", "Stop"))
        self.assertNotIn("之前画的是对的".encode(), (self.home / "rules.sqlite3").read_bytes())

    def test_event_is_transactional_and_one_off_does_not_promote(self):
        self.hook("将这一次图例改成灰色")
        uid = self.run_cli("inbox")[0]["id"]
        with self.assertRaises(ValueError):
            self.learn(None, "--event", "another")
        self.assertFalse(self.run_cli("history"))
        self.run_cli("close", "--event", uid, "once", "仅本图")
        self.assertFalse(self.run_cli("context")["active"])
        self.assertFalse(self.hook("", "Stop"))

    def test_reusing_old_observations_after_source_change_is_rejected(self):
        self.item["measured_from"] = {"甲.txt":f.digest(self.root / "甲.txt")}
        a = self.learn()
        (self.root / "甲.txt").write_text("新批次",encoding="utf-8")
        self.assertFalse(self.run_cli("context")["active"])
        self.assertEqual(self.run_cli("restore",str(a["version"]))[0]["status"],"pending")
        self.assertEqual(self.learn()["status"],"pending")
        self.assertFalse(self.run_cli("context")["active"])

    def test_failed_event_can_be_filled_in_without_losing_history(self):
        self.hook("图中数据不对")
        uid = self.run_cli("inbox")[0]["id"]
        item = deepcopy(self.item)
        del item["cases"]["counter"]
        self.assertEqual("pending", self.learn(item, "--event", uid)["status"])
        self.assertEqual("pending", self.run_cli("inbox")[0]["state"])
        self.assertEqual("active", self.learn(None, "--event", uid)["status"])
        self.assertFalse(self.run_cli("inbox"))
        self.assertEqual(len(self.run_cli("history")), 2)

    def test_local_revision_precedes_common_even_when_pending(self):
        self.learn()
        local = dict(self.item, scope="project", rule="核对归档的合计荷载")
        self.learn(local)
        self.assertEqual(self.run_cli("context")["active"][0]["rule"], local["rule"])
        self.learn(dict(local, cases={}))
        self.assertFalse(self.run_cli("context")["active"])
        self.assertEqual(self.run_cli("context", root=self.other)["active"][0]["rule"], self.item["rule"])

    def test_first_correction_is_callable_without_preexisting_rules(self):
        item = dict(self.item, scope="project", check="text",
                    options={"require":["双栏"]}, cases={"fixed":{"file":"AGENTS.md"}})
        (self.other/"spec.json").write_text(f.encode(item),encoding="utf-8")
        result = self.run_cli("learn","spec.json",root=self.other)
        self.assertEqual("active",result[0]["status"])
        self.assertNotIn("sources",self.run_cli("context",root=self.other))
        self.assertFalse(self.run_cli("context")["active"])

    def test_marker_roles_and_dimension_placement(self):
        a = dict(encoding="series", frames=10, markers=[1, 4, 6, 9], events=[4],
                 stages=[[0, 3], [5, 9]], symbol="circle", legend_symbol="circle")
        for changes, expected in [({}, "ok"), (dict(markers=[4]), "event-only"),
                (dict(markers=[1, 3, 4]), "stage"), (dict(markers=[1, 4, 12]), "frame"),
                (dict(encoding="event", markers=[4], line_key="dashed"), "ok")]:
            self.assertEqual(check("series", dict(a, **changes), {}), expected)
        b = dict(geometry_mm=[50, 70], labels_mm=[50, 70], total_mm=120, scale=10,
                 axis="x", ticks=[[0, 1.6,-1.6], [5, 1.6,-1.6], [12, 1.6,-1.6]])
        for changes, expected in [({}, "ok"), (dict(labels_mm=[70, 50]), "order"),
                (dict(axis="y"), "direction"), (dict(ticks=[]), "terminator"),
                (dict(scale=20), "station")]:
            self.assertEqual(check("dimensions",dict(b, **changes),{}), expected)
        self.assertEqual(check("paired", dict(left=[1, 2], right=[2, 3], common=[1, 2]), {}), "pairing")


if __name__ == "__main__":
    unittest.main(verbosity=2)
