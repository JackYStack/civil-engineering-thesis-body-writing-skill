"""Measure real glyphs before layout, then inspect the rendered page at its use size."""
import argparse
import json
import math
import re
from pathlib import Path


def choose_font(text, requested=None):
    from matplotlib import font_manager as fm
    from matplotlib.ft2font import FT2Font

    # Select by glyph coverage, not platform or language setting.
    need = {ord(c) for c in text if not c.isspace()}
    primary = [
        "DejaVu Sans",
        "Noto Sans CJK SC",
        "Microsoft YaHei",
        "Source Han Sans SC",
        "PingFang SC",
        "SimHei",
        "SimSun",
        "WenQuanYi Zen Hei",
    ]
    fallback = set(FT2Font(fm.findfont("DejaVu Sans")).get_charmap())
    for name in [requested] if requested else primary:
        try:
            path = fm.findfont(fm.FontProperties(family=[name]), fallback_to_default=False)
        except ValueError:
            if requested:
                raise ValueError(f"Requested font unavailable: {requested}") from None
            continue
        if need <= fallback | set(FT2Font(path).get_charmap()):
            return name
    raise ValueError(
        "Missing glyphs. Choose an installed font covering all labels, e.g. Noto Sans CJK SC."
    )


def axis_title(column, unit, title=None):
    """A header with an explicit physical unit cannot silently be relabelled."""
    known = r"(?:[kmMµμcG]?N|[μµcmk]?m|[kMG]?Pa|%|°C|℃|s|kN/mm|N/mm|kN[· ]?m|mm²|mm2|MPa·m)"
    for name in (column, title or column):
        match = re.search(r"[\[(（]\s*(" + known + r")\s*[\])）]\s*$", name)
        if match and match[1] != unit:
            raise ValueError(
                f"Conflicting unit in {name!r} and {unit!r}. Convert source values explicitly."
            )
    caption = title or column
    if re.search(r"[\[(（]\s*" + re.escape(unit) + r"\s*[\])）]\s*$", caption):
        return caption
    return f"{caption} ({unit})"


def wrap(text, renderer, prop, pixels):
    """Break at word/CJK boundaries using the installed renderer's actual widths."""

    def width(t):
        return renderer.get_text_width_height_descent(t, prop, False)[0]

    lines = []
    line = ""
    for token in re.findall(r"[\u3000-\u9fff]|[^\u3000-\u9fff\s]+|\s+", text):
        if line and width(line + token) > pixels:
            lines.append(line.rstrip())
            line = ""
        line += token if line else token.lstrip()
    if line:
        lines.append(line.rstrip())
    return "\n".join(lines)


def panel_space(fig, ax):
    """按相邻独立绘图区之间的中线估计分配空间。排除色标、重叠副轴和内嵌图。"""
    box = ax.bbox
    left, bottom, right, top = fig.bbox.extents
    for peer in fig.axes:
        if peer is ax or not peer.get_visible() or peer.get_label() == "<colorbar>":
            continue
        other = peer.bbox
        if min(box.y1, other.y1) > max(box.y0, other.y0):
            if other.x1 <= box.x0:
                left = max(left, (other.x1 + box.x0)/2)
            if other.x0 >= box.x1:
                right = min(right, (box.x1 + other.x0)/2)
        if min(box.x1, other.x1) > max(box.x0, other.x0):
            if other.y1 <= box.y0:
                bottom = max(bottom, (other.y1 + box.y0)/2)
            if other.y0 >= box.y1:
                top = min(top, (box.y1 + other.y0)/2)
    return right-left, top-bottom


