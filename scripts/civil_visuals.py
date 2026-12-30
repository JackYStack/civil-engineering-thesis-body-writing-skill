#!/usr/bin/env python3
"""Build a civil-engineering plot, diagram, mesh preview or offline figure selector from a local JSON specification."""
import argparse
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

COLORS = ["#005A92", "#AC4900", "#00765D", "#884B8A", "#573D20", "#3E5461"]


def require(test, message):
    if not test:
        raise ValueError(message)


def label(value):
    require(
        isinstance(value, str)
        and value.strip()
        and not any(ord(c) < 32 or c in "<>" for c in value),
        f"Expected a plain, nonempty label: {value!r}",
    )
    return value.strip()


def number(value):
    require(
        isinstance(value, (int, float, str)) and not isinstance(value, bool),
        f"Expected a number: {value!r}",
    )
    n = float(value)
    require(math.isfinite(n), "Non-finite value")
    return n


def digest(data):
    return hashlib.sha256(data).hexdigest()


def styles(font, *, curve=True):
    return {
        "font.family": [font, "DejaVu Sans"] if font else "DejaVu Sans",
        "font.size": 9,
        "axes.spines.left": True,
        "axes.spines.bottom": True,
        "axes.spines.top": curve,
        "axes.spines.right": curve,
        "axes.linewidth": 0.8,
        "axes.unicode_minus": False,
        "svg.fonttype": "none",
        "svg.hashsalt": "civil-fig",
        "text.parse_math": False,
        "pdf.fonttype": 42,
    }


def series(spec, raw):
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
    columns = [label(spec[k]) for k in ("x", "y")]
    if "group" in spec:
        columns.append(label(spec["group"]))
    require(len(set(columns)) == len(columns), "Repeated role column")
    headers = reader.fieldnames or []
    require(
        len(set(headers)) == len(headers) and set(columns) <= set(headers),
        "Missing or duplicate CSV column",
    )
    groups = {}
    for row in reader:
        require(
            None not in row and None not in row.values(), f"CSV width at line {reader.line_num}"
        )
        key = label(row[columns[2]]) if len(columns) == 3 else columns[1]
        pair = [row[c].strip() for c in columns[:2]]
        # A missing coordinate breaks the line rather than bridging the gap.
        point = tuple(number(v) if v else None for v in pair)
        groups.setdefault(key, []).append(point)
    require(
        groups and all(any(None not in p for p in a) for a in groups.values()),
        "No complete observation for at least one series",
    )
    return groups


def marker_positions(points, kind):
    """Dense lines need markers only at isolated observations between gaps."""
    if kind == "point" or len(points) <= 30:
        return None
    return [
        i
        for i, point in enumerate(points)
        if None not in point
        and (not i or None in points[i - 1])
        and (i + 1 == len(points) or None in points[i + 1])
    ]


def series_positions(ax, line, occupied):
    """以成图间距选原始记录。缺测处重新起算，重合系列错开选点。"""
    import numpy as np
    xy = ax.transData.transform(line.get_xydata()) * (25.4 / ax.figure.dpi)
    diameter = (line.get_markersize() + line.get_markeredgewidth()) * 25.4 / 72
    from figure_print import marker_candidates
    valid = np.flatnonzero(marker_candidates(ax, line))
    chosen = []
    for run in np.split(valid, np.flatnonzero(np.diff(valid) > 1) + 1):
        if not len(run):
            continue
        if len(run) == 1:
            chosen.append(int(run[0]))
            occupied.append(xy[run[0]])
            continue
        arc = np.r_[0., np.cumsum(np.linalg.norm(np.diff(xy[run], axis=0), axis=1))]
        n = max(2, min(len(run), round(arc[-1] / (4 * diameter))))
        for part in np.unique(np.searchsorted(arc, np.linspace(0, arc[-1], n + 1))):
            i = int(run[part])
            pos = xy[i]
            if all(math.dist(pos, other) > 1.4 * diameter for other in occupied):
                chosen.append(i)
                occupied.append(pos)
            elif part + 1 < len(run):
                # Seek a nearby real point along this branch. Do not move data.
                mid = int(np.searchsorted(arc, arc[part] + arc[-1] / (2 * n)))
                if mid < len(run) and all(math.dist(xy[run[mid]], p) > 1.4 * diameter for p in occupied):
                    chosen.append(int(run[mid]))
                    occupied.append(xy[run[mid]])
    return sorted(set(chosen))


