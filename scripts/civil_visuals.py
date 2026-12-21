#!/usr/bin/env python3
"""Build a civil-engineering plot, diagram or mesh preview from a local JSON specification."""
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


def styles(font):
    return {
        "font.family": [font, "DejaVu Sans"] if font else "DejaVu Sans",
        "font.size": 9,
        "axes.spines.top": False,
        "axes.spines.right": False,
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


def xy(spec, root, out):
    raw = (root / spec["csv"]).read_bytes()
    groups = series(spec, raw)
    kind = spec.get("mark", "line")
    require(kind in ("line", "point"), "mark must be line or point")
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
    with mpl.rc_context(styles(font)), warnings.catch_warnings():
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
            marks = marker_positions(points, kind)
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
        if "group" in spec:
            ax.legend(
                frameon=False,
                ncol=ncol,
                loc="lower center",
                columnspacing=1,
                handletextpad=0.5,
                handlelength=1.9,
                borderaxespad=0.20,
                bbox_to_anchor=(0.5, 1.01),
                fontsize=8,
            )
        issues = geometry(fig)
        if issues:
            ax.xaxis.set_major_locator(MaxNLocator(nbins=3))
            ax.yaxis.set_major_locator(MaxNLocator(nbins=3 if identity else 4))
            issues = geometry(fig)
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
            width_mm=width, height_mm=height, font=font, legend_columns=ncol, legend_lines=lines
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