def point_interval_panel(ax):
    """Recognise repeated category spans with endpoint or interior dots, in either direction."""
    from matplotlib.collections import LineCollection, PathCollection
    from matplotlib.container import BarContainer

    if ax.name != "rectilinear" or any(isinstance(c, BarContainer) for c in ax.containers):
        return False
    spans, markers = [], []
    for line in ax.lines:
        if not line.get_visible() or line.get_transform() != ax.transData:
            continue
        xy = line.get_xydata()
        if line.get_linestyle() != "None" and line.get_linewidth() > 0 and len(xy) > 1:
            if len(xy) != 2:  # A connected history with optional uncertainty bars.
                return False
            spans.append(xy)
        if str(line.get_marker()).lower() not in ("none", "", " ", "|", "_"):
            markers.append(xy)
    for artist in ax.collections:
        if not artist.get_visible():
            continue
        if isinstance(artist, LineCollection) and artist.get_transform() == ax.transData:
            spans.extend(artist.get_segments())
        elif isinstance(artist, PathCollection) and artist.get_offset_transform() == ax.transData:
            markers.append(artist.get_offsets())
    if len(spans) < 2 or not markers or any(len(s) != 2 for s in spans):
        return False

    for along, across in ((0, 1), (1, 0)):
        if any(p[across] != q[across] for p, q in spans):
            continue
        dots = {}
        for series in markers:
            for p in series:
                if all(map(math.isfinite, p)):
                    dots.setdefault(p[across], set()).add(p[along])
        rows = set()
        for p, q in spans:
            key = p[across]
            lo, hi = sorted((p[along], q[along]))
            values = dots.get(key, ())
            if lo < hi and ((lo in values and hi in values) or any(lo < t < hi for t in values)):
                rows.add(key)
        if len(rows) >= 2:
            return True
    return False


def geometry(fig):
    """Enforce figure exclusions before rendering and check text/legend bounds."""
    from figure_layout import legend_conflicts, visible_texts

    for i, ax in enumerate(fig.axes, 1):
        if ax.get_visible() and ax.get_label() != "<colorbar>" and point_interval_panel(ax):
            raise ValueError(f"绘图区 {i} 已排除双端点或点区间比较，请保留数据并改换画法。")
    fig.canvas.draw()
    r = fig.canvas.get_renderer()
    page = fig.bbox
    boxes, issues = [], []
    for t in visible_texts(fig):
        box = t.get_window_extent(r)
        if not box.width or not box.height:
            continue
        if box.x0 < 0 or box.x1 > page.x1 or box.y0 < 0 or box.y1 > page.y1:
            issues.append("outside canvas: " + t.get_text())
        for prior, other in boxes:
            if (
                min(box.x1, other.x1) - max(box.x0, other.x0) > 1
                and min(box.y1, other.y1) - max(box.y0, other.y0) > 1
            ):
                issues.append("overlap: " + prior + " / " + t.get_text())
        boxes.append((t.get_text(), box))
    for ax in fig.axes:
        if not ax.get_visible() or ax.get_label() == "<colorbar>":
            continue
        width, height = panel_space(fig, ax)
        if ax.bbox.width < width * 0.50 or ax.bbox.height < height * 0.36:
            issues.append("insufficient plotting area")
        if ax.get_legend():
            hits = legend_conflicts(ax)
            if hits:
                issues.append("legend obstruction: " + ", ".join(hits[:3]))
    return issues


