"""Source-aware checks for individual figure components. Coordinates are supplied by the renderer."""
from __future__ import annotations

from dataclasses import dataclass
from math import dist, hypot, isclose, isfinite
from typing import Sequence

Point = tuple[float, float]
Line = tuple[Point, Point]
MM = {"µm": 0.001, "μm": 0.001, "mm": 1.0, "cm": 10.0, "m": 1000.0}


def _dot(p, q):
    return p[0] * q[0] + p[1] * q[1]


def _diff(a, b):
    return (a[0] - b[0], a[1] - b[1])


def _at(start, step, t):
    return (start[0] + t * step[0], start[1] + t * step[1])


def _inside(p, line, eps):
    a, b = line
    d = _diff(b, a)
    if not _dot(d, d):
        return False
    t = max(0.0, min(1.0, _dot(_diff(p, a), d) / _dot(d, d)))
    return dist(p, _at(a, d, t)) <= eps


def _points_ok(points):
    return all(len(p) == 2 and all(isfinite(v) for v in p) for p in points)


@dataclass(frozen=True)
class LinearDimension:
    """A straight, unbroken, aligned dimension chain with explicit extension strokes.

    reference is the rendered location of the first physical boundary. direction is
    the projected positive direction, independent of the annotation being checked.
    steps_mm contains adjacent distances, marks the actual slash or arrow strokes.
    Labels are (rendered centre, displayed number, displayed unit).
    """

    reference: Point
    direction: Point
    steps_mm: tuple[float, ...]
    scale: float
    line: Line
    witnesses: tuple[Line, ...]
    marks: tuple[Line, ...]
    labels: tuple[tuple[Point, float, str], ...]


def dimension_issues(
    d: LinearDimension,
    *,
    tolerance: float,
    extension_gap: float = 0,
    value_tolerance_mm: float = 0.0,
) -> list[str]:
    """Return defects. Tolerances and allowed gaps are supplied in drawing units except as marked."""
    params = (*d.steps_mm, d.scale, *d.direction, tolerance, extension_gap, value_tolerance_mm)
    if (
        not d.steps_mm
        or not all(isfinite(x) for x in params)
        or min(*d.steps_mm, d.scale, hypot(*d.direction)) <= 0
        or min(tolerance, extension_gap, value_tolerance_mm) < 0
    ):
        return ["reference"]
    if not _points_ok(
        [
            d.reference,
            *d.line,
            *(p for pair in (*d.witnesses, *d.marks) for p in pair),
            *(p for p, _, _ in d.labels),
        ]
    ):
        return ["nonfinite"]
    v = tuple(x / hypot(*d.direction) for x in d.direction)
    normal = (-v[1], v[0])
    start, end = d.line
    height = _dot(_diff(start, d.reference), normal)
    foot = _at(d.reference, normal, height)
    offsets = [0.0]
    for step in d.steps_mm:
        offsets.append(offsets[-1] + d.scale * step)
    if min(d.steps_mm) * d.scale <= 2 * tolerance:
        return ["resolution"]
    ends = [_at(foot, v, x) for x in offsets]
    errors = set()
    if dist(start, ends[0]) > tolerance or dist(end, ends[-1]) > tolerance:
        errors.add("dimension-line")
    if len(d.witnesses) != len(ends):
        errors.add("witness")

    def mark_hits(line, vertex):
        dr = _diff(line[1], line[0])
        return (
            _inside(vertex, line, tolerance)
            and min(abs(_dot(v, dr)), abs(_dot(normal, dr))) > tolerance
        )

    for i, (x, vertex) in enumerate(zip(offsets, ends)):
        target = _at(d.reference, v, x)
        if i < len(d.witnesses):
            w = d.witnesses[i]
            if (
                not _inside(vertex, w, tolerance)
                or not _inside(target, w, extension_gap + tolerance)
                or any(abs(_dot(_diff(p, vertex), v)) > tolerance for p in w)
            ):
                errors.add("witness")
        strokes = [m for m in d.marks if mark_hits(m, vertex)]
        if not strokes:
            errors.add("terminator")
        elif len(strokes) == 1:
            if min(dist(p, vertex) for p in strokes[0]) <= tolerance:
                errors.add("terminator")
        elif len(strokes) == 2:
            tips = [max(m, key=lambda p: dist(p, vertex)) for m in strokes]
            if (
                any(min(dist(p, vertex) for p in m) > tolerance for m in strokes)
                or _dot(_diff(tips[0], vertex), normal) * _dot(_diff(tips[1], vertex), normal) >= 0
            ):
                errors.add("terminator")
        else:
            errors.add("terminator")
    if any(sum(mark_hits(line, p) for p in ends) != 1 for line in d.marks):
        errors.add("terminator")
    if len(d.labels) != len(d.steps_mm):
        errors.add("label-count")
    for i, (p, number, unit) in enumerate(d.labels[: len(d.steps_mm)]):
        x = _dot(_diff(p, foot), v)
        if not offsets[i] + tolerance < x < offsets[i + 1] - tolerance:
            errors.add("label-location")
        if unit not in MM:
            errors.add("unit")
        elif not isfinite(number) or not isclose(
            number * MM[unit], d.steps_mm[i], abs_tol=value_tolerance_mm, rel_tol=1e-12
        ):
            errors.add("value")
    return sorted(errors)


