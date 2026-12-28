"""Offline names and callouts over the final PNGs. Never mark up the manuscript originals."""
import argparse
from base64 import b64encode
from html import escape
import json
from math import hypot, isfinite
from pathlib import Path
from struct import unpack


def _text(s):
    if not isinstance(s, str) or not s.strip():
        raise ValueError("Each guide entry needs a name and a brief description.")
    return escape(s.strip(), quote=True)


def _xy(pair, width, height):
    if (
        not isinstance(pair, list)
        or len(pair) != 2
        or not all(
            type(x) in (int, float) and isfinite(x) and 0 <= x <= bound
            for x, bound in zip(pair, (width, height))
        )
    ):
        raise ValueError("Check the callout position against its own image dimensions.")
    return pair


def _sheet(data, root, index, total):
    title, ref, example = (_text(data[key]) for key in ("title", "ref", "example"))
    source = (root / data["file"]).resolve()
    if not source.is_relative_to(root):
        raise ValueError("The image must be within the guide folder.")
    raw = source.read_bytes()
    if not raw.startswith(b"\x89PNG\r\n\x1a\n") or len(raw) < 24:
        raise ValueError("Supply an exported PNG.")
    px, py = unpack(">II", raw[16:24])
    w, h = data.get("size", [px, py])
    if not (w > 0 and h > 0 and px and py and abs(px / py * h / w - 1) < 0.005):
        raise ValueError("Reference size does not match the supplied PNG.")
    scale = min(738 / w, 733 / h)
    x0, y0 = (1485 - w * scale) / 2, 522 - h * scale / 2

    def position(point):
        x, y = _xy(point, w, h)
        return x0 + x * scale, y0 + y * scale

    pins = data["items"]
    if not pins or any(i["side"] not in ("left", "right") for i in pins):
        raise ValueError("Place the names to the left or right of the illustration.")
    content = [
        f'<section id="p{index}"><svg viewBox="0 0 1485 1050" role="group" aria-label="{title}">',
        f'<text x="53" y="50" class="tag">{ref}</text>',
        f'<text x="1432" y="50" text-anchor="end" class="tag">{index:02} / {total:02}</text>',
        f'<text x="52" y="107" class="title">{title}</text>',
        '<path class="rule" d="M53 133 H1432 M53 920 H1432"/>',
        f'<image x="{x0}" y="{y0}" width="{w*scale}" height="{h*scale}" '
        f'href="data:image/png;base64,{b64encode(raw).decode()}"/>',
    ]
    # Optional cell edges belong to this explanatory layer alone.
    for a, b in data.get("guides", []):
        start, end = position(a), position(b)
        content.append(
            f'<line x1="{start[0]}" y1="{start[1]}" x2="{end[0]}" y2="{end[1]}" class="cell"/>'
        )
    n = 0
    for side in ("left", "right"):
        group = [i for i in pins if i["side"] == side]
        left = side == "left"
        if len(group) > 8:
            raise ValueError("Split dense explanations across guide pages.")
        for j, item in enumerate(group):
            n += 1
            title, desc = _text(item["name"]), _text(item["explain"])
            u, v = position(item["xy"])
            y = 210 + j * 613 / max(1, len(group) - 1) if len(group) > 1 else 512
            x = 53 if left else 1162
            start = 319 if left else 1142
            elbow = x0 - 22 if left else 1485 - x0 + 22
            path = f"M{start} {y} H{elbow:.2f}"
            a, b = elbow, y
            for bend in item.get("via", []):
                a, b = position(bend)
                path += f" L{a:.2f} {b:.2f}"
            length = hypot(a - u, b - v)
            if length < 10:
                raise ValueError("Leave space between the final bend and the target.")
            path += f" L{u+10*(a-u)/length:.2f} {v+10*(b-v)/length:.2f}"
            name = f"{ref}的{title}"
            content.append(
                f"""<g class="pin" tabindex="0" role="button" aria-label="{name}" data-name="{name}">
            <path class="under" d="{path}"/><path class="lead" d="{path}"/>
            <circle class="end" cx="{u}" cy="{v}" r="10"/>
            <text x="{x}" y="{y+7}" class="num">{n:02}</text>
            <text x="{x+44}" y="{y+7}" class="term">{title}</text>
            <text x="{x}" y="{y+40}" class="desc">{desc}</text></g>"""
            )
    content.append(
        f'<text x="53" y="990" class="tag">修改示例</text><text x="198" y="990" class="example">{example}</text></svg></section>'
    )
    return "".join(content)


