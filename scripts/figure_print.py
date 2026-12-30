"""Measure marker edges against axis strokes and clipping boundaries before labelling."""
from math import isfinite
from figure_composition import _curve


def _marker_radii(artist):
    import numpy as np
    from matplotlib.markers import MarkerStyle

    shape = MarkerStyle(artist.get_marker())
    x, y, u, v = shape.get_path().get_extents(shape.get_transform()).extents
    return (np.array([-x, u, -y, v]) * artist.get_markersize()
            + artist.get_markeredgewidth() / 2) * (25.4 / 72)


def marker_candidates(ax, artist, gap_mm=0.4):
    """Return a mask for repeatable line keys, never for measured events or point clouds."""
    import numpy as np

    if (artist.axes is not ax or ax.name != "rectilinear" or artist.get_marker() == "None"
            or not isfinite(gap_mm) or gap_mm < 0):
        raise ValueError("Use a marked series and a non-negative print gap.")
    sides = ("left", "right", "bottom", "top")
    xy = artist.get_transform().transform(artist.get_xydata())
    x, y, u, v = ax.bbox.extents
    d = np.column_stack((xy[:, 0]-x, u-xy[:, 0], xy[:, 1]-y, v-xy[:, 1])) * (25.4 / ax.figure.dpi)
    edges = [ax.spines[s].get_linewidth() * 25.4 / 144 if ax.spines[s].get_visible() else 0
             for s in sides]
    return np.all(d - _marker_radii(artist) - edges >= gap_mm, axis=1)


def marker_edges(ax, series, *, gap_mm=0.4, locked=("left", "right", "bottom", "top")):
    """Check all markers of named Line2D series. Only open unlocked margins.

    Run before setting ticks, selecting a legend or placing annotations. Return
    a reflow request without mutation for clipped data or a locked conflict.
    """
    import numpy as np
    sides = ("left", "right", "bottom", "top")
    if set(locked) - set(sides) or not series or not isfinite(gap_mm) or gap_mm < 0:
        raise ValueError("Supply series, locked sides and a non-negative print gap.")
    for axis in (ax.xaxis, ax.yaxis):
        if axis.get_scale() != "linear" or axis.get_inverted():
            raise ValueError("Use non-inverted linear axes.")
    fig = ax.figure
    fig.canvas.draw()
    mm = 25.4 / 72
    ref = np.asarray([*ax.get_xlim(), *ax.get_ylim()], float)
    units = np.array([ax.bbox.width, ax.bbox.height]) * 25.4 / fig.dpi
    strokes = []
    for side in sides:
        spine = ax.spines[side]
        if spine.get_position() != ("outward", 0):
            raise ValueError("Measure nonstandard spines separately.")
        strokes.append(spine.get_linewidth() * mm / 2 if spine.get_visible() else 0)
    records = []
    for name in series:
        artist = _curve(ax, name)
        if (
            artist.get_markevery() is not None
            or artist.get_marker() == "None"
            or artist.get_markersize() <= 0
        ):
            raise ValueError("Use series with explicit markers at each finite sample.")
        radii = _marker_radii(artist)
        xy = artist.get_xydata()
        valid = xy[np.isfinite(xy).all(1)]
        if not len(valid):
            raise ValueError("No finite marker positions.")
        bounds = np.asarray(
            [valid[:, 0].min(), valid[:, 0].max(), valid[:, 1].min(), valid[:, 1].max()]
        )
        if np.any(bounds[::2] < ref[::2]) or np.any(bounds[1::2] > ref[1::2]):
            return dict(status="reflow", reason="outside-domain", series=name)
        records.append((name, bounds, radii))
    sign = np.array([1, -1, 1, -1])

    def distances(window):
        px = np.repeat(units / (window[1::2] - window[::2]), 2)
        return np.array(
            [(bounds - window) * sign * px - radii - strokes for _, bounds, radii in records]
        )

    def summary(d):
        return {
            s: dict(series=records[int(d[:, j].argmin())][0], gap_mm=round(float(d[:, j].min()), 4))
            for j, s in enumerate(sides)
        }

    window = ref.copy()
    start = distances(window)
    record = dict(before=summary(start), original=ref.tolist(), gap_mm=gap_mm)
    for _ in range(10):
        d = distances(window)
        short = gap_mm - d.min(0)
        if max(short) <= 1e-6:
            if np.any(ref != window):
                if ax.get_aspect() != "auto" or any(
                    len(group.get_siblings(ax)) > 1
                    for group in (ax.get_shared_x_axes(), ax.get_shared_y_axes())
                ):
                    return dict(**record, status="reflow", reason="coupled-scales")
                ax.set(xlim=window[:2], ylim=window[2:])
                fig.canvas.draw()
            return dict(
                **record,
                status="clear" if np.array_equal(window, ref) else "padded",
                after=summary(d),
                domain=window.tolist()
            )
        obstructed = [s for j, s in enumerate(sides) if short[j] > 1e-6 and s in locked]
        if obstructed:
            return dict(**record, status="reflow", reason="locked", blocked=obstructed)
        # Padding expands the denominator too. Iterate both sides without shifting samples.
        per_mm = np.repeat((window[1::2] - window[::2]) / units, 2)
        window -= np.where(short > 1e-6, short + 0.08, 0) * sign * per_mm
    return dict(**record, status="reflow", reason="insufficient-panel")