@dataclass(frozen=True)
class PlaneScale:
    """Axis-aligned planar view. Pixel edges or source drawing units, not pixel centres.

    crop and viewport have (left, top, right, bottom) in their respective spaces.
    pitch_mm must come from an independent physical calibration. Do not fit it to the bar.
    """

    size: Point
    pitch_mm: Point
    viewport: tuple[float, float, float, float]
    projection: str
    crop: tuple[float, float, float, float] | None = None


def scale_bar_issues(
    plane: PlaneScale | None,
    line: Line,
    value: float,
    unit: str,
    *,
    tolerance_mm: float,
    aspect_rtol: float,
) -> list[str]:
    """Check an in-frame scale bar or a known physical span on an orthographic/calibrated plane."""
    if plane is None or plane.projection not in ("orthographic", "rectified"):
        return ["calibration"]
    w, h = plane.size
    a, b, c, d = plane.crop if plane.crop is not None else (0, 0, w, h)
    l, t, r, u = plane.viewport
    px, py = plane.pitch_mm
    if not _points_ok(
        [*line, (w, h), (a, b), (c, d), (l, t), (r, u), (px, py), (tolerance_mm, aspect_rtol)]
    ) or not (
        0 <= a < c <= w
        and 0 <= b < d <= h
        and l < r
        and t < u
        and min(px, py) > 0
        and tolerance_mm >= 0
        and 0 <= aspect_rtol < 1
    ):
        return ["calibration"]
    errors = []
    scale_x = (c - a) * px / (r - l)
    scale_y = (d - b) * py / (u - t)
    if not isclose(scale_x, scale_y, rel_tol=aspect_rtol):
        errors.append("aspect")
    if any(not (l <= x <= r and t <= y <= u) for x, y in line):
        errors.append("outside")
    dx, dy = _diff(*line)
    length = hypot(dx * scale_x, dy * scale_y)
    if unit not in MM:
        errors.append("unit")
    elif (
        not isfinite(value)
        or value <= 0
        or length <= 0
        or not isclose(length, value * MM[unit], abs_tol=tolerance_mm, rel_tol=1e-12)
    ):
        errors.append("length")
    return errors


