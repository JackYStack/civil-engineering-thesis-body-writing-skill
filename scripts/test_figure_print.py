"""Offline behavioural tests for quantitative line panels and their print layout."""
import importlib.util
from dataclasses import replace
import unittest
from unittest.mock import patch

from figure_annotations import Reading, place_readings, verify_readings
from figure_composition import (
    Panel,
    check_detail,
    check_line_keys,
    compare_scales,
    compose_panels,
    detail_decision,
    detail_windows,
    linear_ticks,
)
from figure_print import arrange_lines, marker_edges


class Groups(unittest.TestCase):
    def test_reflow_does_not_rescale(self):
        args = dict(width_mm=150, height_mm=165, subcaption_mm=7, caption_mm=12)
        ps = [Panel(k, 72, 56, 35, "pair") for k in "ab"]
        self.assertEqual(compose_panels(ps, **args)["chosen"]["rows"], [["a", "b"]])
        wide = [replace(p, width=91) for p in ps]
        self.assertEqual(compose_panels(wide, **args)["chosen"]["rows"], [["a"], ["b"]])
        self.assertIsNone(compose_panels(wide, **dict(args, height_mm=110))["chosen"])
        bad = [replace(p, caption_width=120) for p in ps]
        self.assertEqual(compose_panels(bad, **args)["chosen"]["rows"], [["a"], ["b"]])
        with self.assertRaises(ValueError):
            compose_panels(ps, **args, patterns=[[1]])


