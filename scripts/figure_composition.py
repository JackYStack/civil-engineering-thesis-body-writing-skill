"""Check linear scales, local details and multi-panel print layouts at final size."""
from math import ceil, floor, log10, isfinite
from dataclasses import dataclass


def _axis(ax, which, unit):
    if which not in ("x", "y"):
        raise ValueError("Choose x or y.")
    axis = getattr(ax, which + "axis")
    if axis.get_scale() != "linear" or axis.get_inverted():
        raise ValueError("Use a non-inverted linear axis or review its scale separately.")
    label = axis.get_label_text().strip()
    if not unit.strip() or not any(
        label.endswith(u)
        for u in ("/ " + unit, "(" + unit + ")", "（" + unit + "）", "[" + unit + "]")
    ):
        raise ValueError("Verify axis title and unit before computing ticks.")
    return axis


def _curve(ax, name):
    lines = [l for l in ax.lines if l.get_gid() == name and l.get_visible()]
    if not name or len(lines) != 1 or lines[0].get_transform() != ax.transData:
        raise ValueError("Identify one visible data curve per series.")
    return lines[0]


def _number(value, digits):
    s = f"{value:.{digits}f}"
    return s[1:] if s.startswith("-") and float(s) == 0 else s


def _format(values, step):
    digits = max(0, -floor(log10(step)))
    if abs(step * 10**digits - round(step * 10**digits)) > 1e-7:
        digits += 1
    return ["0" if v == 0 else _number(v, digits).replace("-", "−") for v in values]


def linear_ticks(ax, which, unit, series, *, zero=False, detail=False, gap_mm=1.4):
    """Use measured type to choose ticks inside fixed limits. Call before adding grids."""
    import numpy as np

    axis = _axis(ax, which, unit)
    lo, hi = map(float, axis.get_view_interval())
    span = hi - lo
    if not series or not 0 < span < float("inf") or not isfinite(gap_mm) or gap_mm <= 0:
        raise ValueError("Check data, domain and requested tick clearance.")
    if zero and not lo <= 0 <= hi:
        raise ValueError("This comparison needs its zero baseline.")
    for name in series:
        data = _curve(ax, name).get_xydata()
        xs = data[np.isfinite(data).all(1), "xy".index(which)]
        if not xs.size or (not detail and (min(xs) < lo or max(xs) > hi)):
            raise ValueError("Check clipped data or declare and verify the detail view.")
    fig = ax.figure
    fig.canvas.draw()
    unit_px = fig.dpi / 25.4
    renderer = fig.canvas.get_renderer()
    horizontal = which == "x"
    length = float(ax.bbox.width if horizontal else ax.bbox.height) / unit_px
    tick = axis.get_major_ticks(1)[0].label1
    if tick.get_rotation() or not tick.get_visible():
        raise ValueError("Use visible unrotated tick labels.")
    font = tick.get_fontproperties()
    # Allow more x labels when numerals are short. A visible gap is mandatory.
    target = max(3, min(9, round(length / (9 if horizontal else 11)) + 1))
    candidates = []
    for exp in range(floor(log10(span)) - 2, floor(log10(span)) + 1):
        for mult in (1, 2, 2.5, 5):
            step = mult * 10.0**exp
            start, end = ceil(lo / step - 1e-9), floor(hi / step + 1e-9)
            if not 2 <= end - start + 1 <= 14:
                continue
            ticks = [float(j * step) for j in range(start, end + 1)]
            labels = _format(ticks, step)
            ticks = [float(s.replace("−", "-")) for s in labels]
            sizes = [
                renderer.get_text_width_height_descent(s, font, False)[0 if horizontal else 1]
                / unit_px
                for s in labels
            ]
            if not horizontal:
                sizes = [max(float(h), font.get_size_in_points() * 25.4 / 72) for h in sizes]
            gap = length * step / span - max((a + b) / 2 for a, b in zip(sizes, sizes[1:]))
            reason = "crowded" if gap < gap_mm or len(set(labels)) != len(labels) else None
            uncovered = (ticks[0] - lo + hi - ticks[-1]) / span
            score = abs(len(ticks) - target) + uncovered * 2 + (0.45 if mult == 2.5 else 0)
            candidates.append(
                dict(
                    ticks=ticks,
                    labels=labels,
                    step=step,
                    gap_mm=round(float(gap), 3),
                    rejected=reason,
                    score=round(score, 3),
                )
            )
    valid = sorted((p for p in candidates if not p["rejected"]), key=lambda p: p["score"])
    old = axis.get_major_locator(), axis.get_major_formatter()
    from figure_layout import visible_texts

    for selected in valid:
        axis.set_ticks(selected["ticks"], labels=selected["labels"])
        # Matplotlib may expand limits on set_ticks, including floating-point roundoff.
        getattr(ax, "set_" + which + "lim")(lo, hi)
        fig.canvas.draw()
        rr = fig.canvas.get_renderer()
        own = set(axis.get_ticklabels())
        boxes = [t.get_window_extent(rr) for t in visible_texts(fig) if t not in own]
        ticks = [t.get_window_extent(rr) for t in own]
        if any(not (fig.bbox.contains(*b.p0) and fig.bbox.contains(*b.p1)) for b in ticks):
            selected["rejected"] = "edge"
        elif any(b.padded(0.12 * unit_px).fully_overlaps(o) for b in ticks for o in boxes):
            selected["rejected"] = "other-label"
        else:
            return dict(
                status="placed",
                axis=which,
                unit=unit,
                domain=[lo, hi],
                detail=detail,
                length_mm=round(length, 3),
                chosen=selected,
                candidates=candidates,
            )
    axis.set_major_locator(old[0])
    axis.set_major_formatter(old[1])
    fig.canvas.draw()
    return dict(status="reflow", candidates=candidates)


