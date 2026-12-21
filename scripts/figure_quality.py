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


def geometry(fig):
    """Check pre-export text/legend bounds. No subjective merit is inferred."""
    from matplotlib.text import Text

    fig.canvas.draw()
    r = fig.canvas.get_renderer()
    page = fig.bbox
    boxes, issues = [], []
    # A locator can return ticks beyond the viewport. Matplotlib does not draw them.
    hidden = set()
    for ax in fig.axes:
        for axis in (ax.xaxis, ax.yaxis):
            lo, hi = sorted(axis.get_view_interval())
            for tick in axis.get_major_ticks() + axis.get_minor_ticks():
                if not lo <= tick.get_loc() <= hi:
                    hidden.update((tick.label1, tick.label2))
    for t in fig.findobj(Text):
        if t in hidden:
            continue
        if not t.get_visible() or not t.get_text().strip():
            continue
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
        if ax.bbox.width < page.width * 0.50 or ax.bbox.height < page.height * 0.36:
            issues.append("insufficient plotting area")
        leg = ax.get_legend()
        if leg:
            box = leg.get_window_extent(r)
            if box.y0 < ax.bbox.y1 or box.x0 < 0 or box.x1 > page.x1:
                issues.append("legend obstruction")
    return issues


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


def proof(source, target, width_mm=None, min_pt=7.0, expected=()):
    """Audit exported PDF pages without changing the source or treating paths as text."""
    import pymupdf as fitz

    if (
        not math.isfinite(min_pt)
        or min_pt <= 0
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
    cli.add_argument("--expect", action="append", default=[])
    a = cli.parse_args()
    result = proof(a.pdf, a.target, a.width_mm, a.min_pt, a.expect)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(1 if any(r["signals"] for r in result) else 0)