@unittest.skipUnless(importlib.util.find_spec("matplotlib"), "optional plot dependency")
class Draw(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import matplotlib as mpl

        mpl.use("Agg")
        from matplotlib import pyplot

        cls.plt = pyplot

    def tearDown(self):
        self.plt.close("all")

    def fresh(self, w=100):
        fig = self.plt.figure(figsize=(w / 25.4, 72 / 25.4), dpi=200)
        a = fig.add_axes([0.17, 0.22, 0.77, 0.72])
        a.set(xlabel="Time (s)", ylabel="Load (kN)", xlim=(0, 10), ylim=(0, 10))
        a.plot([1, 4, 8], [2, 3, 4], "-o", ms=3, gid="A", label="First")
        a.plot([1, 4, 8], [5, 6, 7], "--s", ms=3, gid="B", label="Next")
        return a

    def target(self):
        return Reading("A", 1, "y", 3.0, "kN", 1, "raw row 2")

    def test_independent_panel(self):
        a = self.fresh()
        report = arrange_lines(
            a, ["A", "B"], ("s", "kN"), zero=["x", "y"], readings=[self.target()]
        )
        self.assertEqual(report["status"], "placed")
        self.assertEqual(verify_readings(a, report["attempts"][-1]["labels"]), 1)

    def test_retry_other_legend_only_for_layout(self):
        a = self.fresh()
        first = {"status": "reflow", "reason": "clearance", "items": []}
        calls = []

        def try_label(ax, readings, **kwargs):
            calls.append(tuple(ax.get_legend().get_window_extent().extents))
            return first if len(calls) == 1 else place_readings(ax, readings, **kwargs)

        with patch("figure_annotations.place_readings", side_effect=try_label):
            r = arrange_lines(a, ["A", "B"], ("s", "kN"), readings=[self.target()])
        self.assertEqual(r["status"], "placed")
        self.assertNotEqual(calls[0], calls[1])

    def test_symbol_selection_after_closing_a_zoom_window(self):
        from figure_print import marker_candidates
        from figure_layout import curve_frame
        a = self.fresh()
        a.set(xlim=(1, 10), ylim=(0, 4))
        curve_frame(a)
        a.figure.canvas.draw()
        self.assertEqual(marker_candidates(a, a.lines[0]).tolist(), [False, True, False])
        self.assertEqual(list(a.lines[0].get_ydata()), [2, 3, 4])
        self.assertEqual(tuple(a.get_ylim()), (0, 4))

    def test_marker_clearance_and_locked_range(self):
        a = self.fresh()
        a.set_xlim(1, 8)
        self.assertEqual(marker_edges(a, ["A", "B"])["reason"], "locked")
        self.assertEqual(a.get_xlim(), (1, 8))
        padded = marker_edges(a, ["A", "B"], locked=("top", "bottom"))
        self.assertEqual(padded["status"], "padded")
        self.assertTrue(all(v["gap_mm"] >= 0.4 for v in padded["after"].values()))
        self.assertEqual(marker_edges(a, ["A", "B"])["status"], "clear")
        a.set_xlim(1.5, 8)
        self.assertEqual(marker_edges(a, ["A"], locked=())["reason"], "outside-domain")

    def test_checked_input(self):
        a = self.fresh()
        for change in [
            dict(index=-1),
            dict(unit="N"),
            dict(value=3.001),
            dict(value=float("nan")),
            dict(source=""),
            dict(curve="B"),
            dict(digits=-1),
        ]:
            with self.assertRaises(ValueError):
                place_readings(a, [replace(self.target(), **change)])
        self.assertFalse(a.texts)

    def test_reading_integrity_and_route(self):
        a = self.fresh()
        q = place_readings(a, [self.target()], leaders="required")
        self.assertEqual(verify_readings(a, q), 1)
        route = next(l for l in a.lines if l.get_gid().startswith("leader-"))
        route.remove()
        with self.assertRaises(ValueError):
            verify_readings(a, q)
        a = self.fresh()
        q = place_readings(a, [self.target()])
        a.texts[-1].set_text("4.0 kN")
        with self.assertRaises(ValueError):
            verify_readings(a, q)

    def test_fail_without_partial_annotations(self):
        a = self.fresh()
        a.axvspan(0, 10, color="gray")
        self.assertEqual(place_readings(a, [self.target()])["status"], "reflow")
        self.assertFalse(a.texts)
        self.assertEqual(len(a.lines), 2)

    def test_precision_and_overlapping_points(self):
        a = self.fresh()
        a.plot([1, 8], [3.01, 3.02], "o", gid="C")
        rs = [
            replace(self.target(), series="C", index=i, value=v) for i, v in enumerate((3.01, 3.02))
        ]
        self.assertEqual(place_readings(a, rs)["reason"], "precision")
        self.assertEqual(place_readings(a, [rs[0], rs[0]])["reason"], "coincident")
        a.lines[-1].set_data([1, 1.005], [3.01, 3.02])
        self.assertEqual(place_readings(a, rs)["reason"], "markers-overlap")

    def test_same_ticks_do_not_imply_same_printed_scale(self):
        a, b = self.fresh(), self.fresh()
        for ax in (a, b):
            self.assertEqual(linear_ticks(ax, "x", "s", ["A"], zero=True)["status"], "placed")
        self.assertGreater(compare_scales([a, b], "x", "s"), 0)
        b.set_position([0.2, 0.2, 0.5, 0.6])
        with self.assertRaises(ValueError):
            compare_scales([a, b], "x", "s")
        a.set_xlim(2, 9)
        with self.assertRaises(ValueError):
            linear_ticks(a, "x", "s", ["A"])
        with self.assertRaises(ValueError):
            linear_ticks(a, "x", "s", ["A"], detail=True, zero=True)
        b.set_xscale("log")
        with self.assertRaises(ValueError):
            linear_ticks(b, "x", "s", ["A"])

    def test_frame_and_unmodified_source(self):
        from matplotlib.patches import Rectangle

        a, b = self.fresh(), self.fresh()
        b.set(xlim=(3, 5), ylim=(2, 4))
        target = [("A", (4, 3)), ("A", (4.2, 3.05))]
        p = detail_decision(a, b, target, "y", required_mm=1.0)
        self.assertEqual(p["decision"], "detail")
        frame = a.add_patch(Rectangle((3, 2), 2, 2, fill=False))
        self.assertEqual(check_detail(a, b, ["A"], frame, p), {"A": 3})
        b.lines[0].set_ydata([2, 3, 4.1])
        with self.assertRaises(ValueError):
            check_detail(a, b, ["A"], frame, p)
        frame.set_x(3.1)
        with self.assertRaises(ValueError):
            check_detail(a, b, ["A"], frame, p)

    def test_no_extra_zoom(self):
        a, b = self.fresh(), self.fresh()
        p = detail_windows(
            a, b, [("A", (4.0, 3.0)), ("B", (4.0, 6.0))], "y", required_mm=2, series=["A", "B"]
        )
        self.assertEqual(p["decision"], "overview")
        self.assertEqual(b.get_xlim(), (0, 10))

    def test_correct_key_and_gray(self):
        a = self.fresh()
        a.legend()
        self.assertEqual(len(check_line_keys(a, ["A", "B"])), 2)
        a.get_legend().texts[0].set_text("Other")
        with self.assertRaises(ValueError):
            check_line_keys(a, ["A", "B"])
        a.lines[1].set_marker("o")
        a.lines[1].set_linestyle("-")
        a.legend()
        with self.assertRaises(ValueError):
            check_line_keys(a, ["A", "B"])


if __name__ == "__main__":
    unittest.main()