def write_guide(spec, target):
    """Create one self-contained HTML. Printing displays every name, even after selection."""
    spec = Path(spec).resolve()
    pages = json.loads(spec.read_text(encoding="utf-8-sig"))
    if not isinstance(pages, list) or not pages:
        raise ValueError("Choose one or more figures for the guide.")
    nav = "".join(f'<a href="#p{j}">{_text(p["title"])}</a>' for j, p in enumerate(pages, 1))
    body = "".join(_sheet(p, spec.parent, j, len(pages)) for j, p in enumerate(pages, 1))
    with Path(target).open("x", encoding="utf8", newline="\n") as stream:
        stream.write(START + nav + MIDDLE + body + END)


START = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>科研图元素名称</title><style>
*{box-sizing:border-box}
body{margin:0;background:#e7eeef;color:#142d39;font:15px 'Microsoft YaHei','Noto Sans CJK SC',sans-serif}
header{background:white;border-bottom:1px solid #c0d4d8;position:sticky;top:0;z-index:2}
nav,.line{margin:auto;max-width:1460px;padding:10px 20px;display:flex;align-items:center;gap:16px;flex-wrap:wrap}
a{color:#095a61;text-decoration:none}a:hover,a:focus{text-decoration:underline}
.line{border-top:1px solid #e5eff1;font-size:14px}
#phrase{flex:1;min-width:176px;color:#16384b;background:#f4f8f9;border:1px solid #bfced2;padding:8px;font:inherit}
button{border:0;color:white;background:#105762;border-radius:4px;font:inherit;padding:8px 14px;cursor:pointer}
button:disabled{background:#657e86}
section{background:white;max-width:1485px;margin:18px auto;scroll-margin-top:125px;overflow:auto}
svg{display:block;width:100%;min-width:980px} text{fill:#172f3b}
.title{font-size:42px;font-weight:700}.tag,.num{font-weight:700;font-size:21px;fill:#006762}
.term{font-size:25px;font-weight:600}.desc{font-size:18px;fill:#415865}
.example{font-size:23px}.rule{stroke:#b1c7cc;stroke-width:1.4;fill:none}
.pin{cursor:pointer}.pin:focus{outline:none}.lead,.under{stroke:#168177;stroke-width:1.8;fill:none;stroke-linejoin:round}
.under{stroke:white;stroke-width:5;opacity:.85}.end{stroke:#00766b;stroke-width:2.6;fill:none}
.cell{stroke:#548f93;stroke-width:1.7;stroke-dasharray:6 6;fill:none}
@media screen{svg:has(.pin:is(:hover,:focus)) .pin:not(:hover,:focus){opacity:.23}
.pin:is(:focus,:hover) .term{fill:#aa3f0a}
.pin:is(:focus,:hover) .lead,.pin:is(:focus,:hover) .end{stroke:#b0420e;stroke-width:3.8}}
@page{size:A4 landscape;margin:0}
@media print{html,body{background:#fff}header{display:none}section{margin:0;width:296.8mm;overflow:hidden;break-inside:avoid}
section+section{break-before:page}svg{width:296.8mm;min-width:0;print-color-adjust:exact}}
</style><header><nav><strong>图形元素</strong>"""
MIDDLE = """</nav><div class="line"><label for="phrase">点选名称后，可直接补写修改要求</label>
<input id="phrase" placeholder="图号、子图和元素名称"><button id="copy" disabled>复制</button>
<span id="status" role="status" aria-live="polite"></span></div></header><main>"""
END = """</main><script>
const phrase=document.querySelector('#phrase'),copy=document.querySelector('#copy'),msg=document.querySelector('#status');
const update=()=>{copy.disabled=!phrase.value.trim();msg.textContent=''};
phrase.addEventListener('input',update);
document.querySelectorAll('.pin').forEach(p=>{
 const pick=()=>{phrase.value=p.dataset.name;update();phrase.focus({preventScroll:true});phrase.setSelectionRange(phrase.value.length,phrase.value.length)};
 p.onclick=pick;p.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();pick()}};
});
copy.onclick=async()=>{try{await navigator.clipboard.writeText(phrase.value);msg.textContent='已复制'}catch{phrase.select();msg.textContent='按 Ctrl+C 复制'}};
</script></html>"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", type=Path)
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    write_guide(args.spec, args.target)