def compare_scales(axes, which, unit, *, tolerance_mm=0.1):
    """For a physical side-by-side comparison, demand matching meaning and scale."""
    if len(axes) < 2 or not isfinite(tolerance_mm) or tolerance_mm < 0:
        raise ValueError("Check the comparison set and print tolerance.")
    for j, ax in enumerate(axes):
        axis = _axis(ax, which, unit)
        ax.figure.canvas.draw()
        size = ax.bbox.size["xy".index(which)] * 25.4 / ax.figure.dpi
        now = (
            axis.get_label_text(),
            tuple(axis.get_view_interval()),
            tuple(axis.get_majorticklocs()),
            tuple(t.get_text() for t in axis.get_ticklabels()),
        )
        if j and (now != ref or abs(size - extent) > tolerance_mm):
            raise ValueError("Unequal axis variable, scale, ticks or printed length.")
        if j == 0:
            ref, extent = now, size
    return round(float(extent / (ref[1][1] - ref[1][0])), 6)


def _on_curve(ax, name, point):
    """Check an observed or interpolated location against connected finite segments."""
    import numpy as np

    lines = [l for l in ax.lines if l.get_gid() == name and l.get_visible()]
    if not name or len(lines) != 1:
        raise ValueError("Identify a unique anchor curve or reference line.")
    line = lines[0]
    q = ax.transData.transform(point)
    xy = line.get_transform().transform(line.get_xydata())
    if not np.isfinite(q).all() or not ax.bbox.padded(1e-6).contains(*q):
        raise ValueError("Target outside the requested view.")
    if not (np.linalg.norm(xy - q, axis=1) < 1e-5).any():
        if line.get_linestyle() == "None" or line.get_drawstyle() != "default":
            raise ValueError("Unverified interpolation.")
        a, b = xy[:-1], xy[1:]
        d = b - a
        valid = np.isfinite(a).all(1) & np.isfinite(b).all(1) & (np.sum(d * d, axis=1) > 0)
        a, d = a[valid], d[valid]
        ratio = np.clip(((q - a) * d).sum(1) / (d * d).sum(1), 0, 1)
        if not (np.linalg.norm(a + ratio[:, None] * d - q, axis=1) < 1e-5).any():
            raise ValueError("Target off the measured path.")
    return q * 25.4 / ax.figure.dpi


def detail_decision(main, detail, targets, which, *, required_mm):
    """Compare the physical separation of two identified targets, without drawing a box."""
    import numpy as np

    if (
        which not in ("x", "y")
        or not isfinite(required_mm)
        or required_mm <= 0
        or len(targets) != 2
    ):
        raise ValueError(
            "Specify two target readings, a component and the minimum legible separation."
        )
    if main is detail:
        raise ValueError("Use independent axes for overview and detail.")
    for ax in (main, detail):
        ax.figure.canvas.draw()
        if any(a.get_scale() != "linear" or a.get_inverted() for a in (ax.xaxis, ax.yaxis)):
            raise ValueError("Check the linear scale of each view.")
    for k in ("x", "y"):
        a, b = getattr(main, k + "axis"), getattr(detail, k + "axis")
        if not a.get_label_text() or a.get_label_text() != b.get_label_text():
            raise ValueError("Keep identical variables and units on the two views.")
        lo, hi = a.get_view_interval()
        x, y = b.get_view_interval()
        if not lo <= x < y <= hi:
            raise ValueError("Detail limits must be inside the main view.")
    i = "xy".index(which)
    a, b = [_on_curve(main, name, point) for name, point in targets]
    q = abs(float(a[i] - b[i]))
    pts = [detail.transData.transform(point) * 25.4 / detail.figure.dpi for _, point in targets]
    if not all(detail.bbox.padded(1e-5).contains(*(p * detail.figure.dpi / 25.4)) for p in pts):
        raise ValueError("Both readings must remain visible in the detail.")
    after = abs(float(pts[0][i] - pts[1][i]))
    if np.isclose(q, 0, rtol=0, atol=1e-9):
        decision = "coincident"
    elif q >= required_mm:
        decision = "overview"
    elif after < required_mm or after <= q:
        decision = "reframe"
    else:
        decision = "detail"
    return dict(
        decision=decision,
        axis=which,
        before_mm=round(q, 4),
        after_mm=round(after, 4),
        required_mm=required_mm,
        targets=targets,
        window=list(map(float, (*detail.get_xlim(), *detail.get_ylim()))),
    )