def colorbar_issues(
    image, bar, *, values, label, bounds, ticks, missing_label=None, cell_format=None
):
    """Check a linear imshow matrix with an increasing, numeric Matplotlib colorbar.

    Supply independent original values and the expected caption (quantity with unit),
    numeric range and tick values. Masked cells require a separate explicit key.
    Returns issue codes. No attempt to infer dimensional equivalence from strings.
    """
    import numpy as np
    from matplotlib.colors import Normalize
    from matplotlib.image import AxesImage

    lo, hi = bounds
    source = np.ma.masked_invalid(np.ma.asarray(values, dtype=float))
    if (
        not isinstance(image, AxesImage)
        or source.ndim != 2
        or source.count() == 0
        or not label.strip()
        or not (isfinite(lo) and isfinite(hi) and lo < hi)
        or len(ticks) < 2
        or not np.isfinite(ticks).all()
        or not np.all(np.diff(ticks) > 0)
        or ticks[0] < lo
        or ticks[-1] > hi
    ):
        return ["reference"]
    fig = image.get_figure()
    if (
        bar is None
        or bar.mappable is not image
        or bar.ax.get_figure() is not fig
        or image.axes not in fig.axes
        or bar.ax not in fig.axes
        or image not in image.axes.images
    ):
        return ["binding"]
    errors = set()
    fig.canvas.draw()
    arr = image.get_array()
    if (
        source.shape != arr.shape
        or not np.array_equal(np.ma.getmaskarray(source), np.ma.getmaskarray(arr))
        or not np.allclose(np.ma.filled(source, 0), np.ma.filled(arr, 0), rtol=1e-7, atol=0)
    ):
        errors.add("matrix")
    if cell_format is not None:
        # Opt in only for numeric labels at default imshow cell centres.
        def clean(txt):
            return txt.strip().replace("−", "-")

        def at_center(artist):
            xy = artist.get_transform().transform(artist.get_position())
            x, y = image.axes.transData.inverted().transform(xy)
            return (
                (round(y), round(x)) if max(abs(x - round(x)), abs(y - round(y))) < 1e-6 else None
            )

        labels = {}
        for artist in image.axes.texts:
            if artist.get_visible():
                labels.setdefault(at_center(artist), []).append(clean(artist.get_text()))
        mask = np.ma.getmaskarray(source)
        for i, j in np.ndindex(source.shape):
            texts = labels.get((i, j), [])
            expected_text = [] if mask[i, j] else [clean(format(source[i, j], cell_format))]
            if texts != expected_text:
                errors.add("cell-label")
                break
    if (
        type(image.norm) is not Normalize
        or image.norm is not bar.norm
        or image.cmap is not bar.cmap
        or not np.allclose(image.get_clim(), bounds, atol=0, rtol=1e-10)
    ):
        errors.add("mapping")
    vertical = bar.orientation == "vertical"
    axis = bar.ax.yaxis if vertical else bar.ax.xaxis
    if not axis.label.get_visible() or axis.label.get_text().strip() != label.strip():
        errors.add("quantity-unit")
    if (
        not image.get_visible()
        or not image.axes.get_visible()
        or not bar.ax.get_visible()
        or not axis.get_visible()
        or not bar.ax.axison
        or bar.solids is None
        or not bar.solids.get_visible()
        or image.get_alpha() is not None
        and not np.all(np.asarray(image.get_alpha()) == 1)
    ):
        errors.add("visibility")
    actual = bar.get_ticks()
    texts = axis.get_ticklabels()
    if (
        len(actual) != len(ticks)
        or len(texts) != len(ticks)
        or not np.allclose(actual, ticks, rtol=1e-9, atol=1e-12)
    ):
        errors.add("ticks")
    if axis.get_offset_text().get_text():
        errors.add("tick-text")
    for txt, num in zip(texts, ticks):
        try:
            shown = float(txt.get_text().replace("−", "-"))
        except ValueError:
            errors.add("tick-text")
            continue
        if not txt.get_visible() or not isclose(shown, num, rel_tol=1e-9, abs_tol=1e-12):
            errors.add("tick-text")
    # Verify actual tick positions and the painted lookup table, not only object identity.
    coords = np.zeros((len(ticks), 2))
    coords[:, int(vertical)] = ticks
    pos = bar.ax.transAxes.inverted().transform(bar.ax.transData.transform(coords))[
        :, int(vertical)
    ]
    if not np.allclose(pos, (np.asarray(ticks) - lo) / (hi - lo), rtol=1e-7, atol=1e-7):
        errors.add("tick-position")
    if bar.solids is not None:
        rgba = bar.solids.get_facecolors()
        mesh = bar.solids.get_coordinates()
        # QuadMesh may pack both orientations along its first dimension.
        dim = int(vertical)
        a, b = mesh[:, 0, dim], mesh[0, :, dim]
        edges = a if np.ptp(a) > np.ptp(b) else b
        expected = image.to_rgba((edges[1:] + edges[:-1]) / 2)
        if (
            rgba.shape != expected.shape
            or not np.allclose(rgba, expected, atol=1 / 255)
            or np.any(rgba[:, 3] < 1)
            or len(np.unique(rgba, axis=0)) < 2
        ):
            errors.add("paint")
    shown_lo, shown_hi = image.get_clim()
    for low, flag in ((True, source.min() < shown_lo), (False, source.max() > shown_hi)):
        if not flag:
            continue
        cmap = image.cmap
        extreme = cmap.get_under() if low else cmap.get_over()
        provided = bar.extend in (("min", "both") if low else ("max", "both"))
        if image.norm.clip or not provided or np.allclose(extreme, cmap(0.0 if low else 1.0)):
            errors.add("clipped")
    if np.ma.getmaskarray(source).any():
        bad = image.cmap.get_bad()
        palette = np.vstack(
            (
                image.cmap(np.linspace(0, 1, image.cmap.N)),
                image.cmap.get_under(),
                image.cmap.get_over(),
            )
        )
        if bad[3] != 1 or np.any(np.all(np.isclose(palette, bad, atol=1 / 255), axis=1)):
            errors.add("missing-color")
        if (
            missing_label is None
            or not missing_label.strip()
            or not any(
                a.get_visible() and a.get_text().strip() == missing_label.strip()
                for a in (*fig.texts, *image.axes.texts, *bar.ax.texts)
            )
        ):
            errors.add("missing-key")
    return sorted(errors)


