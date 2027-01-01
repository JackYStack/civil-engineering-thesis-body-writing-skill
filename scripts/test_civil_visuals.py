"""Synthetic QA fixtures only. No manuscript data, network or solver required."""
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

import civil_visuals as cv


def tree():
    return {
        "kind": "mindmap",
        "start": "a",
        "nodes": {"a": "Root", "b": "Input", "c": "Output"},
        "edges": [["a", "b"], ["a", "c"]],
    }


def surface():
    return {
        "kind": "mesh",
        "unit": "mm",
        "vertices": [[0, 0, 0], [2, 0, 0], [0, 1, 0]],
        "triangles": [[0, 1, 2]],
        "field": {
            "name": "QA",
            "source": "test only",
            "frame": "t0",
            "processing": "none",
            "location": "cell",
            "unit": "1",
            "values": [0.5],
            "range": [0, 1],
        },
    }


class VisualChecks(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.source = self.root / "sample.json"
        self.dest = self.root / "generated"

    def run_spec(self, spec):
        self.source.write_text(json.dumps(spec), encoding="utf-8")
        return cv.build(self.source, self.dest)

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "Pillow not installed")
    def test_element_names_follow_the_actual_image(self):
        from PIL import Image
        from figure_elements import write_guide

        image = self.root / "panel.png"
        Image.new("RGB", (200, 100), (32, 78, 99)).save(image)
        original = image.read_bytes()
        item = dict(name="a & b", explain="<line>", xy=[4, 8], side="left")
        sheet = dict(title="Labels", ref="Fig. 2(a)", file=image.name, example="Shift", items=[item])
        cases = [dict(sheet, size=[12, 20]), dict(sheet, file="../panel.png"),
                 dict(sheet, items=[dict(item, xy=[201, 54])]),
                 dict(sheet, items=[dict(item, via=[[-1, 7]])])]
        for bad in cases:
            self.source.write_text(json.dumps([sheet, bad]), encoding="utf-8")
            with self.assertRaises(ValueError):
                write_guide(self.source, self.dest)
            self.assertFalse(self.dest.exists())
        self.source.write_text(json.dumps([sheet]), encoding="utf-8")
        write_guide(self.source, self.dest)
        html = self.dest.read_text(encoding="utf-8")
        self.assertIn("data:image/png;base64,", html)
        self.assertIn("Fig. 2(a)的a &amp; b", html)
        self.assertIn("&lt;line&gt;", html)
        self.assertNotIn("<script src=", html)
        self.assertNotIn("https://", html)
        self.assertEqual(image.read_bytes(), original)
        with self.assertRaises(FileExistsError):
            write_guide(self.source, self.dest)

    def test_channels_preserve_path_and_identity(self):
        from figure_data import aligned_tracks
        records = [dict(id="A", step=i, pos=x, force=2*x, slip=x/2)
                   for i, x in enumerate([0, 4, 1, 4])]
        args = dict(key=["id", "step"], position="pos", channels={"force": "kN", "slip": "mm"})
        path = aligned_tracks(records, **args)
        self.assertEqual(path["x"], [0, 4, 1, 4])
        self.assertEqual(path["tracks"]["force"], [0, 8, 2, 8])
        self.assertEqual(path["units"]["slip"], "mm")
        time = aligned_tracks(records, key="step", position="step", channels={"force": "kN"})
        self.assertEqual(time["x"], [0, 1, 2, 3])
        with self.assertRaises(ValueError):
            aligned_tracks(records, key="pos", position="pos", channels={"force": "kN"})
        for bad in [records + records[:1], [dict(records[0], force=None)],
                    [dict(records[0], slip=float("nan"))], [dict(records[0], step=True)], []]:
            with self.assertRaises(ValueError):
                aligned_tracks(bad, **args)
        with self.assertRaises(ValueError):
            aligned_tracks(records, key="step", position="pos", channels={"pos": "mm"})

    def test_slice_uses_explicit_axes(self):
        from figure_data import matrix_slices
        records = [dict(u=i, v=j, z=i*10+j) for i in [1, 2] for j in [7, 8]]
        args = dict(row="u", column="v", value="z", row_order=[2, 1],
                    column_order=[7, 8], at={"u": 2., "v": 8})
        out = matrix_slices(records[::-1], **args)
        self.assertEqual((out["row"], out["column"], out["shared"]), ([27, 28], [28, 18], 28))
        for fields in [dict(row_order=[2, "1"]), dict(column_order=[8, 8.]),
                       dict(at={"u": 8, "v": 2}), dict(row="v", column="u")]:
            with self.assertRaises(ValueError):
                matrix_slices(records, **dict(args, **fields))
        for bad in [records[1:], records + records[:1]]:
            with self.assertRaises(ValueError):
                matrix_slices(bad, **args)

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "NumPy needed")
    def test_joint_requires_one_population(self):
        from figure_data import joint_marginals
        records = [dict(id=i, x=i, y=2-i) for i in range(3)]
        args = dict(key="id", x="x", y="y", x_edges=[0, 1, 2], y_edges=[0, 2])
        result = joint_marginals(records, **args)
        self.assertEqual(result["counts"].tolist(), [[1], [2]])
        self.assertEqual(result["nx"].tolist(), [1, 2])
        self.assertEqual(result["ny"].tolist(), [3])
        for fields in [dict(x_edges=[0, 1]), dict(y_edges=[2, 1, 0]), dict(y="x")]:
            with self.assertRaises(ValueError):
                joint_marginals(records, **dict(args, **fields))
        with self.assertRaises(ValueError):
            joint_marginals(records + [dict(id=4, x=1)], **args)

    @unittest.skipUnless(importlib.util.find_spec("matplotlib"), "Matplotlib needed")
    def test_curve_frame_and_feasible_preference(self):
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure
        from figure_layout import compare_legends, apply_legend, curve_frame, legend_conflicts

        fig = Figure(figsize=(4, 3), dpi=150)
        FigureCanvasAgg(fig)
        ax = fig.subplots()
        ax.set(xlim=(0, 1), ylim=(0, 1))
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.plot([0, 1], [.28, .59], label="A")
        ax.plot([0, .4, 1], [.78, .5, .6], label="B")
        curve_frame(ax)
        self.assertTrue(all(s.get_visible() for s in ax.spines.values()))
        self.assertEqual(ax.get_ylim(), (0, 1))
        self.assertFalse(ax.xaxis.get_major_ticks()[0].label2.get_visible())
        plan = compare_legends(ax)
        self.assertTrue(plan["proposed"].startswith("lower right/"))
        apply_legend(ax, plan, plan["proposed"])
        self.assertFalse(legend_conflicts(ax))
        self.assertTrue(compare_legends(ax, prefer="upper left")["proposed"].startswith("upper left/"))
        ax.axvline(.96, color="red", gid="limit")
        changed = compare_legends(ax)
        self.assertFalse(changed["proposed"].startswith("lower right/"))
        self.assertTrue(all("limit" in c["blocked_by"] for c in changed["candidates"] if c["preferred"]))
        apply_legend(ax, changed, changed["proposed"])
        self.assertFalse(legend_conflicts(ax))

    @unittest.skipUnless(importlib.util.find_spec("matplotlib"), "Matplotlib needed")
    def test_legend_looks_at_visible_ink_and_restores_rejected_edits(self):
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure
        from figure_layout import compare_legends, apply_legend, legend_conflicts
        from figure_quality import geometry

        fig = Figure(figsize=(4, 3), dpi=150)
        FigureCanvasAgg(fig)
        ax = fig.subplots()
        ax.set(xlim=(0, 1), ylim=(0, 1))
        ax.plot([0, .5, 1], [.15, .4, .92], label="A")
        ax.plot([0, .5, 1], [.05, .3, .7], label="B")
        plan = compare_legends(ax)
        self.assertIn("lower right/1", plan["feasible"])
        self.assertNotIn("upper right/1", plan["feasible"])
        apply_legend(ax, plan, "lower right/1")
        previous = ax.get_legend()
        self.assertEqual(geometry(fig), [])
        ax.scatter([.94], [.085], gid="limit-point")
        fig.canvas.draw()
        self.assertIn("limit-point", legend_conflicts(ax))
        with self.assertRaises(ValueError):
            apply_legend(ax, plan, "lower right/1")
        self.assertIs(ax.get_legend(), previous)
        with self.assertRaises(ValueError):
            apply_legend(ax, plan, "upper right/1")
        self.assertTrue(any("legend obstruction" in issue for issue in geometry(fig)))
        new = compare_legends(ax)
        self.assertNotIn("lower right/1", new["feasible"])
        apply_legend(ax, new, new["proposed"])
        self.assertEqual(geometry(fig), [])

    @unittest.skipUnless(importlib.util.find_spec("matplotlib"), "Matplotlib needed")
    def test_legend_guards_insets_leaders_and_text(self):
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure
        from figure_layout import compare_legends, common_legend

        fig = Figure(figsize=(4, 3), dpi=150)
        FigureCanvasAgg(fig)
        ax = fig.subplots()
        ax.set(xlim=(0, 1), ylim=(0, 1))
        ax.plot([.3, .6], [.3, .6], label="Model")
        ax.annotate("Start", xy=(.02,.04), xytext=(.45,.65), arrowprops={"arrowstyle":"-"})
        ax.text(.96, .95, "Peak", ha="right")
        ax.inset_axes([.65,.01,.33,.25])
        plan = compare_legends(ax)
        bad = {v["key"]: v["blocked_by"] for v in plan["candidates"]}
        self.assertIn("text:Peak", bad["upper right/1"])
        self.assertIn("leader:text:Start", bad["lower left/1"])
        self.assertIn("adjacent-axes", bad["lower right/1"])
        self.assertIsNone(common_legend([plan, {"feasible": []}]))
        with self.assertRaises(ValueError):
            compare_legends(ax, gap_mm=-1)

    @unittest.skipUnless(importlib.util.find_spec("matplotlib"), "Matplotlib needed")
    def test_legend_finds_an_open_edge_between_blocked_anchors(self):
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure
        from figure_layout import compare_legends, apply_legend, legend_conflicts

        fig = Figure(figsize=(5, 3), dpi=150)
        FigureCanvasAgg(fig)
        ax = fig.subplots()
        ax.set(xlim=(0, 1), ylim=(0, 1))
        for j,y in enumerate([.06, .5, .94]):
            ax.axhline(y, label="Curve" if j == 0 else None)
        plan = compare_legends(ax)
        self.assertTrue(all(v["blocked_by"] for v in plan["candidates"][:8]))
        self.assertIn("@", plan["proposed"])
        apply_legend(ax, plan, plan["proposed"])
        self.assertEqual(legend_conflicts(ax, plan["gap_mm"]), [])

    @unittest.skipUnless(importlib.util.find_spec("matplotlib"), "Matplotlib needed")
    def test_xy_search_record_and_fallback_on_dense_series(self):
        rows = [f"{x},{y},test" for y in range(25) for x in ([0,1] if y%2 else [1,0])]
        (self.root / "dense.csv").write_text("x,y,g\n" + "\n".join(rows), encoding="utf8")
        meta = self.run_spec(dict(kind="xy", csv="dense.csv", group="g",
                                  x="x", y="y", x_unit="mm", y_unit="N", width_mm=89))
        search = meta["layout"]["legend_search"]
        self.assertEqual(search["feasible"], [])
        self.assertEqual(search["chosen"]["key"], "outside top")
        self.assertEqual(meta["human_visual_review"], "pending")
        self.assertTrue(all(row["blocked_by"] for row in search["candidates"]))

    @unittest.skipUnless(importlib.util.find_spec("matplotlib"), "Matplotlib needed")
    def test_limit_text_avoids_reserved_legend_and_fails_without_moving_the_reference(self):
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure
        from matplotlib.patches import Rectangle
        from figure_layout import place_limit_text

        fig = Figure(figsize=(4, 3), dpi=150)
        FigureCanvasAgg(fig)
        ax = fig.subplots()
        ax.set(xlim=(0, 10), ylim=(0, 10))
        line = ax.axvline(6, gid="limit")
        note = ax.text(6.3, 1.1, "6 mm")
        reserve = (.61, .69, .36, .28)
        result = place_limit_text(ax, note, line, reserved=reserve)
        self.assertEqual(result["chosen"], "opposite")
        self.assertEqual(note.get_text(), "6 mm")
        self.assertEqual(list(line.get_xdata()), [6,6])
        self.assertLess(note.get_position()[0], 6)
        self.assertIn("reserved-legend", result["candidates"][0]["blocked_by"])
        self.assertEqual(place_limit_text(ax,note,line,reserved=reserve)["chosen"],"original")
        note.set_position((6.3, 1.1))
        ax.add_patch(Rectangle((.1,.2), 5.65, 2.9, gid="occupied"))
        blocked = place_limit_text(ax, note, line, reserved=reserve)
        self.assertIsNone(blocked["chosen"])
        self.assertIn("occupied", blocked["candidates"][1]["blocked_by"])
        self.assertEqual(note.get_position(),(6.3,1.1))
        slant, = ax.plot([0,1],[1,3])
        with self.assertRaises(ValueError):
            place_limit_text(ax,note,slant,reserved=reserve)
        horizontal=ax.axhline(8)
        # Keep the clearance to the line independent of the renderer's font descent.
        tag = ax.text(6.5, 8.3, "8 kN", va="bottom")
        result = place_limit_text(ax, tag, horizontal, reserved=(.6, 0, .4, .19))
        self.assertIn("reserved-legend", result["candidates"][0]["blocked_by"])
        self.assertEqual(result["chosen"],"opposite")
        self.assertLess(tag.get_position()[1],8)
        self.assertEqual(list(horizontal.get_ydata()),[8,8])

    def test_preserve_cycles_gaps_and_groups(self):
        data = b"x,y,g\n0,0,a\n1,2,a\n1,1,b\n0,1,a\n0,,a\n-1,-2,a\n"
        groups = cv.series(dict(x="x", y="y", group="g"), data)
        self.assertEqual(groups["a"], [(0, 0), (1, 2), (0, 1), (0, None), (-1, -2)])
        self.assertEqual(groups["b"], [(1, 1)])

    @unittest.skipUnless(importlib.util.find_spec("matplotlib"), "Matplotlib needed")
    def test_explicit_series_preserves_input_rows_and_both_sides_of_peak(self):
        rows = [f"{i/10},{120-abs(i-120)},bar" if i != 170 else ",,bar" for i in range(231)]
        (self.root / "a.csv").write_text("x,y,g\n" + "\n".join(rows), encoding="utf-8")
        result = self.run_spec(dict(kind="xy", csv="a.csv", group="g", x="x", y="y",
                                    x_unit="mm", y_unit="N", width_mm=89, mark="series"))
        ids = result["series"]["bar"]["marker_indices"]
        self.assertEqual(ids, sorted(set(ids)))
        self.assertNotIn(170, ids)
        self.assertTrue(any(i < 120 for i in ids) and any(i > 170 for i in ids))
        self.assertEqual(result["series"]["bar"]["valid"], 230)
        self.assertLess(len(ids), 230)

    def test_dense_series_keeps_isolated_values(self):
        points = [(1, 1)] * 31 + [(None, 0), (9, 9), (0, None), (2, 3)]
        self.assertEqual(cv.marker_positions(points, "line"), [32, 34])
        self.assertIsNone(cv.marker_positions(points, "point"))

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "NumPy not installed")
    def test_channels_with_shared_peak_may_differ_in_order(self):
        from figure_quality import match_channel

        refs = {"a": [0, 2, 1], "b": [0, 1, 2]}
        self.assertEqual(match_channel([0, 1.9999, 1], refs, atol=0.001)["matches"], ["a"])
        self.assertEqual(match_channel([0, 2, 2], refs, atol=0)["matches"], [])
        self.assertEqual(len(match_channel([0, 2, 2], refs, atol=1)["matches"]), 2)
        for data in ([0, 2], [0, None, 1]):
            with self.assertRaises(ValueError):
                match_channel(data, refs, atol=0.01)

    @unittest.skipUnless(importlib.util.find_spec("pymupdf"), "PyMuPDF not installed")
    def test_repeated_font_placeholders_are_flagged_in_pdf(self):
        import pymupdf
        from figure_quality import proof

        with pymupdf.open() as doc:
            doc.new_page().insert_text((45, 105), "¤¤¤ x (mm)")
            doc.save(self.root / "bad.pdf")
        report = proof(self.root / "bad.pdf", self.dest)
        self.assertTrue(any("placeholder" in issue for issue in report[0]["signals"]))

    @unittest.skipUnless(importlib.util.find_spec("pymupdf"), "PyMuPDF not installed")
    def test_raster_ppi_uses_pixel_axes_and_each_placement(self):
        import pymupdf as pdf
        from figure_quality import proof

        source = self.root / "placements.pdf"
        with pdf.open() as doc:
            page = doc.new_page(width=288, height=216)
            page.insert_text((12, 180), "Placed")
            pix = pdf.Pixmap(pdf.csRGB, pdf.IRect(0, 0, 200, 100), False)
            pix.clear_with(128)
            ref = page.insert_image((10, 10, 154, 82), pixmap=pix)
            page.insert_image((180, 10, 216, 82), xref=ref, rotate=90)
            doc.new_page().insert_text((20, 30), "Text only")
            doc.save(source)
        first, second = proof(source, self.dest, min_ppi=150)
        self.assertEqual([r["ppi"] for r in first["rasters"]], [[100, 100], [200, 200]])
        self.assertEqual(first["rasters"][1]["drawn_mm"], [25.4, 12.7])
        self.assertEqual(len(first["signals"]), 1)
        self.assertEqual(second["rasters"], [])
        half = proof(source, self.root / "half", width_mm=50.8, min_ppi=150)
        self.assertEqual(half[0]["rasters"][0]["ppi"], [200, 200])
        self.assertFalse(any("ppi" in s for s in half[0]["signals"]))
        with self.assertRaises(ValueError):
            proof(source, self.root / "invalid", min_ppi=0)

    def test_unknown_fields_and_duplicate_keys(self):
        with self.assertRaises(ValueError):
            self.run_spec(dict(surface(), fields={"value": 100}))
        with self.assertRaises(ValueError):
            self.run_spec(dict(tree(), decision=["a"]))
        self.source.write_text('{"kind":"mesh","kind":"flow"}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Duplicate key"):
            cv.build(self.source, self.dest)

    def test_invalid_observations(self):
        for raw in [b"x,y\n0,nan\n", b"x,y\n0,\n", b"x,y,y\n0,1,1\n", b"x,y\n0,1,2\n"]:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                cv.series(dict(x="x", y="y"), raw)

    def test_reachable_tree(self):
        s = tree()
        self.assertIn("dir=none", cv.graph(s))
        s["edges"].append(["b", "a"])
        with self.assertRaises(ValueError):
            cv.graph(s)

    def test_unknown_and_orphan_nodes(self):
        for edge in [["b", "missing"], ["b", "b"]]:
            s = tree()
            s["edges"][1] = edge
            with self.assertRaises(ValueError):
                cv.graph(s)

    def test_guide_examples_match_supported_inputs(self):
        import re

        doc = (
            Path(__file__).resolve().parents[1] / "references/workflows/civil-visuals.md"
        ).read_text(encoding="utf-8")
        specs = [json.loads(block) for block in re.findall(r"```json\n(.*?)\n```", doc, re.S)]
        self.assertEqual([s["kind"] for s in specs], ["xy", "mindmap", "flow", "mesh", "choices"])
        csv = re.search(r"```csv\n(.*?)\n```", doc, re.S)[1].encode("utf-8")
        points = cv.series(specs[0], csv)["QA"]
        self.assertEqual(points[2:], [(0.5, 0.2), (None, 3), (2, 3)])
        for diagram in specs[1:3]:
            cv.graph(diagram)
        cv.check_mesh(specs[3])
        for code in "AB":
            (self.root / f"{code}.svg").write_text(
                f'<svg xmlns="http://www.w3.org/2000/svg"><text>{code}</text></svg>',
                encoding="utf-8",
            )
        choices = specs[4]
        choices.update(selected=["B"], title="A & B @@NOTE@@")
        result = self.run_spec(choices)
        self.assertEqual(list(result["previews"]), ["A", "B"])
        page = (self.dest / "choices.html").read_text(encoding="utf-8")
        self.assertIn("A &amp; B @@NOTE@@", page)
        self.assertEqual(page.count("data:image/svg+xml;base64,"), 2)
        self.assertIn('value="B" checked', page)
        self.assertNotIn('value="A" checked', page)

    def test_choices_filter_design_not_id_or_specimen_name(self):
        (self.root / "QA.svg").write_bytes(b'<svg xmlns="http://www.w3.org/2000/svg"/>')
        item = dict(id="A", name="历程", focus="force", limit="unit", file="QA.svg")
        for name in ("哑铃图", "点区间图", "点—区间图", "共轴配对点图", "Dumbbell chart", "dot-and-whisker", "pointrange"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "已排除"):
                self.run_spec(dict(kind="choices", title="QA", options=[item, dict(item, id="B", name=name)]))
            self.assertFalse(self.dest.exists())
        options = [
            dict(item, id="C", name="哑铃形试件的荷载历程"),
            dict(item, id="D", name="配对观测散点图"),
            dict(item, id="E", name="分区间统计表"),
        ]
        result = self.run_spec(dict(kind="choices", title="QA", options=options))
        self.assertEqual(list(result["previews"]), ["C", "D", "E"])

    @unittest.skipUnless(importlib.util.find_spec("matplotlib"), "Matplotlib not installed")
    def test_excluded_geometry_stops_before_render(self):
        from matplotlib.figure import Figure
        from figure_quality import geometry

        for case in ("separate", "joint", "caps", "collection", "rotated"):
            fig = Figure()
            ax = fig.subplots(1, 2)[1]
            ax.set_title("QA")
            if case == "collection":
                ax.hlines([0, 1], [1, 2], [3, 5])
                ax.scatter([1, 3, 2, 5], [0, 0, 1, 1])
            elif case == "rotated":
                ax.errorbar([0, 1], [2, 3], yerr=[1, 2], fmt="o", capsize=2)
            else:
                for y in (0, 1):
                    if case == "separate":
                        ax.plot([1, 3], [y, y])
                        ax.plot(1, y, "o", mfc="white")
                        ax.plot(3, y, "s")
                    elif case == "joint":
                        ax.plot([y, y], [1, 3], "o-")
                    else:
                        ax.plot([1, 3], [y, y], "|-")
                        ax.plot(2, y, "o")
            with self.subTest(case=case), patch.object(fig.canvas, "draw") as draw:
                with self.assertRaisesRegex(ValueError, "已排除"):
                    geometry(fig)
                draw.assert_not_called()

    @unittest.skipUnless(importlib.util.find_spec("matplotlib"), "Matplotlib not installed")
    def test_primary_curves_scatter_and_uncertainty_still_available(self):
        from matplotlib.figure import Figure
        from figure_quality import point_interval_panel

        slope, history, scatter, bars = Figure().subplots(1, 4)
        slope.plot([0, 1], [1, 5], "o-")
        slope.plot([0, 1], [2, 3], "s-")
        history.errorbar([0, 1, 2], [2, 4, 3], yerr=0.1, fmt="o-")
        scatter.scatter([1, 3, 2, 5], [0, 0, 1, 1])
        bars.bar([1, 2], [5, 7], yerr=[0.1, 0.3])
        for ax in (slope, history, scatter, bars):
            self.assertFalse(point_interval_panel(ax))

    @unittest.skipUnless(importlib.util.find_spec("docx") and importlib.util.find_spec("PIL"), "Word dependencies not installed")
    def test_independent_panels_and_editable_names(self):
        from docx import Document
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from PIL import Image
        from figure_panels import add_panel_table

        for n in range(4):
            Image.new("RGB", (180, 125), (45 + n*40, 66, 77)).save(self.root/f"{n}.png")
        tiles = [{"file": f"{n}.png", "name": f"Condition {n}"} for n in range(4)]
        doc = Document()
        add_panel_table(doc, "3.2", [tiles[:2], tiles[2:]], self.root, width_mm=148)
        doc.add_paragraph("Fig. 3.2   Observations")
        name = self.root/"proof.docx"
        doc.save(name)
        proof = Document(name)
        self.assertEqual(len(proof.inline_shapes), 4)
        table, = proof.tables
        self.assertFalse(table.autofit)
        self.assertEqual(len(table.rows), 4)
        self.assertFalse(table._tbl.xpath("w:tblPr/w:tblCaption"))
        self.assertEqual(len(table._tbl.xpath('w:tblPr/w:tblBorders/*[@w:val="nil"]')), 6)
        for i, letter in enumerate("abcd"):
            picture = table.cell(2*(i//2), i%2)
            caption = table.cell(2*(i//2)+1, i%2)
            self.assertEqual(picture.text, "")
            self.assertEqual(caption.text, f"({letter}) Condition {i}")
            self.assertEqual(len(picture._tc.xpath(".//wp:inline")), 1)
            self.assertFalse(caption._tc.xpath(".//w:drawing"))
            for cell in (picture, caption):
                par, = cell.paragraphs
                self.assertEqual(par.alignment, WD_ALIGN_PARAGRAPH.CENTER)
                self.assertTrue(par.paragraph_format.keep_with_next)
            shape = proof.inline_shapes[i]
            self.assertAlmostEqual(shape.width.mm, 72, places=3)
            source = shape._inline.graphic.graphicData.pic.blipFill.blip.embed
            self.assertEqual(proof.part.related_parts[source].blob, (self.root/f"{i}.png").read_bytes())
        # A full-width panel can occupy the next image row without a blank neighbour.
        other = Document()
        uneven = add_panel_table(other, "4.1", [tiles[:2], [dict(tiles[2], width_mm=120)]],
                                 self.root, width_mm=148)
        self.assertEqual([len(r._tr.tc_lst) for r in uneven.rows], [2, 2, 1, 1])
        self.assertAlmostEqual(other.inline_shapes[-1].width.mm, 120)

    @unittest.skipUnless(importlib.util.find_spec("docx") and importlib.util.find_spec("PIL"), "Word dependencies not installed")
    def test_panel_input_failure_keeps_document_intact(self):
        from docx import Document
        from PIL import Image
        from figure_panels import add_panel_table

        Image.new("RGB", (140, 80), (44, 40, 2)).save(self.root/"first.png")
        Image.new("RGB", (140, 80), (88, 7, 2)).save(self.root/"second.png")
        a = dict(file="first.png", name="First")
        b = dict(file="second.png", name="Second")
        for other in (a, dict(b, name=""), dict(b, file="../bad.png"), dict(b, width_mm=100)):
            doc = Document()
            with self.subTest(item=other), self.assertRaises(ValueError):
                add_panel_table(doc, "3.1", [[a, other]], self.root, width_mm=148)
            self.assertFalse(doc.tables)
            self.assertFalse(doc.inline_shapes)

    def test_no_partial_figure_selector(self):
        a = dict(id="A", name="test", focus="focus", limit="limit", file="A.svg")
        (self.root / "A.svg").write_bytes(b'<svg xmlns="http://www.w3.org/2000/svg"/>')
        for other, selection in [
            (a, []),
            (dict(a, id="B", file="missing.png"), []),
            (dict(a, id="B", file="../A.png"), []),
            (dict(a, id="B"), ["C"]),
        ]:
            with self.subTest(other=other, selection=selection), self.assertRaises(ValueError):
                self.run_spec(dict(kind="choices", title="test", options=[a, other], selected=selection))
            self.assertFalse(self.dest.exists())

    @unittest.skipUnless(importlib.util.find_spec("matplotlib"), "Matplotlib not installed")
    def test_identity_from_rendered_scale_and_duplicate_points(self):
        (self.root / "qa.csv").write_bytes(b"x,y\n-1,-2\n2,1\n2,1\n3,\n")
        spec = dict(
            kind="xy",
            csv="qa.csv",
            x="x",
            y="y",
            identity=True,
            mark="point",
            x_unit="mm",
            y_unit="mm",
            width_mm=89,
        )
        for changes in (dict(mark="line"), dict(y_unit="m"), dict(identity="false")):
            with self.assertRaises(ValueError):
                self.run_spec({**spec, **changes})
        meta = self.run_spec(spec)
        display = meta["display"]
        self.assertTrue(display["identity"]["same_limits"])
        self.assertAlmostEqual(display["identity"]["y_to_x_scale"], 1)
        self.assertEqual(meta["series"]["y"]["repeated_xy"], 1)
        self.assertEqual(meta["series"]["y"]["valid"], 3)
        self.assertEqual(meta["series"]["y"]["gaps"], 1)

    @unittest.skipUnless(importlib.util.find_spec("matplotlib"), "Matplotlib not installed")
    def test_visual_conflicts_come_from_ink_and_final_axes(self):
        from figure_quality import inspect_xy
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_agg import FigureCanvasAgg

        fig = Figure(figsize=(4, 2))
        FigureCanvasAgg(fig)
        ax = fig.subplots()
        ax.set(xlim=(0, 1), ylim=(0, 1))
        (a,) = ax.plot([0, 0.5, 1], [0.1, 0.5, 0.5])
        (b,) = ax.plot([0, 0.5, 1], [0.9, 0.5, 0.5])
        (c,) = ax.plot([0, 1], [0.95, 0.95])
        audit = inspect_xy(ax, {"a": a, "b": b, "c": c}, identity=True)
        self.assertFalse(audit["identity"]["equal_units"])
        self.assertEqual([p["pair"] for p in audit["ink_overlap"]], [["a", "b"]])
        self.assertTrue(all(0 < f < 1 for f in audit["ink_overlap"][0]["fraction"]))
        ax.set_aspect("equal")
        self.assertTrue(inspect_xy(ax, identity=True)["identity"]["equal_units"])
        self.assertEqual(list(a.get_ydata()), [0.1, 0.5, 0.5])

    def test_feedback_and_conditions(self):
        s = dict(tree(), kind="flow", decisions=["a"])
        with self.assertRaises(ValueError):
            cv.graph(s)
        s["edges"] = [["a", "b", "retry"], ["b", "a"], ["a", "c", "accept"]]
        self.assertIn('label="retry"', cv.graph(s))

    def test_without_graphviz_never_claim_render(self):
        with patch.object(cv.shutil, "which", return_value=None):
            result = self.run_spec(tree())
        self.assertEqual(set(result["outputs"]), {"diagram.dot"})
        self.assertEqual(result["human_visual_review"], "pending")
        with self.assertRaises(ValueError):
            self.run_spec(tree())

    def test_association_and_range(self):
        for fields in (
            {"location": "vertex"},
            {"location": "gauss"},
            {"values": [1.1]},
            {"range": "01"},
            {"values": "1"},
            {"range": [1, 1]},
            {"values": [-1], "range": [-1, 1]},
            {"frame": ""},
        ):
            s = surface()
            s["field"].update(fields)
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                cv.check_mesh(s)
        s = surface()
        s["field"].update(location="vertex", signed=True, values=[-1, 0, 1], range=[-1, 1])
        self.assertEqual(cv.check_mesh(s)[2]["intensitymode"], "vertex")

    def test_explicit_units(self):
        from figure_quality import axis_title

        self.assertEqual(axis_title("Force (N)", "N"), "Force (N)")
        with self.assertRaisesRegex(ValueError, "unit"):
            axis_title("Force (N)", "kN", "Load")

    @unittest.skipUnless(
        importlib.util.find_spec("matplotlib") and importlib.util.find_spec("pymupdf"),
        "Print check requires Matplotlib and PyMuPDF",
    )
    def test_placed_size_and_overlay(self):
        from figure_quality import proof

        names = ["Reference panel long connector", "Modified panel short connector"]
        rows = [f"{x},{y},{name}" for name in names for x, y in [(0, 0), (1, 3), (0, 2)]]
        (self.root / "qa.csv").write_text("x,y,g\n" + "\n".join(rows), encoding="utf8")
        meta = self.run_spec(
            dict(
                kind="xy",
                csv="qa.csv",
                x="x",
                y="y",
                x_title="Slip",
                group="g",
                x_unit="mm",
                y_unit="N",
                width_mm=89,
            )
        )
        self.assertEqual(meta["overlaid_series"], [names])
        pdf = self.dest / "plot.pdf"
        actual = proof(pdf, self.root / "actual", 89, 7, names + ["Slip (mm)"])[0]
        self.assertEqual(actual["signals"], [])
        reduced = proof(pdf, self.root / "small", 40, 7, ["Not in chart"])[0]
        self.assertIn("small type at intended width", reduced["signals"])
        self.assertEqual(reduced["missing"], ["Not in chart"])

    def test_geometry_only_and_invalid_faces(self):
        s = surface()
        del s["field"]
        self.assertNotIn("intensity", cv.check_mesh(s)[2])
        for face in ([1, 2, 3], [-1, 0, 2], [0, 0, 1]):
            with self.assertRaises(ValueError):
                cv.check_mesh(dict(s, triangles=[face]))

    def test_failed_build_leaves_no_output(self):
        with self.assertRaises(ValueError):
            self.run_spec(dict(tree(), start="unknown"))
        self.assertFalse(self.dest.exists())

    @unittest.skipUnless(shutil.which("dot"), "Graphviz not installed")
    def test_diagram_render(self):
        meta = self.run_spec(dict(tree(), width_mm=89))
        self.assertLessEqual(meta["layout"]["fit_width_mm"], 89)
        xml = ET.parse(self.dest / "diagram.svg")
        self.assertIn("Root", "".join(xml.getroot().itertext()))

    @unittest.skipUnless(importlib.util.find_spec("matplotlib"), "Matplotlib not installed")
    def test_xy_render(self):
        (self.root / "qa.csv").write_bytes(b"x,y\n0,0\n1,1\n2,\n3,4\n")
        record = self.run_spec(dict(kind="xy", csv="qa.csv", x="x", y="y", x_unit="mm", y_unit="N"))
        self.assertEqual(record["series"]["y"]["gaps"], 1)
        svg = ET.parse(self.dest / "plot.svg")
        self.assertIn("x (mm)", "".join(svg.getroot().itertext()))

    @unittest.skipUnless(importlib.util.find_spec("plotly"), "Plotly not installed")
    def test_mesh_render_source(self):
        meta = self.run_spec(dict(surface(), eye=[-1, 2, 3]))
        self.assertEqual(meta["eye"], [-1, 2, 3])
        html = (self.dest / "mesh.html").read_text(encoding="utf-8")
        self.assertIn('"intensitymode":"cell"', html.replace(" ", ""))
        self.assertNotIn('<script src="https://cdn.plot.ly', html)


if __name__ == "__main__":
    unittest.main()
