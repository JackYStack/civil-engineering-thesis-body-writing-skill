"""Place a small set of required numerical readings on a rendered Matplotlib panel."""

from dataclasses import dataclass
from math import hypot, isfinite

from figure_layout import Obstacles
from figure_composition import _axis, _number, _on_curve


@dataclass(frozen=True)
class Reading:
    series: str  # unique gid of a measured curve or a verified reading marker
    index: int
    component: str  # x or y
    value: float  # independent check against the source, before rounding
    unit: str
    digits: int
    source: str  # cell, record or interpolation reference
    curve: str = ""  # when using a separate reading marker, check its parent path


def _point(ax, r):
    import numpy as np

    matches = [l for l in ax.lines if l.get_gid() == r.series and l.get_visible()]
    if len(matches) != 1 or not r.series or not r.source.strip():
        raise ValueError("Specify one visible line and a source record for each reading.")
    line = matches[0]
    if not line.get_transform() == ax.transData:
        raise ValueError("Use data coordinates for readings.")
    if r.component not in ("x", "y") or type(r.digits) is not int or not 0 <= r.digits <= 12:
        raise ValueError("Specify an axis and a valid decimal precision.")
    _axis(ax, r.component, r.unit)
    data = line.get_xydata()
    if type(r.index) is not int or not 0 <= r.index < len(data):
        raise ValueError("Check the source row index.")
    point = data[r.index]
    if (
        not np.isfinite(point).all()
        or not isfinite(r.value)
        or float(point["xy".index(r.component)]) != r.value
    ):
        raise ValueError("Stale, non-finite or inconsistent reading.")
    if r.curve:
        _on_curve(ax, r.curve, point)
    px = ax.transData.transform(point)
    if not ax.bbox.padded(1e-6).contains(*px):
        raise ValueError("The reading is outside the visible panel.")
    return tuple(map(float, px))


def _distance(p, b):
    x, y = p
    return hypot(max(b.x0 - x, x - b.x1, 0), max(b.y0 - y, y - b.y1, 0))


def _competitors(ax, points, point):
    """Include unlabelled neighbouring markers in the attribution check."""
    neighbours = {p for p in points if p != point}
    for line in ax.lines:
        if (
            line.get_visible()
            and line.get_marker() != "None"
            and line.get_transform() == ax.transData
        ):
            for x, y in line.get_transform().transform(line.get_xydata()):
                if (x, y) != point and ax.bbox.contains(x, y):
                    neighbours.add((float(x), float(y)))
    return neighbours


def _clearance(scene, box, gap):
    hits = scene.conflicts(box, gap, inside=True)
    inside = scene.panel.padded(-max(1.1, gap) * scene.scale)
    if not (inside.contains(*box.p0) and inside.contains(*box.p1)) and "panel-boundary" not in hits:
        hits.append("panel-boundary")
    return hits


def _options(p, w, h, scene, others, gap, report):
    from matplotlib.transforms import Bbox

    unit = scene.scale
    for radius in (1.25, 1.9, 2.6, 3.3):
        for i, (u, v) in enumerate(
            ((-1, 1), (1, 1), (-1, -1), (1, -1), (0, 1), (0, -1), (-1, 0), (1, 0))
        ):
            d = radius * unit / hypot(u, v)
            x, y = p[0] + u * (w / 2 + d), p[1] + v * (h / 2 + d)
            box = Bbox.from_bounds(x - w / 2, y - h / 2, w, h)
            blocked = _clearance(scene, box, gap)
            if blocked:
                report.update(blocked)
                continue
            if any(_distance(o, box) <= _distance(p, box) + gap * unit for o in others):
                report.update(["ambiguous"])
                continue
            yield (radius + 0.01 * i, box, ())


def _trim(vertices, start, end):
    import numpy as np

    pts = np.asarray(vertices, dtype=float)
    lengths = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    if lengths[0] <= start or lengths[-1] <= end or sum(lengths) <= start + end:
        return ()
    pts[0] += start * (pts[1] - pts[0]) / lengths[0]
    pts[-1] += end * (pts[-2] - pts[-1]) / np.linalg.norm(pts[-2] - pts[-1])
    return tuple(tuple(map(float, v)) for v in pts)


