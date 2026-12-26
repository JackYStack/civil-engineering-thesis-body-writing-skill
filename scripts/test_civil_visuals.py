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

    def test_preserve_cycles_gaps_and_groups(self):
        data = b"x,y,g\n0,0,a\n1,2,a\n1,1,b\n0,1,a\n0,,a\n-1,-2,a\n"
        groups = cv.series(dict(x="x", y="y", group="g"), data)
        self.assertEqual(groups["a"], [(0, 0), (1, 2), (0, 1), (0, None), (-1, -2)])
        self.assertEqual(groups["b"], [(1, 1)])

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
