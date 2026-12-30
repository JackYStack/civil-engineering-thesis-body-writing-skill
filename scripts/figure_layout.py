"""Compare legend placements at print size and retain the reasons for each decision."""

import math


def _dims(ax, box):
    """Offset from upper left, then size. Positive y is down in the exported record."""
    a = ax.bbox
    mm = ax.figure.dpi / 25.4
    values = [box.x0 - a.x0, a.y1 - box.y1, box.width, box.height]
    return {
        "mm": [round(float(v / mm), 3) for v in values],
        "relative": [round(float(v / n), 5) for v, n in zip(values, (a.width, a.height) * 2)],
    }


def visible_texts(fig):
    from matplotlib.text import Text

    hidden = set()
    for ax in fig.axes:
        if not ax.get_visible():
            hidden.update(ax.findobj(Text))
        for axis in (ax.xaxis, ax.yaxis):
            lo, hi = sorted(axis.get_view_interval())
            for tick in axis.get_major_ticks() + axis.get_minor_ticks():
                if not ax.axison or not axis.get_visible() or not lo <= tick.get_loc() <= hi:
                    hidden.update((tick.label1, tick.label2))
    for item in fig.findobj(Text):
        if item not in hidden and item.get_visible() and item.get_text().strip():
            yield item


class Obstacles:
    """Snapshot a drawn panel. Preserve space around text, insets and complete legend keys."""

    def __init__(self, ax, *, ignore=()):
        from matplotlib.backends.backend_agg import RendererAgg
        from matplotlib.text import Text
        import numpy as np

        fig = ax.figure
        self.page = fig.bbox.frozen()
        self.panel = ax.bbox.frozen()
        self.scale = fig.dpi / 25.4
        self.items = []
        r = fig.canvas.get_renderer()
        w, h = (int(v) for v in fig.bbox.size)
        ink = RendererAgg(w, h, fig.dpi)
        skip = set(ignore)
        for artist in ignore:
            skip.update(artist.findobj(Text))

        def rect(name, box):
            if box.width > 0 and box.height > 0 and all(map(math.isfinite, box.extents)):
                self.items.append((name, box.frozen(), None))

        def stroke(name, item):
            if item is None or not item.get_visible() or item in skip:
                return
            ink.clear()
            item.draw(ink)
            mask = np.asarray(ink.buffer_rgba())[::-1, :, 3] > 0
            ys, xs = np.flatnonzero(mask.any(1)), np.flatnonzero(mask.any(0))
            if len(xs):
                from matplotlib.transforms import Bbox

                x, y, u, v = map(int, (xs[0], ys[0], xs[-1] + 1, ys[-1] + 1))
                self.items.append((name, Bbox.from_extents(x, y, u, v), mask[y:v, x:u].copy()))

        for pane in [*fig.axes, *ax.child_axes]:
            if not pane.get_visible():
                continue
            if pane is not ax and not np.allclose(pane.bbox.extents, self.panel.extents):
                rect("adjacent-axes", pane.bbox)
            leg = pane.get_legend()
            if leg and leg not in skip and leg.get_visible():
                rect("other-legend", leg.get_window_extent(r))
            for i, obj in enumerate(
                [*pane.lines, *pane.collections, *pane.patches, *pane.images, *pane.artists]
            ):
                if obj in skip or not obj.get_visible() or obj.get_gid() == "layout-grid":
                    continue
                name = obj.get_gid() or obj.get_label() or ""
                if not isinstance(name, str) or not name or name.startswith("_"):
                    name = f"{type(obj).__name__}-{i}"
                if name == "zoom-box":
                    rect(name, obj.get_window_extent(r))
                else:
                    stroke(name, obj)
        for leg in fig.legends:
            if leg not in skip and leg.get_visible():
                rect("figure-legend", leg.get_window_extent(r))
        for text in visible_texts(fig):
            if text in skip:
                continue
            name = text.get_gid() or "text:" + text.get_text()
            rect(name, Text.get_window_extent(text, r))
            stroke("leader:" + name, getattr(text, "arrow_patch", None))
            stroke("box:" + name, text.get_bbox_patch())

    def conflicts(self, box, gap_mm=0, *, inside=False):
        a = self.panel
        b = box.padded(self.scale * gap_mm)
        hits = []
        if not self.page.contains(*box.p0) or not self.page.contains(*box.p1):
            hits.append("canvas")
        if (inside or box.fully_overlaps(a)) and not (a.contains(*box.p0) and a.contains(*box.p1)):
            hits.append("panel-boundary")
        x, y, r, t = math.floor(b.x0), math.floor(b.y0), math.ceil(b.x1), math.ceil(b.y1)
        for name, area, mask in self.items:
            if not b.fully_overlaps(area):
                continue
            if (
                mask is None
                or mask[
                    max(0, y - int(area.y0)) : t - int(area.y0),
                    max(0, x - int(area.x0)) : r - int(area.x0),
                ].any()
            ):
                hits.append(name)
        return list(dict.fromkeys(hits))