def _ink_check(ax, scene, *, ignore=None):
    """Conservative raster footprints plus continuous paths through dashed gaps."""
    import numpy as np
    from matplotlib.path import Path

    w, h = map(int, scene.page.size)
    blocked = np.zeros((h, w), bool)
    for _, b, mask in scene.items:
        x, y = np.maximum(0, np.floor(b.p0).astype(int))
        u, v = np.ceil(b.p1).astype(int)
        if u <= x or v <= y:
            continue
        blocked[y:v, x:u] |= True if mask is None else mask
    solid = [
        l.get_transform().transform_path(l.get_path())
        for l in ax.lines
        if l is not ignore
        and l.get_visible()
        and l.get_gid() != "layout-grid"
        and l.get_linestyle() != "None"
    ]
    pad = max(1, int(0.15 * scene.scale))
    integral = np.pad(blocked, ((1, 0), (1, 0))).astype("int32").cumsum(0).cumsum(1)

    def clear(path):
        if not path:
            return False
        for a, b in zip(path, path[1:]):
            x, y = np.linspace(a, b, int(hypot(b[0] - a[0], b[1] - a[1])) + 2).astype(int).T
            l, r = x - pad, x + pad + 1
            s, t = y - pad, y + pad + 1
            if l.min() < 0 or s.min() < 0 or r.max() > w or t.max() > h:
                return False
            if (integral[t, r] + integral[s, l] - integral[t, l] - integral[s, r]).any():
                return False
        return not any(c.intersects_path(Path(path), filled=False) for c in solid)

    return clear


def _routes(p, w, h, scene, others, gap, report, clear, start):
    from matplotlib.transforms import Bbox
    from math import sin, cos, pi

    scale = scene.scale
    for radius in (5, 6.5, 8, 10, 13, 17, 22):
        for a in range(0, 360, 15):
            dx, dy = cos(a * pi / 180), sin(a * pi / 180)
            # Measure to the nearest box edge, not its centre.
            dist = radius * scale + min(w / (2 * max(abs(dx), 1e-9)), h / (2 * max(abs(dy), 1e-9)))
            x, y = p[0] + dist * dx, p[1] + dist * dy
            box = Bbox.from_bounds(x - w / 2, y - h / 2, w, h)
            blocked = _clearance(scene, box, gap)
            if blocked:
                report.update(blocked)
                continue
            tx = min(max(p[0], box.x0), box.x1)
            ty = min(max(p[1], box.y0), box.y1)
            vertices = [(p, (p[0] + dx * radius * scale, p[1] + dy * radius * scale))]
            if tx != p[0] and ty != p[1]:
                vertices.extend([(p, (x, p[1]), (x, ty)), (p, (p[0], y), (tx, y))])
            for raw in vertices:
                path = _trim(raw, start * scale, max(1.0, 1.5 * gap + 0.4) * scale)
                if (
                    not clear(path)
                    or _distance(path[-1], box) < (gap + 0.3) * scale
                    or sum(hypot(b[0] - c[0], b[1] - c[1]) for b, c in zip(path, path[1:]))
                    < 2.4 * scale
                ):
                    report.update(["leader-collision"])
                    continue
                length = sum(hypot(b[0] - c[0], b[1] - c[1]) for b, c in zip(raw, raw[1:])) / scale
                # Prefer short, straight routes that do not run toward another reading.
                if any(
                    hypot(o[0] - path[0][0], o[1] - path[0][1]) <= (start + gap) * scale
                    for o in others
                ):
                    report.update(["ambiguous"])
                    continue
                yield (length + 2 * (len(path) - 2) + 0.4 * abs(dx), box, path)


def _incompatible(opt, other, gap):
    from matplotlib.path import Path

    _, a, p = opt
    _, b, q = other
    return (
        a.padded(gap).fully_overlaps(b)
        or (p and Path(p).intersects_bbox(b.padded(gap), filled=False))
        or (q and Path(q).intersects_bbox(a.padded(gap), filled=False))
        or (p and q and Path(p).intersects_path(Path(q), filled=False))
    )