def free_label(ax, label, *, near=None, pad_mm=1.3, **style):
    """Place one already selected label in unused space. Return None if it cannot fit.

    near is an optional point in data coordinates. Tests actual ink and text
    extents at the final panel size. Never shrinks text or obscures a curve.
    """
    from matplotlib.backends.backend_agg import RendererAgg
    from matplotlib.text import Text
    import numpy as np

    fig = ax.figure
    if not label.strip() or pad_mm < 0:
        raise ValueError("Supply a label and non-negative clearance")
    fig.canvas.draw()
    w, h = (int(v) for v in fig.bbox.size)
    renderer = RendererAgg(w, h, fig.dpi)
    renderer.clear()
    for layer in fig.axes:
        for artist in [*layer.lines, *layer.collections, *layer.patches, *layer.images, *layer.artists]:
            if artist.get_visible():
                artist.draw(renderer)
    mask = np.asarray(renderer.buffer_rgba())[::-1, :, 3] > 0
    for item in [*fig.findobj(Text), *[a.get_legend() for a in fig.axes], *fig.legends]:
        if item is None or not item.get_visible():
            continue
        if isinstance(item, Text) and not item.get_text().strip():
            continue
        x, y, r, t = item.get_window_extent(renderer).extents
        if all(math.isfinite(v) for v in (x,y,r,t)):
            mask[max(0, int(y)):max(0, math.ceil(t)), max(0, int(x)):max(0, math.ceil(r))] = True
    # Summed area table in display pixels, bottom-left origin.
    filled = np.pad(mask, ((1,0),(1,0))).cumsum(0, dtype=np.int64).cumsum(1, dtype=np.int64)
    note = ax.text(.5,.5,label,transform=ax.transAxes,ha="center",va="center", **style)
    note.set_in_layout(False)
    b = note.get_window_extent(renderer)
    pad = pad_mm*fig.dpi/25.4
    dx, dy = math.ceil(b.width/2+pad), math.ceil(b.height/2+pad)
    l,bottom,r,top = ax.bbox.extents
    cx, cy = (ax.transData.transform(near) if near is not None
              else ax.transAxes.transform((.5,.5)))
    stride = max(1, round(fig.dpi/25.4))
    candidates = []
    for y in range(math.ceil(max(0,bottom))+dy, math.floor(min(top,h))-dy+1, stride):
        for x in range(math.ceil(max(0,l))+dx, math.floor(min(r,w))-dx+1, stride):
            if (filled[y+dy,x+dx]-filled[y-dy,x+dx]-filled[y+dy,x-dx]+filled[y-dy,x-dx]) == 0:
                candidates.append(((x-cx)**2+(y-cy)**2, x,y))
    if not candidates:
        note.remove()
        return None
    _, x, y = min(candidates)
    note.set_position(ax.transAxes.inverted().transform((x,y)))
    return note


def match_channel(values, candidates, *, atol):
    """Compare aligned histories without sorting, interpolation or fitted rescaling."""
    import numpy as np

    def vector(data):
        a = np.asarray(data, dtype=float)
        if a.ndim != 1 or not a.size or not np.isfinite(a).all():
            raise ValueError("Expected a complete finite history in record order")
        return a

    if not candidates or not math.isfinite(atol) or atol < 0:
        raise ValueError("Provide reference histories and a finite non-negative tolerance")
    target = vector(values)
    errors = {}
    for name, history in candidates.items():
        ref = vector(history)
        if target.shape != ref.shape:
            raise ValueError("Align records before matching channels: " + str(name))
        errors[name] = float(np.max(np.abs(ref - target)))
    matches = [name for name, err in errors.items() if err <= atol]
    return dict(count=len(target), max_abs_error=errors, matches=matches, atol=atol)


def inspect_xy(ax, traces=None, *, identity=False):
    """Measure a drawn Cartesian panel at its design size. No inferred quality score."""
    import numpy as np
    from matplotlib.backends.backend_agg import RendererAgg

    fig = ax.figure
    fig.canvas.draw()
    box = ax.get_window_extent()
    mm = 25.4 / fig.dpi
    result = {
        "axes_mm": [round(v * mm, 2) for v in (box.width, box.height)],
        "ink_overlap": [],
    }
    if identity:
        if ax.get_xscale() != "linear" or ax.get_yscale() != "linear":
            raise ValueError("Identity check requires linear axes")
        x, y = ax.get_xlim(), ax.get_ylim()
        # Use the final display transform, not the nominal canvas aspect ratio.
        ratio = (box.height / (y[1] - y[0])) / (box.width / (x[1] - x[0]))
        result["identity"] = {
            "y_to_x_scale": float(ratio),
            "equal_units": math.isclose(ratio, 1.0, rel_tol=1e-6),
            "same_limits": bool(np.array_equal(x, y)),
        }
    if not traces or len(traces) < 2:
        return result

    # Draw each named artist separately so later strokes cannot hide earlier ones.
    # Compare actual ink, not bounding boxes. A single crossing is usually harmless.
    renderer = RendererAgg(*fig.bbox.size, fig.dpi)
    masks = {}
    for name, artist in traces.items():
        if artist.axes is not ax or not artist.get_visible():
            raise ValueError("Select visible data artists from this axes only")
        renderer.clear()
        artist.draw(renderer)
        mask = np.asarray(renderer.buffer_rgba())[:, :, 3] > 0
        count = int(mask.sum())
        for other, (prev, total) in masks.items():
            common = int(np.count_nonzero(mask & prev))
            if common:
                result["ink_overlap"].append(
                    dict(
                        pair=[other, name],
                        fraction=[round(common / total, 4), round(common / count, 4)],
                    )
                )
        masks[name] = mask, count
    result["render_dpi"] = fig.dpi
    return result