def check_detail(main, detail, series, frame, plan):
    """Verify the exact clipped source paths, frame coordinates and measured gain."""
    import numpy as np

    if not series or frame not in main.patches or not frame.get_visible():
        raise ValueError("Supply the actual overview frame and data series.")
    current = detail_decision(
        main, detail, plan["targets"], plan["axis"], required_mm=plan["required_mm"]
    )
    if current != plan or current["decision"] != "detail":
        raise ValueError("Recheck detail necessity or changed scale.")
    x0, x1, y0, y1 = plan["window"]
    vertices = main.transData.inverted().transform(
        frame.get_transform().transform(frame.get_path().vertices)
    )
    corners = np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]])
    if (
        frame.get_fill()
        or vertices.shape != corners.shape
        or not np.allclose(vertices, corners, atol=1e-8, rtol=0)
    ):
        raise ValueError("Frame and detail window differ.")
    counts = {}
    for name in series:
        a, b = _curve(main, name), _curve(detail, name)
        if (
            not np.array_equal(a.get_xydata(), b.get_xydata(), equal_nan=True)
            or a.get_drawstyle() != b.get_drawstyle()
            or not b.get_clip_on()
            or a.get_label() != b.get_label()
            or a.get_linestyle() != b.get_linestyle()
            or a.get_marker() != b.get_marker()
            or a.get_color() != b.get_color()
        ):
            raise ValueError(
                "Detail must clip the same source path without reordering or reconnecting."
            )
        counts[name] = len(a.get_xydata())
    for name, point in plan["targets"]:
        _on_curve(detail, name, point)
    return counts


def detail_windows(main, detail, targets, which, *, required_mm, series):
    """Try centred views, keeping the widest context that resolves the requested gap.

    Return proposals only. Callers choose one, draw the frame, then use check_detail.
    """
    import numpy as np
    from figure_layout import Obstacles
    from matplotlib.transforms import Bbox

    main.figure.canvas.draw()
    domain = np.array([main.get_xlim(), main.get_ylim()])
    span = np.diff(domain).ravel()
    pts = np.array([p for _, p in targets], dtype=float)
    old = (detail.get_xlim(), detail.get_ylim())
    if not series:
        raise ValueError("Identify the plotted series.")
    obstacles = Obstacles(main, ignore=[_curve(main, n) for n in series])
    trials = []
    try:
        for factor in (1, 2, 3, 4, 6, 8, 12, 16, 24, 32, 48, 64):
            width = span / factor
            lo = np.clip(pts.mean(0) - width / 2, domain[:, 0], domain[:, 1] - width)
            hi = lo + width
            if (pts < lo).any() or (pts > hi).any():
                continue
            detail.set(xlim=(lo[0], hi[0]), ylim=(lo[1], hi[1]))
            plan = detail_decision(main, detail, targets, which, required_mm=required_mm)
            if plan["decision"] in ("overview", "coincident"):
                return dict(decision=plan["decision"], chosen=None, trials=[plan])
            box = Bbox(main.transData.transform([lo, hi]))
            hits = obstacles.conflicts(box, 0.55, inside=True)
            room = (
                np.minimum(pts - lo, hi - pts) / width * detail.bbox.size * 25.4 / detail.figure.dpi
            )
            if room.min() < 1.3:
                hits.append("reading-at-edge")
            if min(box.size) * 25.4 / main.figure.dpi < 3:
                hits.append("frame-too-small")
            trials.append(dict(**plan, blocked=hits))
            if not hits and plan["decision"] == "detail" and factor > 1:
                return dict(decision="detail", chosen=plan, trials=trials)
        return dict(decision="reframe", chosen=None, trials=trials)
    finally:
        detail.set(xlim=old[0], ylim=old[1])


@dataclass(frozen=True)
class Panel:
    key: str
    width: float  # physical mm at the size already checked
    height: float
    caption_width: float  # measured single-line subcaption with its letter
    group: str = ""  # panels intended for adjacent reading