def _joint(choices, gap_px):
    # Keep different required readings together. No partial drawing on budget exhaustion.
    order = sorted(range(len(choices)), key=lambda j: len(choices[j]))
    placed = {}
    budget = 5000

    def search(step):
        nonlocal budget
        if step == len(order):
            return True
        j = order[step]
        for option in choices[j]:
            budget -= 1
            if budget < 0:
                return False
            _, box, path = option
            if any(_incompatible(option, b, gap_px) for b in placed.values()):
                continue
            placed[j] = option
            if search(step + 1):
                return True
            del placed[j]
        return False

    return ([placed[i] for i in range(len(choices))] if search(0) else None), budget < 0


def place_readings(ax, readings, *, fontsize=9, gap_mm=0.4, leaders="auto"):
    """Place all checked dimensions in the current panel or return a reflow request."""
    from collections import Counter
    from dataclasses import asdict
    from matplotlib.text import Text

    if not readings or any(not isfinite(x) or x <= 0 for x in (fontsize, gap_mm)):
        raise ValueError("Specify readings, print size and clearance.")
    fig = ax.figure
    fig.canvas.draw()
    scene = Obstacles(ax)
    rr = fig.canvas.get_renderer()
    points = [_point(ax, r) for r in readings]
    labels = [f"{_number(r.value,r.digits)} {r.unit}" for r in readings]
    if len(set(points)) != len(points):
        return dict(status="reflow", reason="coincident", items=[])
    radii = []
    for r in readings:
        artist = next(l for l in ax.lines if l.get_gid() == r.series)
        width = (
            artist.get_linewidth()
            if artist.get_marker() == "None"
            else artist.get_markersize() + artist.get_markeredgewidth()
        )
        radii.append(width * 25.4 / 144)
    for i, a in enumerate(readings):
        for j, b in enumerate(readings[:i]):
            if (
                hypot(points[i][0] - points[j][0], points[i][1] - points[j][1])
                < (radii[i] + radii[j]) * scene.scale
            ):
                return dict(status="reflow", reason="markers-overlap", items=[])
            if a.component == b.component and a.unit == b.unit:
                d = min(a.digits, b.digits)
                if a.value != b.value and _number(a.value, d) == _number(b.value, d):
                    return dict(status="reflow", reason="precision", items=[])
    if leaders not in ("never", "auto", "required"):
        raise ValueError("Use never, auto or required for leaders.")
    rivals = [_competitors(ax, points, p) for p in points]
    totals = []
    candidates = []
    style = dict(fontsize=fontsize, ha="center", va="center", color="#182e3b")
    for j, (point, label) in enumerate(zip(points, labels)):
        t = Text(0, 0, label, **style)
        t.set_figure(fig)
        b = t.get_window_extent(rr)
        report = Counter()
        options = list(_options(point, b.width, b.height, scene, rivals[j], gap_mm, report))
        totals.append(dict(series=readings[j].series, valid=len(options), blocked=dict(report)))
        candidates.append(options)
    best, exhausted = _joint(candidates, scene.scale * gap_mm)
    if leaders == "required" or (not best and leaders == "auto"):
        clear = _ink_check(ax, scene)
        for j, (point, label) in enumerate(zip(points, labels)):
            t = Text(0, 0, label, **style)
            t.set_figure(fig)
            b = t.get_window_extent(rr)
            report = Counter()
            line = next(l for l in ax.lines if l.get_gid() == readings[j].series)
            start = max(
                1.2, line.get_markersize() * 25.4 / 144 + 0.38 if line.get_marker() != "None" else 0
            )
            options = sorted(
                _routes(point, b.width, b.height, scene, rivals[j], gap_mm, report, clear, start),
                key=lambda opt: opt[0],
            )
            totals[j].update(
                straight=sum(len(o[2]) == 2 for o in options),
                elbow=sum(len(o[2]) == 3 for o in options),
                route_blocks=dict(report),
            )
            if leaders == "required":
                candidates[j] = []
            candidates[j].extend(options)
        best, exhausted = _joint(candidates, scene.scale * gap_mm)
    if not best:
        return dict(
            status="reflow", reason="budget" if exhausted else "clearance", search=totals, items=[]
        )
    new = []
    items = []
    labels_drawn = []
    try:
        for j, (cost, box, path) in enumerate(best):
            r = readings[j]
            pos = ax.transData.inverted().transform((box.p0 + box.p1) / 2)
            gid = f"value-{r.series}-{r.index}-{r.component}"
            if any(o.get_gid() == gid for o in ax.texts):
                raise ValueError("This reading is already placed.")
            text = ax.text(*pos, labels[j], gid=gid, zorder=9, **style)
            new.append(text)
            labels_drawn.append(text)
            vertices = []
            if path:
                from matplotlib.lines import Line2D

                vertices = ax.transData.inverted().transform(path).tolist()
                leader = Line2D(
                    *zip(*vertices),
                    gid="leader-" + gid,
                    zorder=8,
                    lw=0.55,
                    color="#395263",
                    solid_capstyle="round",
                )
                ax.add_artist(leader)
                new.append(leader)
            items.append(
                dict(
                    **asdict(r),
                    gid=gid,
                    label=labels[j],
                    leader=vertices,
                    start_mm=round(
                        hypot(points[j][0] - path[0][0], points[j][1] - path[0][1]) / scene.scale, 4
                    )
                    if path
                    else None,
                    center=list(map(float, pos)),
                    distance_mm=round(_distance(points[j], box) / scene.scale, 3),
                )
            )
        fig.canvas.draw()
        for r, point, text in zip(readings, points, labels_drawn):
            if _point(ax, r) != point or Obstacles(ax, ignore=(text,)).conflicts(
                text.get_window_extent(fig.canvas.get_renderer()), gap_mm, inside=True
            ):
                for obj in new:
                    obj.remove()
                return dict(status="reflow", reason="redraw", search=totals, items=[])
        return dict(status="placed", search=totals, items=items)
    except Exception:
        for obj in new:
            obj.remove()
        raise