def arrange_lines(
    ax, series, units, *, readings=(), zero=(), unlock=(), fontsize=9, legend_style=None
):
    """Lay out one fresh full-range linear line chart at its intended print size.

    Returns a receipt. A reflow requires a new panel so old artists cannot
    accumulate during width changes. For linked views use the component checks.
    """
    from figure_annotations import place_readings, verify_readings
    from figure_composition import linear_ticks, check_line_keys
    from figure_layout import compare_legends, apply_legend, curve_frame
    from figure_quality import geometry

    sides = ("left", "right", "bottom", "top")
    if (
        not series
        or len(set(series)) != len(series)
        or len(units) != 2
        or set(zero) - {"x", "y"}
        or set(unlock) - set(sides)
        or ax.get_legend() is not None
    ):
        raise ValueError("Use a fresh panel, distinct series, two units and valid axes or sides.")
    curve_frame(ax)
    report = dict(status="reflow", ticks=[], attempts=[])
    marked = [name for name in series if _curve(ax, name).get_marker() != "None"]
    if marked:
        edges = marker_edges(ax, marked, locked=set(sides) - set(unlock))
        report["markers"] = edges
        if edges["status"] == "reflow":
            return dict(**report, reason="markers")
    for axis, unit in zip("xy", units):
        tick = linear_ticks(ax, axis, unit, series, zero=axis in zero)
        report["ticks"].append(tick)
        if tick["status"] != "placed":
            return dict(**report, reason="ticks")
    style = dict(legend_style or {})
    style.setdefault("fontsize", fontsize)
    keys = [None]
    if len(series) > 1:
        plan = compare_legends(ax, **style)
        report["legend"] = plan
        if not plan["proposed"]:
            return dict(**report, reason="legend")
        keys = list(dict.fromkeys([plan["proposed"], *plan["feasible"]]))
    for key in keys:
        if key:
            apply_legend(ax, plan, key, **style)
            report["keys"] = check_line_keys(ax, series)
        attempt = dict(legend=key)
        report["attempts"].append(attempt)
        if readings:
            labels = place_readings(ax, readings, fontsize=fontsize)
            attempt["labels"] = labels
            if labels["status"] != "placed":
                if labels["reason"] not in ("budget", "clearance", "redraw"):
                    break
                continue
            verify_readings(ax, labels)
        report["issues"] = geometry(ax.figure)
        if report["issues"]:
            return dict(**report, reason="geometry")
        report.update(status="placed", chosen=key)
        return report
    return dict(**report, reason="readings")