def legend_conflicts(ax, gap_mm=0):
    legend = ax.get_legend()
    if legend is None or not legend.get_visible():
        return []
    scene = Obstacles(ax, ignore=(legend,))
    return scene.conflicts(legend.get_window_extent(ax.figure.canvas.get_renderer()), gap_mm)


def place_limit_text(ax, note, line, *, reserved, gap_mm=0.6):
    """Try the two sides of an axis-aligned limit. Preserve text and distance to the line.

    The caller must specify the existing text, its actual reference line and a measured
    new legend rectangle in axes coordinates (top-left origin). No value is inferred.
    """
    from matplotlib.text import Annotation
    from matplotlib.transforms import Bbox
    import numpy as np

    if (
        line not in ax.lines
        or note not in ax.texts
        or isinstance(note, Annotation)
        or note.get_rotation() != 0
        or note.get_bbox_patch() is not None
        or not note.get_visible()
        or not line.get_visible()
    ):
        raise ValueError("Supply a visible reference line and its plain, unrotated label.")
    if not math.isfinite(gap_mm) or gap_mm < 0:
        raise ValueError("Use a finite, non-negative clearance.")
    fig = ax.figure
    fig.canvas.draw()
    a = ax.bbox
    x, y, w, h = reserved
    if not (0 <= x < x + w <= 1 and 0 <= y < y + h <= 1):
        raise ValueError("Use the measured rectangle of an interior legend.")
    rect = Bbox.from_bounds(
        a.x0 + x * a.width, a.y1 - (y + h) * a.height, w * a.width, h * a.height
    )
    scene = Obstacles(ax, ignore=tuple(t for t in (note, ax.get_legend()) if t is not None))
    rr = fig.canvas.get_renderer()
    raw = note.get_position()
    b = note.get_window_extent(rr)
    path = line.get_transform().transform(line.get_xydata())
    if not np.isfinite(path).all():
        raise ValueError("Check reference coordinates.")
    fixed = np.flatnonzero(np.ptp(path, axis=0) < 1e-7)
    if len(fixed) != 1:
        raise ValueError("Supply one vertical or horizontal reference.")
    dim = int(fixed[0])
    axis = path[0, dim]
    shift = 2 * axis - b.p0[dim] - b.p1[dim]
    tr = note.get_transform()
    p = tr.transform(note.get_unitless_position())
    p[dim] += shift
    other = tuple(float(k) for k in tr.inverted().transform(p))
    candidates = []
    keep = None
    try:
        for which, coords in (("original", raw), ("opposite", other)):
            note.set_position(coords)
            box = note.get_window_extent(rr)
            blocked = scene.conflicts(box, gap_mm, inside=True)
            if box.padded(scene.scale * gap_mm).fully_overlaps(rect):
                blocked.append("reserved-legend")
            candidates.append(dict(side=which, blocked_by=blocked, **_dims(ax, box)))
            if not blocked and keep is None:
                keep = (which, coords)
    finally:
        note.set_position(raw if keep is None else keep[1])
    return {
        "label": note.get_text(),
        "reference": line.get_gid() or line.get_label(),
        "candidates": candidates,
        "chosen": keep[0] if keep is not None else None,
    }


def _shape(ax, columns, style):
    from matplotlib.legend import Legend

    handles, labels = ax.get_legend_handles_labels()
    if not labels or not 1 <= columns <= len(labels):
        raise ValueError("Supply visible, named series and a valid column count.")
    trial = Legend(
        ax,
        handles,
        labels,
        loc="lower left",
        bbox_to_anchor=(0, 0),
        ncol=columns,
        borderaxespad=0,
        **style,
    )
    return trial.get_window_extent(ax.figure.canvas.get_renderer())


def curve_frame(ax):
    """Close a rectangular curve panel without mirroring ticks or changing data limits."""
    if ax.name != "rectilinear" or not ax.axison:
        raise ValueError("Use a visible rectangular curve panel.")
    ax.set_frame_on(True)
    for side in ("left", "bottom", "right", "top"):
        ax.spines[side].set_visible(True)


def _score(choice):
    # Only unblocked candidates are ranked. A default never overrides evidence.
    return (choice.get("preferred", False), choice["clearance_mm"], choice["corner"],
            -choice["mm"][2] * choice["mm"][3])