def verify_readings(ax, report, *, gap_mm=0.4):
    """Check source identities and the rendered route again after composition."""
    import numpy as np

    if report.get("status") != "placed" or not report.get("items"):
        raise ValueError("Reflow unresolved readings before export.")
    ax.figure.canvas.draw()
    rr = ax.figure.canvas.get_renderer()
    for item in report["items"]:
        r = Reading(**{k: item[k] for k in Reading.__annotations__})
        point = _point(ax, r)
        tags = [t for t in ax.texts if t.get_gid() == item["gid"] and t.get_visible()]
        if len(tags) != 1 or tags[0].get_text() != f"{_number(r.value,r.digits)} {r.unit}":
            raise ValueError("Missing or edited reading.")
        text = tags[0]
        box = text.get_window_extent(rr)
        scene = Obstacles(ax, ignore=(text,))
        if not np.allclose(text.get_position(), item["center"], rtol=0, atol=1e-10) or _clearance(
            scene, box, gap_mm
        ):
            raise ValueError("Moved or obstructed reading.")
        lines = [l for l in ax.lines if l.get_gid() == "leader-" + item["gid"] and l.get_visible()]
        if len(lines) != int(bool(item["leader"])):
            raise ValueError("Unexpected or missing leader.")
        if lines:
            curve = lines[0]
            if (
                not np.array_equal(curve.get_xydata(), item["leader"])
                or curve.get_transform() != ax.transData
            ):
                raise ValueError("Leader vertices changed.")
            path = curve.get_transform().transform(curve.get_xydata())
            other = Obstacles(ax, ignore=(text, curve))
            if (
                not _ink_check(ax, other, ignore=curve)(path.tolist())
                or _distance(path[-1], box) > 1.5 * scene.scale
                or abs(hypot(*(np.asarray(point) - path[0])) / scene.scale - item["start_mm"])
                > 0.12
            ):
                raise ValueError("The leader no longer reaches the correct reading cleanly.")
        elif abs(_distance(point, box) / scene.scale - item["distance_mm"]) > 0.2:
            raise ValueError("Reading spacing changed. Reflow the panel.")
    return len(report["items"])
