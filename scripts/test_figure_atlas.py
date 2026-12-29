"""Check the portable atlas using only the installed files."""
import unittest
from urllib.parse import urlsplit

import figure_atlas as atlas
from validate_distribution import privacy_matches


class AtlasTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = atlas.load()
        cls.index = {row[0]: row for row in cls.db["rows"]}

    def test_links_and_evidence(self):
        d = self.db
        self.assertEqual(len(self.index), len(d["rows"]))
        items = {key for key, r in self.index.items() if r[1] == "研究图元"}
        self.assertEqual(items, set(d["primary_cases"]) | set(d["item_trials"]))
        self.assertEqual(items, {key for _, _, keys in d["units"] for key in keys.split()})
        for key, case in d["primary_cases"].items():
            self.assertIn("例." + case, d["links"][key])
            self.assertIn(key, self.index["例." + case][4]["关联项"].split())
        for key, linked in d["links"].items():
            self.assertIn(key, self.index)
            self.assertTrue(set(linked) <= self.index.keys(), key)
        for key, kind, _, _, fields, scope, role, refs, group in d["rows"]:
            self.assertTrue(scope and set(scope.split()) <= d["scenes"].keys(), key)
            self.assertTrue(set(role.split()) <= d["roles"].keys(), key)
            self.assertTrue(set(refs.split()) <= d["refs"].keys(), key)
            if group:
                self.assertIn(group, d["groups"])
            if kind == "案例":
                self.assertIn(fields["取材"], {"原资料或方法", "构造或设定"})
                self.assertTrue(set(fields["关联项"].split()) <= self.index.keys(), key)
        for cues in d["distinctions"].values():
            for cue in cues:
                self.assertTrue(set(cue["关联项"].split()) <= items)
        self.assertEqual(set(d["captions"]), set(d["pictures"]))
        for field in ("pictures", "calculations", "case_pages"):
            for no in d[field]:
                self.assertIn("例." + no, self.index)

    def test_public_data(self):
        self.assertFalse(any(privacy_matches(atlas.ATLAS.read_text(encoding="utf-8"))))
        for code, (_, _, _, link, _) in self.db["refs"].items():
            if link:
                url = urlsplit(link)
                self.assertIn(url.scheme, ("http", "https"), code)
                self.assertTrue(url.hostname and not url.username and not url.password, code)

    def test_identity_and_scope(self):
        def first(q, context=""):
            return atlas.search(self.db, q, context, details=True)["结果"][0]

        hit = first("图例边框", "科研图面")
        self.assertEqual(hit["编号"], "研.D07.10")
        self.assertIn("例.468", hit["直接案例"])
        self.assertIn("联查", hit)
        self.assertIn("空间基准", hit)
        self.assertEqual(first("图类.O21")["编号"], "图类.O21")
        self.assertIn("本项失效推演", first("研.B21.08"))
        self.assertNotIn("直接案例", first("研.B21.08"))
        self.assertEqual(first("例.498")["选例页码"], "43")
        self.assertEqual(first("例.363")["取材"], "构造或设定")
        self.assertEqual(atlas.search(self.db, "研.D07.10", "岩土")["命中"], 0)
        self.assertEqual(atlas.search(self.db, "例.498")["命中"], 1)


if __name__ == "__main__":
    unittest.main()