def compose_panels(
    panels, *, width_mm, height_mm, caption_mm, subcaption_mm, gap_mm=2, patterns=None
):
    """Compare row breaks in reading order without rescaling finished panels.

    The width rule matches figure_panels.add_panel_table. Reserve the measured
    height of the group caption and a line under each picture row.
    """
    from math import lcm

    n = len(panels)
    if not n or len({p.key for p in panels}) != n or not all(p.key for p in panels):
        raise ValueError("Use distinct nonempty panel names.")
    lengths = [width_mm, height_mm, caption_mm, subcaption_mm, gap_mm]
    for p in panels:
        lengths.extend([p.width, p.height, p.caption_width])
    if any(not isfinite(x) or x <= 0 for x in lengths):
        raise ValueError("Use measured positive dimensions.")
    if patterns is None:
        # Regular columns plus boundaries between related groups.
        from itertools import groupby

        groups = [len(list(g)) for _, g in groupby(panels, key=lambda p: p.group or p.key)]
        patterns = [[k] * (n // k) + ([n % k] if n % k else []) for k in range(1, n + 1)]
        patterns.append(groups)
        for j, size in enumerate(groups):
            if size > 1:
                patterns.append(groups[:j] + [1] * size + groups[j + 1 :])
    options = []
    for pattern in dict.fromkeys(map(tuple, patterns)):
        if any(type(x) is not int or x < 1 for x in pattern) or sum(pattern) != n:
            raise ValueError("Each pattern must use every panel once, in reading order.")
        why = []
        if lcm(*pattern) > 63:
            why.append("word-columns")
        rows = []
        used = caption_mm
        alignment = 0
        groups = {}
        start = 0
        for row, k in enumerate(pattern):
            items = panels[start : start + k]
            start += k
            slot = width_mm / k - (gap_mm if k > 1 else 0)
            rows.append([p.key for p in items])
            for p in items:
                if p.width > slot + 1e-6:
                    why.append(f"{p.key}:image-width")
                if p.caption_width > slot + 1e-6:
                    why.append(f"{p.key}:caption-width")
                if p.group:
                    groups.setdefault(p.group, set()).add(row)
            used += max(p.height for p in items) + subcaption_mm
            alignment += max(p.height for p in items) - min(p.height for p in items)
        if used > height_mm:
            why.append("height")
        options.append(
            dict(
                rows=rows,
                height_mm=round(used, 3),
                blocked=why,
                split=sum(len(v) - 1 for v in groups.values()),
                height_mismatch_mm=round(alignment, 3),
            )
        )
    feasible = [p for p in options if not p["blocked"]]
    best = min(
        feasible, key=lambda p: (p["split"], p["height_mismatch_mm"], p["height_mm"]), default=None
    )
    return dict(status="placed" if best else "reflow", chosen=best, candidates=options)


def check_line_keys(ax, series):
    """Check actual legend swatches against labelled Line2D objects, ignoring hue for identity."""
    from matplotlib.colors import to_rgba
    from matplotlib.lines import Line2D

    ax.figure.canvas.draw()
    legend = ax.get_legend()
    if not legend or not legend.get_visible() or not series:
        raise ValueError("Supply a visible independent legend and its series.")
    labels = legend.get_texts()
    if len(series) != len(labels) or len({t.get_text() for t in labels}) != len(labels):
        raise ValueError("Check legend count and unique label names.")
    swatches = getattr(legend, "legend_handles", None)
    if swatches is None:
        swatches = legend.legendHandles
    handles = {t.get_text(): h for t, h in zip(labels, swatches) if t.get_visible()}

    def ink(artist):
        if not isinstance(artist, Line2D) or not artist.get_visible() or artist.get_alpha() == 0:
            raise ValueError("Check visibility of the line or legend handle.")
        ls, mark = artist.get_linestyle(), str(artist.get_marker())
        if artist.get_linewidth() <= 0 or not to_rgba(artist.get_color())[3]:
            ls = "None"
        if artist.get_markersize() <= 0:
            mark = "None"
        if ls == mark == "None":
            raise ValueError("No visible series encoding.")
        colors = [to_rgba(artist.get_color())] if ls != "None" else []
        if mark != "None":
            colors.extend(
                to_rgba(c) for c in (artist.get_markerfacecolor(), artist.get_markeredgecolor())
            )
        return (ls, mark), colors

    keys = {}
    for name in series:
        curve = _curve(ax, name)
        label = curve.get_label()
        code, colors = ink(curve)
        if label not in handles or ink(handles.pop(label)) != (code, colors):
            raise ValueError("Mismatched legend name or swatch.")
        if code in keys.values():
            raise ValueError("Duplicate colour-independent line and marker combination.")
        keys[label] = code
    return keys