def xy(spec, root, out):
    raw = (root / spec["csv"]).read_bytes()
    groups = series(spec, raw)
    repeat = spec.get("mark") == "series"
    kind = "line" if repeat else spec.get("mark", "line")
    require(kind in ("line", "point"), "mark must be line, series or point")
    require(
        len(groups) <= len(COLORS),
        "Split this overview into panels or use a custom plotting script",
    )
    from figure_quality import axis_title, choose_font, geometry, inspect_xy, wrap

    identity = spec.get("identity", False)
    require(isinstance(identity, bool), "identity must be a boolean")
    if identity:
        require(kind == "point", "Use unconnected points for identity comparisons")
        require(label(spec["x_unit"]) == label(spec["y_unit"]), "Identity requires matching units")

    axes = [
        axis_title(
            label(spec[k]),
            label(spec[k + "_unit"]),
            label(spec[k + "_title"]) if k + "_title" in spec else None,
        )
        for k in ("x", "y")
    ]
    same = [
        [a, b]
        for i, a in enumerate(groups)
        for b in list(groups)[i + 1 :]
        if groups[a] == groups[b]
    ]
    width = number(spec.get("width_mm", 150))
    require(45 <= width <= 420, "Choose an output width of 45–420 mm for this helper")
    import matplotlib as mpl
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    import warnings
    from matplotlib.font_manager import FontProperties
    from matplotlib.ticker import MaxNLocator

    font = choose_font(
        "".join(axes + list(groups)), label(spec["font"]) if spec.get("font") else None
    )
    rc = styles(font, curve=kind == "line")
    with mpl.rc_context(rc), warnings.catch_warnings():
        warnings.filterwarnings("error", message="Glyph .* missing.*")
        warnings.filterwarnings("error", message="constrained_layout not applied.*")
        fig = Figure(figsize=(width / 25.4, width / 25.4), dpi=144, layout="constrained")
        r = FigureCanvasAgg(fig).get_renderer()
        labels = list(groups)
        ncol = lines = 0
        if "group" in spec:
            prop = FontProperties(size=8)
            for ncol in range(min(3, len(groups)), 0, -1):
                room = fig.bbox.width * 0.77 / ncol - 3.1 * 8 * fig.dpi / 72
                labels = [wrap(t, r, prop, room) for t in groups]
                if all("\n" not in t for t in labels) or ncol == 1:
                    break
            lines = math.ceil(len(labels) / ncol) + sum(t.count("\n") for t in labels)
        base = width if identity else max(48, width * 0.60)
        height = number(spec.get("height_mm", base + lines * 4.3))
        require(0 < height <= 600, "Use a positive height up to 600 mm or split panels")
        fig.set_figheight(height / 25.4)
        ax = fig.subplots()
        ax.set(xlabel=axes[0], ylabel=axes[1])
        ax.tick_params(direction="out", length=3, labelsize=8)
        bins = max(3, min(7, int(width / 18)))
        ax.xaxis.set_major_locator(MaxNLocator(nbins=bins))
        ax.yaxis.set_major_locator(MaxNLocator(nbins=bins if identity else 5))
        ax.margins(x=0.04, y=0.08)
        if identity:
            values = [v for points in groups.values() for p in points if None not in p for v in p]
            lo, hi = min(values), max(values)
            pad = (hi - lo) * 0.055 if lo != hi else (abs(lo) or 1) * 0.05
            bounds = (lo - pad, hi + pad)
            ax.set(xlim=bounds, ylim=bounds, aspect="equal")
            ax.plot(bounds, bounds, color="#596774", linewidth=0.85, ls="--", zorder=1)
        else:
            ax.grid(axis="y", color="#E1E6EA", linewidth=0.5)
        ax.set_axisbelow(True)
        stats, traces = {}, {}
        for i, (key, points) in enumerate(groups.items()):
            valid = [p for p in points if None not in p]
            x, y = zip(*points)
            marks = None if repeat else marker_positions(points, kind)
            line = ["-", "--", "-.", ":", (0, (8, 2.5)), (0, (5, 1.5, 1, 1.5, 1, 1.5))][i]
            if marks == [] and any(key in pair for pair in same):
                marks = list(range(i * 2, len(points), max(11, len(points) // 8)))
            (traces[key],) = ax.plot(
                x,
                y,
                label=labels[i],
                color=COLORS[i],
                linewidth=1.2,
                marker="os^DvP"[i] if marks != [] else None,
                markevery=marks or None,
                markersize=2.2 if kind == "point" and len(valid) > 65 else 3.4,
                markeredgewidth=0.35 if kind == "point" else 0.65,
                markerfacecolor="white" if kind == "line" else COLORS[i],
                linestyle=line if kind == "line" else "none",
            )
            stats[key] = {
                "valid": len(valid),
                "gaps": len(points) - len(valid),
                "y_min": min(b for a, b in valid),
                "y_max": max(b for a, b in valid),
            }
            if kind == "point":
                stats[key]["repeated_xy"] = len(valid) - len(set(valid))
        if repeat:
            fig.canvas.draw()
            occupied = []
            for key, trace in traces.items():
                ids = series_positions(ax, trace, occupied)
                require(len(ids) >= min(2, stats[key]["valid"]),
                        "Insufficient space for repeated symbols. Split panels or distinguish series by line style.")
                trace.set_markevery(ids)
                stats[key]["marker_indices"] = ids
        legend_plan = None
        for attempt in range(2):
            if attempt:
                ax.xaxis.set_major_locator(MaxNLocator(nbins=3))
                ax.yaxis.set_major_locator(MaxNLocator(nbins=3 if identity else 4))
            if "group" in spec:
                from figure_layout import apply_legend, compare_legends

                if ax.get_legend():
                    ax.get_legend().remove()
                style = dict(
                    frameon=True, facecolor=ax.get_facecolor(), edgecolor="none",
                    framealpha=1, fancybox=False, columnspacing=1, handletextpad=0.5,
                    handlelength=1.9, borderpad=0.2, fontsize=8,
                )
                legend_plan = compare_legends(ax, **style)
                key = legend_plan["proposed"]
                if key:
                    placed = apply_legend(ax, legend_plan, key, **style)
                    legend_plan["chosen"] = placed
                else:
                    # Constrained layout reserves a strip above this panel on redraw.
                    ax.legend(ncol=ncol, loc="lower left", bbox_to_anchor=(0,1.01),
                              borderaxespad=0.20, **style)
                    legend_plan["chosen"] = {"key": "outside top", "columns": ncol}
            issues = geometry(fig)
            if not issues:
                break
        if legend_plan:
            ncol = legend_plan["chosen"]["columns"]
            lines = math.ceil(len(labels)/ncol) + sum(t.count("\n") for t in labels)
        require(
            not issues, "Increase width, shorten labels or split panels: " + ", ".join(issues[:3])
        )
        fig.set_layout_engine("none")
        display = inspect_xy(ax, traces, identity=identity)
        if identity:
            check = display["identity"]
            require(check["equal_units"] and check["same_limits"], "Check identity axes")
        for ext in ("svg", "pdf", "png"):
            fig.savefig(
                out / ("plot." + ext),
                dpi=300,
                metadata={"Date": None}
                if ext == "svg"
                else {"CreationDate": None}
                if ext == "pdf"
                else {},
            )
    return {
        "csv_sha256": digest(raw),
        "series": stats,
        "axis_labels": axes,
        "order": "input",
        "overlaid_series": same,
        "layout": dict(
            width_mm=width, height_mm=height, font=font, legend_columns=ncol, legend_lines=lines,
            legend_search=legend_plan
        ),
        "display": display,
    }


def graph(spec):
    tree = spec["kind"] == "mindmap"
    nodes = spec["nodes"]
    require(isinstance(nodes, dict) and nodes, "nodes must be an ID-to-label object")
    for key, value in nodes.items():
        label(key)
        label(value)
    start = spec["start"]
    require(start in nodes, "Unknown start")
    children = {k: [] for k in nodes}
    incoming = dict.fromkeys(nodes, 0)
    ids = {k: f"n{i}" for i, k in enumerate(nodes)}
    require(isinstance(spec["edges"], list), "Use an array of edges")
    decisions = spec.get("decisions", [])
    require(
        isinstance(decisions, list)
        and (not tree or not decisions)
        and all(k in nodes for k in decisions),
        "Invalid decision nodes",
    )
    font = label(spec.get("font", "Arial"))
    quote = lambda s: json.dumps(s, ensure_ascii=False)
    lines = [
        "digraph Research {",
        'graph [rankdir=LR, bgcolor="white", margin=0, pad=0.20, nodesep=0.32, ranksep=0.55];',
        f'node [fontname={quote(font)}, fontsize=11, shape=box, style="rounded,filled", '
        'margin="0.17,0.11", color="#7291A3", fillcolor="#F0F6F8", fontcolor="#17384C"];',
        f'edge [fontname={quote(font)}, fontsize=10, color="#567689", arrowsize=0.68];',
    ]
    for k, name in nodes.items():
        attr = (
            ', shape=diamond, fillcolor="#FFF2DF", color="#B15B0B"'
            if k in decisions
            else (', fillcolor="#174C65", fontcolor="white"' if k == start else "")
        )
        lines.append(f"{ids[k]} [label={quote(name)}{attr}];")
    for edge in spec["edges"]:
        require(
            isinstance(edge, list) and len(edge) in (2, 3),
            "Edge needs two IDs and an optional condition",
        )
        src, dst = edge[:2]
        require(src in nodes and dst in nodes, "Undefined endpoint")
        condition = label(edge[2]) if len(edge) == 3 else ""
        require((dst, condition) not in children[src], "Duplicate edge")
        children[src].append((dst, condition))
        incoming[dst] += 1
        arrow = ", dir=none" if tree else ""
        text = f"  {condition}  " if condition and "width_mm" in spec else condition
        lines.append(f"{ids[src]} -> {ids[dst]} [label={quote(text)}{arrow}];")
    seen, todo = set(), [start]
    while todo:
        node = todo.pop()
        if node not in seen:
            seen.add(node)
            todo.extend(k for k, _ in children[node])
    require(len(seen) == len(nodes), "Unreachable nodes: " + str(set(nodes) - seen))
    if tree:
        require(
            all(n == int(k != start) for k, n in incoming.items()),
            "Mind map needs one parent per non-root node",
        )
    for k in decisions:
        conditions = [c for _, c in children[k]]
        require(
            len(conditions) >= 2 and all(conditions) and len(set(conditions)) == len(conditions),
            f"Decision {k} needs distinct named branches",
        )
    return "\n".join(lines + ["}", ""])


def diagram(spec, out):
    source = graph(spec)
    (out / "diagram.dot").write_text(source, encoding="utf-8")
    exe = shutil.which("dot")
    if not exe:
        return {"render": "source only, Graphviz dot unavailable"}
    layout = {}
    if "width_mm" in spec:
        width = number(spec["width_mm"])
        require(45 <= width <= 420, "Invalid diagram width")
        options = []
        for direction in ["LR", "TB"]:
            candidate = source.replace("rankdir=LR", "rankdir=" + direction, 1)
            data = subprocess.run(
                [exe, "-Tplain"],
                input=candidate.encode(),
                check=True,
                timeout=60,
                stdout=subprocess.PIPE,
            ).stdout.splitlines()[0]
            w, h = [(float(v) + 0.4) * 25.4 for v in data.split()[2:4]]
            # Keep the requested footprint within a portrait page without scaling text down needlessly.
            options.append((min(width / w, 1.5 * width / h), direction, candidate, w, h))
        scale, direction, source, w, h = max(options, key=lambda opt: opt[0])
        pt = 10 if any(len(e) == 3 for e in spec["edges"]) else 11
        layout = dict(
            direction=direction,
            fit_width_mm=round(scale * w, 2),
            height_mm=round(scale * h, 2),
            estimated_min_pt=round(pt * scale, 2),
            native_width_mm=round(w, 2),
        )
        (out / "diagram.dot").write_text(source, encoding="utf-8")
    for ext in ("svg", "png"):
        subprocess.run(
            [exe, "-T" + ext, "-o", str(out / ("diagram." + ext))],
            input=source.encode("utf-8"),
            check=True,
            timeout=60,
        )
    pdf = subprocess.run(
        [exe, "-Tpdf"],
        input=source.encode(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=60,
    )
    if pdf.returncode == 0 and pdf.stdout.startswith(b"%PDF"):
        (out / "diagram.pdf").write_bytes(pdf.stdout)
    return {
        "render": "Graphviz",
        "layout": layout,
        "nodes": len(spec["nodes"]),
        "edges": len(spec["edges"]),
    }


def check_keys(obj, allowed):
    require(isinstance(obj, dict), "Expected an object")
    extra = set(obj) - set(allowed.split())
    require(not extra, f"Unsupported input keys: {sorted(extra)}")


def check_mesh(spec):
    xyz, faces = spec["vertices"], spec["triangles"]
    require(
        isinstance(xyz, list)
        and isinstance(faces, list)
        and xyz
        and faces
        and all(isinstance(p, list) and len(p) == 3 for p in xyz),
        "Expected 3D vertices and faces",
    )
    vertices = [tuple(map(number, p)) for p in xyz]
    label(spec["unit"])
    for face in faces:
        require(
            isinstance(face, list)
            and len(face) == 3
            and all(type(i) is int and 0 <= i < len(vertices) for i in face),
            "Invalid zero-based triangle",
        )
        a, b, c = (vertices[i] for i in face)
        u, v = ([y - x for x, y in zip(a, p)] for p in [b, c])
        area = math.hypot(*(u[i] * v[i - 1] - u[i - 1] * v[i] for i in range(3)))
        require(math.isfinite(area) and area > 0, "Degenerate face")
    options = {"color": "#70A5BC", "flatshading": True}
    if "field" in spec:
        f = spec["field"]
        check_keys(f, "name unit source frame processing location values range signed")
        for k in ("name", "unit", "source", "frame", "processing"):
            label(f[k])
        require(
            isinstance(f["values"], list) and isinstance(f["range"], list) and len(f["range"]) == 2,
            "Use an array of values and a two-value range",
        )
        loc = f["location"]
        require(
            loc in ("cell", "vertex"),
            "Use explicit face or vertex values, never implicit extrapolation",
        )
        values = [number(x) for x in f["values"]]
        require(
            len(values) == (len(faces) if loc == "cell" else len(xyz)),
            "Wrong number of field values",
        )
        lower, upper = map(number, f["range"])
        require(
            lower < upper and lower <= min(values) <= max(values) <= upper,
            "Invalid or clipping range",
        )
        signed = f.get("signed", False)
        require(type(signed) is bool, "signed must be Boolean")
        require(signed or min(values) >= 0, "Declare signed values explicitly")
        require(
            not signed or lower == -upper,
            "Use symmetric zero-centred limits for this signed preview",
        )
        options = dict(
            intensity=values,
            intensitymode=loc,
            cmin=lower,
            cmax=upper,
            colorscale="RdBu_r" if signed else "Viridis",
            lighting=dict(ambient=1, diffuse=0, specular=0, fresnel=0, roughness=1),
            colorbar=dict(title=f'{f["name"]} ({f["unit"]})'),
            flatshading=True,
        )
    return vertices, faces, options


def mesh(spec, out):
    vertices, faces, options = check_mesh(spec)
    import plotly.graph_objects as go

    x, y, z = zip(*vertices)
    i, j, k = zip(*faces)
    plot = go.Figure(go.Mesh3d(x=x, y=y, z=z, i=i, j=j, k=k, **options))
    caption = "Geometry only"
    if "field" in spec:
        f = spec["field"]
        caption = f'{f["name"]} | {f["location"]} | {f["frame"]} | {f["processing"]}'
    eye = spec.get("eye", [1.25, 1.25, 1.25])
    require(isinstance(eye, list) and len(eye) == 3, "Camera needs three coordinates")
    eye = [number(a) for a in eye]
    require(math.hypot(*eye) > 0, "Camera cannot be at target")
    plot.update_layout(
        title=caption,
        template="plotly_white",
        scene=dict(
            aspectmode="data",
            camera=dict(eye=dict(zip("xyz", eye)), projection=dict(type="orthographic")),
            **{a + "axis_title": f'{a.upper()} ({spec["unit"]})' for a in "xyz"},
        ),
    )
    plot.write_html(str(out / "mesh.html"), include_plotlyjs=True, auto_open=False)
    return {
        "vertices": len(vertices),
        "triangles": len(faces),
        "display": caption,
        "eye": eye,
        "projection": "orthographic",
        "render": "interactive HTML, inspect in a WebGL browser",
    }



def choices(spec, root, out):
    """Keep each candidate tied to its original preview. Never publish a partial set."""
    import re
    from base64 import b64encode
    from html import escape
    from xml.etree import ElementTree as ET

    title = escape(label(spec["title"]))
    note = escape(label(spec["note"])) if "note" in spec else ""
    items = spec["options"]
    require(isinstance(items, list) and items, "Provide at least one figure")
    excluded = re.compile(
        r"哑铃(?:形|式)?图|^哑铃$|配对点图|双端点连线图|点[线—–-]?区间图|点须图|"
        r"\b(?:dumb[\s-]*bell|barbell)(?:[\s-]*(?:plot|chart|graph)\b|$)|"
        r"\b(?:dot|point)[\s-]*(?:and[\s-]*)?(?:whisker|interval)s?\b|\bpointrange\b",
        re.IGNORECASE,
    )
    picked = spec.get("selected", [])
    require(isinstance(picked, list), "selected must be a list of existing IDs")
    picked = [label(x) for x in picked]
    cards, sources = [], {}
    for item in items:
        check_keys(item, "id name focus limit file")
        code = label(item["id"])
        require(not any(ch in code for ch in "、,"), "Use a single ID per figure")
        require(code not in sources, f"Duplicate figure ID: {code}")
        require(
            not excluded.search(label(item["name"])),
            f"{code}: 已排除这种画法，请改用能回答原问题的其他表达。",
        )
        name, focus, limit = [escape(label(item[k])) for k in ("name", "focus", "limit")]
        path = Path(label(item["file"]))
        require(not path.is_absolute() and not path.drive, f"{code}: supply a relative preview path")
        file = root / path
        require(file.resolve().is_relative_to(root.resolve()), f"{code}: preview outside input folder")
        require(file.is_file(), f"{code}: missing preview {path}")
        raw = file.read_bytes()
        if file.suffix.lower() == ".svg":
            try:
                require(ET.fromstring(raw).tag == "{http://www.w3.org/2000/svg}svg", f"{code}: invalid SVG")
            except ET.ParseError as error:
                raise ValueError(f"{code}: invalid SVG") from error
            mime = "image/svg+xml"
        elif raw.startswith(b"\x89PNG\r\n\x1a\n"):
            mime = "image/png"
        elif raw.startswith(b"\xff\xd8\xff"):
            mime = "image/jpeg"
        else:
            raise ValueError(f"{code}: use a PNG, JPEG or standalone SVG preview")
        sources[code] = digest(raw)
        checked = " checked" if code in picked else ""
        key = escape(code)
        uri = "data:" + mime + ";base64," + b64encode(raw).decode("ascii")
        cards.append(
            f'<article><label><b>{key}</b><strong>{name}</strong>'
            f'<input type="checkbox" value="{key}"{checked}></label>'
            f'<button class="preview" aria-label="放大 {key} {name}">'
            f'<img alt="{key} {name}" src="{uri}"></button>'
            f'<p>{focus}</p><p class="trade">{limit}</p></article>'
        )
    require(set(picked) <= set(sources), "Unknown ID in selected")
    fields = {"CARDS": "\n".join(cards), "TITLE": title, "NOTE": note}
    page = re.sub(r"@@(\w+)@@", lambda m: fields[m[1]], CHOICES_PAGE)
    (out / "choices.html").write_bytes(page.encode("utf-8"))
    return {"previews": sources, "selected": picked}


CHOICES_PAGE = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>@@TITLE@@</title>
<style>
:root{--ink:#152e44;--muted:#4e6475;--line:#d2dde4;--accent:#00665d}
*{box-sizing:border-box}
body{margin:0 auto;color:var(--ink);font:15px/1.55 "Segoe UI","Noto Sans SC","Microsoft YaHei",sans-serif;background:#f3f6f8;max-width:1780px;padding:16px clamp(14px,2.4vw,48px) 32px}
h1,p{margin:0}h1{font-size:clamp(21px,2vw,30px);font-weight:700}
header p,.trade{color:var(--muted)}header p{margin-top:3px}
button{background:white;border:1px solid #b7c9d4;border-radius:5px;color:var(--ink);padding:5px 13px;font:inherit;cursor:pointer;min-height:36px}
button:hover{border-color:var(--accent);color:var(--accent)}
button:disabled{opacity:.48;cursor:default}
:focus-visible{outline:3px solid #c7660a;outline-offset:2px}
nav,.tools,label,.switch,dialog header{display:flex;align-items:center;gap:9px}
nav{position:sticky;top:0;background:#f3f6f8;z-index:1;justify-content:space-between;flex-wrap:wrap;padding:13px 0}
.switch button[aria-pressed=true],#copy{background:var(--ink);border-color:var(--ink);color:white}
#copy{background:var(--accent);border-color:var(--accent)}
#codes{font-weight:600;user-select:all;color:var(--accent);overflow-wrap:anywhere}
#status{font-size:14px;color:var(--muted)}
.switch,.tools{flex-wrap:wrap}
main{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,275px),1fr));gap:14px}
main.compare{grid-template-columns:repeat(auto-fit,minmax(min(100%,490px),1fr))}
article{min-width:0;display:flex;flex-direction:column;padding:11px 13px 13px;background:white;border:1px solid var(--line);border-radius:8px}
article:has(input:checked){border-color:var(--accent);box-shadow:inset 0 0 0 1px var(--accent)}
label{cursor:pointer;font-size:16px;padding:1px 0 7px}
label b{background:#e5edf4;color:#264963;padding:0 7px;min-width:27px;text-align:center;border-radius:4px}
label:has(input:checked) b{background:var(--accent);color:white}
input{accent-color:var(--accent);height:19px;width:19px;margin:0 0 0 auto;flex-shrink:0;cursor:pointer}
.preview{padding:6px 0;border:0;border-radius:0;width:100%;margin:auto 0 7px;cursor:zoom-in}
.preview:hover{outline:1px solid var(--line)}
.preview img{display:block;width:100%;height:clamp(168px,21vh,245px);object-fit:contain}
.compare img{height:auto;max-height:70vh}
article p{font-size:14px}article .trade{font-size:13px;margin-top:3px}
dialog{border:none;padding:0;border-radius:10px;width:min(96vw,1500px);max-width:none;max-height:96vh;color:var(--ink)}
dialog[open]{display:flex;flex-direction:column}
dialog::backdrop{background:rgb(15 32 47/.56)}
dialog header{flex-wrap:wrap;padding:10px 16px;border-bottom:1px solid var(--line)}
#name{margin-right:auto;font-size:17px}
#viewer{min-height:0;overflow:auto;padding:12px;text-align:center}
#viewer img{display:block;width:100%;max-height:74vh;object-fit:contain;cursor:zoom-in}
#viewer.zoom img{width:max(155%,1080px);max-height:none;cursor:zoom-out}
dialog p{padding:8px 16px 13px}
[hidden]{display:none!important}
@media(max-width:800px){nav{position:static}label{font-size:15px}#name{flex-basis:100%}dialog button,nav button{padding:5px 9px}.tools{gap:7px}}
@media(max-width:585px){.preview img{height:auto;max-height:45vh}.trade{font-size:14px}}
@media print{body{padding:0;background:white}nav,dialog[open],input{display:none}main,main.compare{grid-template-columns:1fr 1fr}article{break-inside:avoid}.preview img{height:49mm}}
</style></head><body>
<header><h1>@@TITLE@@</h1><p>@@NOTE@@</p></header>
<nav aria-label="选图"><div class="switch"><button id="all" aria-pressed="true">全部方案</button>
<button id="compare" aria-pressed="false">对照已选</button><span id="status" role="status">点图放大，勾选可对比</span></div>
<div class="tools"><span id="codes"></span><button id="clear">清空</button><button id="copy">复制编号</button></div></nav>
<main>@@CARDS@@</main>
<dialog aria-labelledby="name"><header><strong id="name"></strong><button id="prev">上一张</button>
<button id="next">下一张</button><button id="pick"></button><button id="close">关闭</button></header>
<div id="viewer"><img alt=""></div><p id="detail"></p></dialog>
<script>
const $=id=>document.getElementById(id);
const grid=document.querySelector('main'), modal=document.querySelector('dialog');
const cards=[...grid.children], box=card=>card.querySelector('input');
let current, comparison=false, visible=cards;
function refresh(){
 const chosen=cards.filter(c=>box(c).checked);
 if(!chosen.length)comparison=false;
 visible=comparison?chosen:cards;
 for(const c of cards)c.hidden=comparison&&!box(c).checked;
 grid.classList.toggle('compare',comparison);
 $('all').textContent='全部方案 ('+cards.length+')';
 $('all').setAttribute('aria-pressed',!comparison);
 $('compare').setAttribute('aria-pressed',comparison);
 $('compare').textContent='对照已选 ('+chosen.length+')';
 $('compare').disabled=$('copy').disabled=$('clear').disabled=!chosen.length;
 $('codes').textContent=chosen.map(c=>box(c).value).join('、');
 $('status').textContent=comparison?'点图查看细节':'点图放大，勾选可对比';
}
function show(c){
 current=c;
 const source=c.querySelector('img'), img=$('viewer').querySelector('img');
 $('name').textContent=img.alt=source.alt;img.src=source.src;
 $('viewer').classList.remove('zoom');$('viewer').scrollTo(0,0);
 $('pick').textContent=box(c).checked?'取消选择':'选中这张';
 $('prev').disabled=$('next').disabled=visible.length<2;
 $('detail').textContent=[...c.querySelectorAll('p')].map(p=>p.textContent).join(' ');
 if(!modal.open)modal.showModal();
}
function step(i){show(visible[(visible.indexOf(current)+i+visible.length)%visible.length])}
grid.onchange=refresh;
cards.forEach(c=>{
 c.querySelector('button').onclick=()=>show(c);
 const img=c.querySelector('img');
 function failed(){img.alt='预览无法显示，请重新导出 '+box(c).value;img.parentElement.disabled=true;}
 img.onerror=failed;if(img.complete&&!img.naturalWidth)failed();
});
$('all').onclick=()=>{comparison=false;refresh();window.scrollTo(0,0)};
$('compare').onclick=()=>{comparison=true;refresh();window.scrollTo(0,0)};
$('clear').onclick=()=>{for(const c of cards)box(c).checked=false;refresh()};
$('copy').onclick=async()=>{
 try{await navigator.clipboard.writeText($('codes').textContent);$('status').textContent='编号已复制'}
 catch{const r=document.createRange();r.selectNodeContents($('codes'));const s=getSelection();s.removeAllRanges();s.addRange(r);$('status').textContent='已选中编号，请手动复制'}
};
$('close').onclick=()=>modal.close();
$('viewer').onclick=()=>$('viewer').classList.toggle('zoom');
$('pick').onclick=()=>{
 box(current).checked=!box(current).checked;
 refresh();if(current.hidden)modal.close();else show(current);
};
$('prev').onclick=()=>step(-1);$('next').onclick=()=>step(1);
modal.onkeydown=e=>{if(e.key==='ArrowLeft')step(-1);if(e.key==='ArrowRight')step(1)};
refresh();
</script></body></html>
"""



def unique(pairs):
    result = {}
    for k, v in pairs:
        require(k not in result, f"Duplicate key: {k}")
        result[k] = v
    return result


def build(source, target):
    raw = source.read_bytes()
    spec = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique)
    require(isinstance(spec, dict), "Expected a JSON object")
    kind = spec["kind"]
    inputs = {
        "xy": "csv x y group x_unit y_unit x_title y_title mark width_mm height_mm identity font",
        "flow": "nodes edges start decisions font width_mm",
        "mindmap": "nodes edges start font width_mm",
        "mesh": "vertices triangles unit field eye",
        "choices": "title note selected options",
    }
    require(isinstance(kind, str) and kind in inputs, "Unknown kind")
    check_keys(spec, "kind " + inputs[kind])
    require(not target.exists(), "Use a new output directory")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        out = Path(temp) / "output"
        out.mkdir()
        if kind == "xy":
            info = xy(spec, source.parent, out)
        elif kind == "mesh":
            info = mesh(spec, out)
        elif kind == "choices":
            info = choices(spec, source.parent, out)
        else:
            info = diagram(spec, out)
        result = {
            "kind": kind,
            "spec_sha256": digest(raw),
            **info,
            "outputs": {p.name: digest(p.read_bytes()) for p in sorted(out.iterdir())},
            "human_visual_review": "pending",
            "scientific_review": "pending",
        }
        (out / "receipt.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        out.rename(target)
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    try:
        print(json.dumps(build(args.source, args.output), ensure_ascii=False, indent=2))
    except (
        OSError,
        ImportError,
        ValueError,
        TypeError,
        KeyError,
        OverflowError,
        subprocess.SubprocessError,
        Warning,
    ) as error:
        sys.exit(f"{type(error).__name__}: {error}")