def compare_colorbars(images: Sequence) -> list[str]:
    """For a preselected comparable quantity/unit only. Check range, direction and lookup."""
    import numpy as np
    from matplotlib.colors import Normalize

    if len(images) < 2 or any(type(im.norm) is not Normalize for im in images):
        return ["reference"]
    ref = images[0]
    for image in images[1:]:
        palette = np.linspace(0, 1, max(image.cmap.N, ref.cmap.N) + 1)
        if (
            image.norm.clip != ref.norm.clip
            or not np.allclose(ref.get_clim(), image.get_clim(), rtol=1e-10, atol=0)
            or not np.allclose(ref.cmap(palette), image.cmap(palette), atol=1 / 255)
            or not np.allclose(ref.cmap.get_bad(), image.cmap.get_bad(), atol=1 / 255)
            or not np.allclose(ref.cmap.get_under(), image.cmap.get_under(), atol=1 / 255)
            or not np.allclose(ref.cmap.get_over(), image.cmap.get_over(), atol=1 / 255)
        ):
            return ["inconsistent"]
    return []


Box = tuple[float, float, float, float]


@dataclass(frozen=True)
class Route:
    """A node-to-node polyline and a separately measured arrow base centre and tip.

    Path starts at the source port and ends on the arrow shaft, at or inside its
    head. Labels, if present, are rendered text and measured extents.
    """

    source: str
    target: str
    path: tuple[Point, ...]
    head: Line
    label: str = ""
    label_box: Box | None = None


def _valid_box(box):
    return all(isfinite(x) for x in box) and box[2] > box[0] and box[3] > box[1]


