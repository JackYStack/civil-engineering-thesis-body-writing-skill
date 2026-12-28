"""Portable regressions for vocabulary and scope-limited checks. No access to private figures."""
from dataclasses import replace
import importlib.util
import unittest
import figure_terms as terms
from figure_checks import (
    LinearDimension,
    dimension_issues,
    PlaneScale,
    scale_bar_issues,
    Route,
    route_issues,
    colorbar_issues,
    compare_colorbars,
)


class Terms(unittest.TestCase):
    def test_sources_and_references(self):
        self.assertGreater(terms.audit()["skills"], 0)
        rows = terms.registry()[0]
        for name, t in rows.items():
            for word in (name, t["en"], *t["alias"]):
                self.assertIn(name, [q["name"] for q in terms.lookup(word)["matches"]])

    def test_ambiguous_keeps_all(self):
        for key, contexts in {
            "标尺": {"显微照片": "图像比例尺", "云图": "连续色标", "地图": "地图比例尺"},
            "轴线": {"建筑": "定位轴线", "坐标": "轴脊线"},
            "箭头": {"荷载": "力矢量", "尺寸线": "尺寸终端", "流程": "有向连线"},
            "标签": {"分支出口": "边标签", "图例": "图例文字"},
            "刻度": {"改字号": "刻度标签", "刻度朝外": "刻度线"},
            "色标": {"分段": "分级色标", "连续值": "连续色标"},
            "小横线": {"图例": "图例线样", "刻度朝内": "刻度线"},
            "节点": {"有限元": "有限元节点", "流程图": "流程节点"},
        }.items():
            origin = {x["name"] for x in terms.lookup(key)["matches"]}
            for context, name in contexts.items():
                a = terms.lookup(key, context)
                self.assertEqual(a["status"], "ambiguous")
                self.assertEqual({x["name"] for x in a["matches"]}, origin)
                self.assertEqual(a["matches"][0]["name"], name)

    def test_exact_and_unseen(self):
        self.assertEqual(terms.lookup("图例小横线")["matches"][0]["name"], "图例线样")
        self.assertEqual(terms.lookup("Ａｘｅｓ")["matches"][0]["name"], "绘图区")
        self.assertEqual(terms.lookup("axis")["matches"][0]["name"], "坐标轴")
        self.assertEqual(terms.lookup("unknown notation xyz")["status"], "unknown")
        self.assertEqual(terms.lookup("绘图比例")["matches"][0]["kind"], "专业对象")

    def test_scope_and_qualifier(self):
        for context, word in [("板边", "构件边距"), ("纸张", "页边距"), ("画布", "图幅外边距"), ("单元格", "单元格内边距")]:
            a = terms.lookup("边距", context)
            self.assertEqual(a["status"], "ambiguous")
            self.assertEqual(a["matches"][0]["name"], word)
        for q, word in [("第三列子图名", "子图名"), ("GX39 读数", "数值标注"), ("右上的图例", "图例")]:
            a = terms.lookup(q)
            self.assertTrue(a["qualifier"])
            self.assertEqual(a["query"], q)
            self.assertEqual(a["matches"][0]["name"], word)
        self.assertEqual(terms.lookup("未知装置旁的读数")["status"], "unknown")

    def test_domains_and_english_forms(self):
        for q, hint, name in [
            ("axes", "Excel", "坐标轴"),
            ("Axes", "Matplotlib", "绘图区"),
            ("scale", "地图", "地图比例尺"),
            ("scale", "数据映射", "尺度映射"),
            ("title", "地图", "地图标题"),
            ("titles", "Excel", "标题"),
        ]:
            r = terms.lookup(q, hint)
            self.assertEqual(r["status"], "ambiguous")
            self.assertEqual(r["matches"][0]["name"], name)
        for q, name in [
            ("extension lines", "尺寸界线"),
            ("data labels", "数据标签"),
            ("subtitles", "副标题"),
            ("tick labels", "刻度标签"),
            ("data series", "数据系列"),
        ]:
            self.assertEqual(terms.lookup(q)["matches"][0]["name"], name)
        self.assertEqual(terms.lookup("seriess")["status"], "unknown")

    def test_manifest(self):
        spec = [dict(file="page.png", items=[dict(name="短线", term="图例线样", xy=[1, 2])])]
        a = terms.identify_guide(spec)[0]
        self.assertEqual((a["name"], a["terms"], a["xy"]), ("短线", ["图例线样"], [1, 2]))

    def test_local_objects_keep_location_and_meaning_separate(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "guide.html"

            def sheet(n, desc):
                return (
                    f'<section id="p{n}"><svg viewBox="0 0 400 240">'
                    f'<text class="tag">图{n}</text><text class="title">受弯试验</text>'
                    '<image x="10" y="20" width="200" height="100"/>'
                    f'<g class="pin" data-name="图{n}的比较条件"><circle class="end" cx="60" cy="80"/>'
                    f'<text class="num">01</text><text class="term">比较条件</text><text class="desc">{desc}</text>'
                    "</g></svg></section>"
                )

            html = sheet(1, "曲率一致") + sheet(2, "弯矩一致")
            p.write_text(html, encoding="utf8")
            pages = terms.read_guide(p)
            both = terms.identify_guide(pages, "比较条件")
            self.assertEqual([e["ref"] for e in both], ["图1", "图2"])
            self.assertEqual([e["location"] for e in both], ["exact", "exact"])
            self.assertEqual(both[1]["xy"], [0.25, 0.6])
            self.assertEqual(terms.identify_guide(pages, "比较条件", "弯矩"), [both[1]])
            self.assertEqual(terms.identify_guide(pages, "图1的比较条件"), [both[0]])
            self.assertEqual(terms.identify_guide(pages, "比较")[0]["location"], "partial")
            self.assertEqual(terms.identify_guide(pages, "不存在的代号"), [])
            for bad in [
                html.replace('cx="60"', 'cx="211"'),
                html.replace('data-name="图2', 'data-name="图1'),
                html[:-16],
                "<h1>other</h1>",
            ]:
                p.write_text(bad, encoding="utf8")
                with self.assertRaises(ValueError):
                    terms.read_guide(p)

    def test_lessons_separate(self):
        t = terms.lookup("连续色标", include=True)["matches"][0]
        self.assertTrue(t["lessons"] and t["sources"])
        self.assertTrue(any(r["call"] == "figure_checks.colorbar_issues" for r in t["routines"]))
        self.assertEqual(terms.lookup("小提琴轮廓")["matches"][0]["routines"], [])


class Dim(unittest.TestCase):
    def setUp(self):
        self.d = LinearDimension(
            (10, 1),
            (-1, 0),
            (2, 3),
            2,
            ((10, 5), (0, 5)),
            tuple(((x, 1), (x, 6)) for x in (10, 6, 0)),
            tuple(((x - 0.4, 4.6), (x + 0.4, 5.4)) for x in (10, 6, 0)),
            (((8, 7), 2, "mm"), ((3, 7), 0.3, "cm")),
        )

    def test_reverse_and_units(self):
        self.assertEqual(dimension_issues(self.d, tolerance=0.001), [])

    def test_canceling_errors(self):
        d = replace(self.d, steps_mm=(3, 2))
        errs = dimension_issues(d, tolerance=0.001)
        self.assertTrue({"value", "witness", "terminator"} <= set(errs))

    def test_invalid_reference_or_label(self):
        self.assertIn(
            "nonfinite",
            dimension_issues(replace(self.d, reference=(float("nan"), 0)), tolerance=0.1),
        )
        self.assertIn(
            "unit", dimension_issues(replace(self.d, labels=(((8, 7), 2, "Pa"),)), tolerance=0.1)
        )
        self.assertIn(
            "reference", dimension_issues(replace(self.d, direction=(0, 0)), tolerance=0.1)
        )

    def test_terminator_is_not_witness(self):
        d = replace(self.d, marks=self.d.witnesses)
        self.assertIn("terminator", dimension_issues(d, tolerance=0.01))


class Scale(unittest.TestCase):
    def setUp(self):
        self.p = PlaneScale((1000, 500), (0.25, 0.5), (0, 0, 100, 100), "rectified")

    def issues(self, p, bar, val):
        return scale_bar_issues(p, bar, val, "mm", tolerance_mm=1e-6, aspect_rtol=1e-6)

    def test_corrected_aspect_diagonal(self):
        self.assertEqual(self.issues(self.p, ((0, 0), (30, 40)), 125), [])

    def test_crop(self):
        p = replace(self.p, crop=(250, 125, 750, 375))
        self.assertEqual(self.issues(p, ((0, 0), (30, 40)), 62.5), [])
        self.assertIn("length", self.issues(p, ((0, 0), (30, 40)), 125))

    def test_stretch_or_uncalibrated(self):
        line = ((0, 0), (10, 0))
        self.assertIn("aspect", self.issues(replace(self.p, viewport=(0, 0, 100, 80)), line, 25))
        for obj in (
            None,
            replace(self.p, projection="perspective"),
            replace(self.p, crop=(0, 0, 1200, 500)),
        ):
            self.assertIn("calibration", self.issues(obj, line, 25))


class Routes(unittest.TestCase):
    def setUp(self):
        self.nodes = {"U": (0, 0, 4, 4), "V": (16, 0, 21, 4)}
        self.e = Route("U", "V", ((4, 2), (15.2, 2)), ((15, 2), (16, 2)), "yes", (8, 0.5, 12, 1.5))

    def issues(self, r, nodes=None):
        return route_issues(nodes or self.nodes, [r], [("U", "V", "yes")], tolerance=0, label_gap=1)

    def test_happy(self):
        self.assertEqual(self.issues(self.e), [])

    def test_misdirected(self):
        self.assertIn("arrow", self.issues(replace(self.e, head=self.e.head[::-1])))
        self.assertIn("tip", self.issues(replace(self.e, head=((15, 2), (15.8, 2)))))
        self.assertIn("relations", self.issues(replace(self.e, source="V")))

    def test_other_node_or_obstacle(self):
        self.assertIn("through-node", self.issues(self.e, dict(self.nodes, X=(9, 1, 11, 3))))

    def test_condition_belongs_to_its_line(self):
        self.assertIn("conditions", self.issues(replace(self.e, label="no")))
        self.assertIn("label-owner", self.issues(replace(self.e, label_box=(8, 6, 12, 7))))
        self.assertIn("label-overlap", self.issues(replace(self.e, label_box=(8, 1, 12, 3))))


@unittest.skipUnless(importlib.util.find_spec("matplotlib"), "Matplotlib required")
class Colors(unittest.TestCase):
    def setUp(self):
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure

        self.f = Figure()
        FigureCanvasAgg(self.f)
        self.ax = self.f.subplots()
        self.kw = dict(
            values=[[0.0, 1.0], [2.0, 3.0]], label="length / mm", bounds=(0, 3), ticks=(0, 1, 2, 3)
        )
        self.im = self.ax.imshow(
            self.kw["values"], cmap="viridis", vmin=0, vmax=3, interpolation="nearest"
        )

    def bar(self, orient="vertical"):
        return self.f.colorbar(
            self.im, orientation=orient, label=self.kw["label"], ticks=self.kw["ticks"]
        )

    def test_position_and_binding(self):
        bar = self.bar("horizontal")
        self.assertEqual(colorbar_issues(self.im, bar, **self.kw), [])
        self.assertIn("binding", colorbar_issues(self.im, None, **self.kw))
        bar.ax.invert_xaxis()
        self.assertIn("tick-position", colorbar_issues(self.im, bar, **self.kw))

    def test_bad_values_clipped(self):
        bar = self.bar()
        self.im.set_clim(0, 2)
        self.assertIn("clipped", colorbar_issues(self.im, bar, **self.kw))

    def test_compare(self):
        other = self.ax.imshow(self.kw["values"], cmap="viridis_r", vmin=0, vmax=3)
        self.assertIn("inconsistent", compare_colorbars([other, self.im]))

    def test_labels(self):
        bar = self.bar()
        for row in range(2):
            for col in range(2):
                self.ax.text(col, row, str(int(self.kw["values"][row][col])))
        kw = dict(self.kw, cell_format=".0f")
        self.assertEqual(colorbar_issues(self.im, bar, **kw), [])
        self.ax.texts[2].set_text("12")
        self.assertIn("cell-label", colorbar_issues(self.im, bar, **kw))


if __name__ == "__main__":
    unittest.main()