def raster_placements(page, scale=1.0):
    """Report each occurrence, including rotated images and reused resources."""
    for image in page.get_image_info():
        a, b, c, d, _, _ = image["transform"]
        # A bounding box alone can swap the pixel axes or inflate a rotated length.
        lengths = (math.hypot(a, b) * scale, math.hypot(c, d) * scale)
        pixels = (image["width"], image["height"])
        yield {
            "pixels": list(pixels),
            "drawn_mm": [round(pt * 25.4 / 72, 3) for pt in lengths],
            "ppi": [round(n * 72 / pt, 2) if pt else None
                    for n, pt in zip(pixels, lengths)],
        }


def proof(source, target, width_mm=None, min_pt=7.0, expected=(), min_ppi=None):
    """Audit exported PDF pages without changing the source or treating paths as text."""
    import pymupdf as fitz

    if (
        not math.isfinite(min_pt)
        or min_pt <= 0
        or (min_ppi is not None and (not math.isfinite(min_ppi) or min_ppi <= 0))
        or (width_mm is not None and not 1 <= width_mm <= 2000)
    ):
        raise ValueError("Invalid print dimensions")
    data = []
    target = Path(target)
    target.mkdir(parents=True, exist_ok=False)
    with fitz.open(source) as doc:
        for page in doc:
            mm = page.rect.width * 25.4 / 72
            scale = (width_mm or mm) / mm
            blocks = page.get_text("dict", flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)[
                "blocks"
            ]
            spans = [
                s
                for block in blocks
                for line in block.get("lines", [])
                for s in line["spans"]
                if s["text"].strip()
            ]
            sizes = [round(s["size"] * scale, 2) for s in spans]
            joined = "".join(page.get_text().split())
            missing = [v for v in expected if "".join(v.split()) not in joined]
            alerts = []
            rasters = list(raster_placements(page, scale))
            for index, raster in enumerate(rasters, 1):
                if None in raster["ppi"]:
                    alerts.append(f"image {index}: degenerate placement")
                elif min_ppi is not None and min(raster["ppi"]) < min_ppi:
                    alerts.append(f"image {index}: below {min_ppi:g} ppi at intended width")
            if not spans:
                alerts.append("no extractable text: check outlines or raster manually")
            if sizes and min(sizes) < min_pt:
                alerts.append("small type at intended width")
            if missing or "\ufffd" in joined:
                alerts.append("missing or unreadable text")
            # MathText can substitute currency signs for unsupported CJK.
            if re.search(r"¤{2,}|□{2,}", joined):
                alerts.append("possible placeholder glyphs: compare with original labels")
            if any(not page.rect.contains(fitz.Rect(s["bbox"])) for s in spans):
                alerts.append("text touches page boundary")
            for kind, color in [("color", fitz.csRGB), ("gray", fitz.csGRAY)]:
                px = min(scale * 150 / 72, 3500 / max(page.rect.width, page.rect.height))
                page.get_pixmap(matrix=fitz.Matrix(px, px), colorspace=color, alpha=False).save(
                    target / ("%03d-%s.png" % (page.number + 1, kind))
                )
            data.append(
                dict(
                    page=page.number + 1,
                    width_mm=round(mm, 2),
                    placed_mm=round(mm * scale, 2),
                    min_text_pt=min(sizes, default=None),
                    text_spans=len(spans),
                    rasters=rasters,
                    missing=missing,
                    signals=alerts,
                    visual_review="pending",
                )
            )
    (target / "audit.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8"
    )
    return data


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("pdf", type=Path)
    cli.add_argument("target", type=Path)
    cli.add_argument("--width-mm", type=float)
    cli.add_argument("--min-pt", type=float, default=7.0)
    cli.add_argument("--min-ppi", type=float, help="Optional raster threshold at placed size")
    cli.add_argument("--expect", action="append", default=[])
    a = cli.parse_args()
    result = proof(a.pdf, a.target, a.width_mm, a.min_pt, a.expect, a.min_ppi)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(1 if any(r["signals"] for r in result) else 0)