def compare_legends(ax, *, gap_mm=0.6, edge_mm=1.0, columns=None, prefer="lower right", **style):
    """Measure options without touching the existing legend. Log failures too."""
    from matplotlib.transforms import Bbox

    if not (math.isfinite(gap_mm) and 0 <= gap_mm <= edge_mm and math.isfinite(edge_mm)):
        raise ValueError("Require finite 0 <= gap_mm <= edge_mm.")
    fig = ax.figure
    fig.canvas.draw()
    previous = ax.get_legend()
    scene = Obstacles(ax, ignore=(previous,) if previous else ())
    a = scene.panel
    scale = scene.scale
    _, labels = ax.get_legend_handles_labels()
    if not labels:
        raise ValueError("Label the series before comparing legends.")
    options, scans = [], []
    for n in columns if columns is not None else range(1, min(3, len(labels)) + 1):
        size = _shape(ax, n, style)
        w, h = size.width, size.height
        margin = edge_mm * scale
        dx, dy = a.width - w - 2 * margin, a.height - h - 2 * margin

        def measure(loc, fx, fy):
            box = Bbox.from_bounds(a.x0 + margin + fx * dx, a.y0 + margin + fy * dy, w, h)
            blocked = scene.conflicts(box, gap_mm, inside=True)
            if min(dx, dy) < 0:
                blocked.insert(0, "insufficient-space")
            safe = None
            if not blocked:
                safe = gap_mm
                for extra in (0.25, 0.5, 1, 1.5):
                    if scene.conflicts(box, gap_mm + extra, inside=True):
                        break
                    safe = gap_mm + extra
            return dict(
                key=f"{loc}/{n}",
                position=loc,
                preferred=loc == prefer,
                columns=n,
                corner=fx in (0, 1) and fy in (0, 1),
                blocked_by=blocked,
                clearance_mm=safe,
                **_dims(ax, box),
            )

        regular = [
            measure(*anchor)
            for anchor in [
                ("upper left", 0, 1),
                ("upper right", 1, 1),
                ("lower left", 0, 0),
                ("lower right", 1, 0),
                ("upper center", 0.5, 1),
                ("lower center", 0.5, 0),
                ("center left", 0, 0.5),
                ("center right", 1, 0.5),
            ]
        ]
        options.extend(regular)
        if min(dx, dy) < 0 or any(not t["blocked_by"] for t in regular):
            continue
        # A gap between anchors is usable too. Keep one representative per edge.
        for side, span in (("left", dy), ("right", dy), ("top", dx), ("bottom", dx)):
            count = max(1, math.ceil(span / (0.5 * scale)))
            free = []
            failed = {}
            tested = 0
            for i in range(1, count):
                if 2 * i == count:
                    continue
                t = i / count
                fx, fy = {"left": (0, t), "right": (1, t), "top": (t, 1), "bottom": (t, 0)}[side]
                item = measure(f"{side}@{i}-{count}", fx, fy)
                tested += 1
                if item["blocked_by"]:
                    for cause in item["blocked_by"]:
                        failed[cause] = failed.get(cause, 0) + 1
                else:
                    free.append(item)
            if free:
                options.append(max(free, key=_score))
            scans.append(
                dict(columns=n, edge=side, examined=tested, feasible=len(free), obstructions=failed)
            )
    good = [v for v in options if not v["blocked_by"]]
    return dict(
        panel_mm=[round(float(v / scale), 3) for v in a.size],
        gap_mm=gap_mm,
        edge_mm=edge_mm,
        labels=labels,
        preferred=prefer,
        candidates=options,
        edge_scan=scans,
        feasible=[v["key"] for v in good],
        proposed=max(good, key=_score)["key"] if good else None,
    )


def common_legend(plans):
    """Compare the weakest panel first. Shared geometry never implies a shared legend."""
    common = set.intersection(*(set(p["feasible"]) for p in plans))
    if not common:
        return None

    def score(key):
        matches = [v for p in plans for v in p["candidates"] if v["key"] == key]
        return min(_score(v) for v in matches)

    return max(sorted(common), key=score)


def apply_legend(ax, plan, key, **style):
    """Commit a feasible option and remeasure the rendered result. Restore on failure."""
    if key not in plan["feasible"]:
        raise ValueError("Select a measured feasible position or change the layout.")
    fig = ax.figure
    old = ax.get_legend()
    item = next(v for v in plan["candidates"] if v["key"] == key)
    x, y, w, h = item["relative"]
    try:
        leg = ax.legend(
            ncol=item["columns"],
            loc="lower left",
            bbox_to_anchor=(x, 1 - y - h),
            borderaxespad=0,
            **style,
        )
        leg.set_in_layout(False)
        fig.canvas.draw()
        actual = _dims(ax, leg.get_window_extent(fig.canvas.get_renderer()))
        changed = ax.get_legend_handles_labels()[1] != plan["labels"] or any(
            abs(a - b) > 0.08 for a, b in zip(actual["mm"], item["mm"])
        )
        if changed or legend_conflicts(ax, plan["gap_mm"]):
            raise ValueError("Legend geometry or content changed. Measure the panel again.")
        return dict(key=key, columns=item["columns"], **actual)
    except Exception:
        ax.legend_ = old
        raise