def _at_box(p, box, tol):
    l, t, r, b = box
    x, y = p
    return (
        l - tol <= x <= r + tol
        and t - tol <= y <= b + tol
        and min(abs(l - x), abs(r - x), abs(t - y), abs(b - y)) <= tol
    )


def _cross(a, b, box):
    """Clip a finite segment to an axis-aligned closed rectangle."""
    u, v = 0.0, 1.0
    for start, delta, lo, hi in zip(a, _diff(b, a), box[:2], box[2:]):
        if not delta:
            if not lo <= start <= hi:
                return False
        else:
            t, s = (lo - start) / delta, (hi - start) / delta
            u, v = max(u, min(t, s)), min(v, max(t, s))
            if u > v:
                return False
    return True


def _pad(box, d):
    l, t, r, b = box
    return l - d, t - d, r + d, b + d


def _overlaps(a, b):
    return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]


def route_issues(
    nodes: dict[str, Box],
    routes: Sequence[Route],
    expected: Sequence[tuple[str, str, str]],
    *,
    tolerance: float,
    label_gap: float,
) -> list[str]:
    """Check directed edges and non-rotated branch labels against an independent relation list.

    Supports rectangular nodes and piecewise linear arrows with explicit ports.
    Tolerance and maximum label gap are in the rendered coordinate system.
    """
    from collections import Counter

    if (
        not nodes
        or not expected
        or not isfinite(tolerance)
        or not isfinite(label_gap)
        or tolerance < 0
        or label_gap < 0
        or any(not _valid_box(b) for b in nodes.values())
        or any(a not in nodes or b not in nodes for a, b, _ in expected)
    ):
        return ["reference"]
    err = set()
    if Counter((r.source, r.target) for r in routes) != Counter((a, b) for a, b, _ in expected):
        err.add("relations")
    if Counter((r.source, r.target, r.label) for r in routes) != Counter(expected):
        err.add("conditions")
    for key, box in nodes.items():
        if any(_overlaps(box, b) for k, b in nodes.items() if key != k):
            err.add("nodes")
    paths = []
    for route in routes:
        p = route.path
        if (
            route.source not in nodes
            or route.target not in nodes
            or len(p) < 2
            or not _points_ok((*p, *route.head))
        ):
            err.add("path")
            continue
        base, tip = route.head
        if not _at_box(p[0], nodes[route.source], tolerance):
            err.add("tail")
        if not _at_box(tip, nodes[route.target], tolerance):
            err.add("tip")
        if (
            dist(base, tip) <= tolerance
            or _dot(_diff(tip, base), _diff(p[-1], p[-2])) <= 0
            or not _inside(base, (p[-2], tip), tolerance)
            or not _inside(p[-1], (base, tip), tolerance)
        ):
            err.add("arrow")
        pairs = list(zip(p, p[1:] + (tip,)))
        paths.append((route, pairs))
        for other, box in nodes.items():
            margin = min(max(tolerance, 1e-10), min(box[2] - box[0], box[3] - box[1]) / 4)
            bound = _pad(box, -margin) if other in (route.source, route.target) else box
            if any(_cross(a, b, bound) for a, b in pairs):
                err.add("through-node")
    if len(paths) != len(routes):
        return sorted(err)
    boxes = []
    for route, segments in paths:
        box = route.label_box
        if not route.label and box is None:
            continue
        if not route.label or box is None or not _valid_box(box):
            err.add("label")
            continue
        if any(_overlaps(box, b) for b in [*nodes.values(), *boxes]) or any(
            _cross(a, b, box) for _, pairs in paths for a, b in pairs
        ):
            err.add("label-overlap")
        boxes.append(box)
        near = [
            other
            for other, pairs in paths
            if any(_cross(a, b, _pad(box, label_gap)) for a, b in pairs)
        ]
        if len(near) != 1 or near[0] is not route:
            err.add("label-owner")
    return sorted(err)
