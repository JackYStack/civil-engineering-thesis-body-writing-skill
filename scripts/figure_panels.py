"""Place independent illustrations and editable subcaptions in a Word manuscript.

The author supplies the total caption as ordinary paragraphs after the returned
table. Imports are local so the rest of the skill works without python-docx.
"""
from io import BytesIO
from math import isfinite, lcm
from pathlib import Path
from string import ascii_lowercase


def _word(tag, **values):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    node = OxmlElement("w:" + tag)
    for k, v in values.items():
        node.set(qn("w:" + k), str(v))
    return node


def _positive(value):
    return (
        isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value) and value > 0
    )


def _prepare(rows, root, width_mm, gap_mm, load):
    from docx.image.image import Image

    if not isinstance(rows, list) or not rows or not all(isinstance(r, list) and r for r in rows):
        raise ValueError("Specify a nonempty list of panel rows.")
    if sum(map(len, rows)) > len(ascii_lowercase):
        raise ValueError("Use distinct figure groups for more than 26 panels.")
    if not _positive(width_mm) or not _positive(gap_mm):
        raise ValueError("Use positive finite dimensions in mm.")
    root = Path(root).resolve()
    result, used = [], set()
    for row in rows:
        items = []
        slot = width_mm / len(row)
        for item in row:
            if not isinstance(item, dict) or set(item) - {"file", "name", "width_mm", "alt"}:
                raise ValueError("Supported panel fields are file, name, width_mm and alt.")
            for field in ("file", "name", "alt"):
                if field == "alt" and field not in item:
                    continue
                text = item.get(field)
                if not isinstance(text, str) or not text.strip() or any(ord(c) < 32 for c in text):
                    raise ValueError(f"Invalid panel {field}.")
            path = (root / item["file"]).resolve()
            if not path.is_relative_to(root) or path in used:
                raise ValueError("Supply a separate picture from the panel folder for each cell.")
            used.add(path)
            available = slot - (gap_mm if len(row) > 1 else 0)
            width = item.get("width_mm", available)
            if not _positive(width) or width > available + 1e-6:
                raise ValueError(f"Panel does not fit a {available:g} mm slot.")
            raw = load(path)
            Image.from_blob(raw)  # Check every image before changing the document.
            items.append((raw, width, item["name"].strip(), item.get("alt", "")))
        result.append(items)
    return result


def add_panel_table(doc, figure, rows, root, *, width_mm, gap_mm=2, caption_pt=9, load=Path.read_bytes):
    """Insert one borderless group. Each input row produces a picture row and a text row."""
    from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Mm, Pt

    if not isinstance(figure, str) or not figure.strip() or not _positive(caption_pt):
        raise ValueError("Supply the parent figure number and positive caption size.")
    content = _prepare(rows, root, width_mm, gap_mm, load)
    section = doc.sections[-1]
    if section.page_width and Mm(width_mm) > section.page_width - (section.left_margin or 0) - (
        section.right_margin or 0
    ):
        raise ValueError("The figure exceeds the manuscript text width.")
    grid = lcm(*(len(row) for row in content))
    if grid > 63:
        raise ValueError("Use fewer distinct column counts in the same Word figure.")
    table = doc.add_table(rows=2 * len(content), cols=grid)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    props = table._tbl.tblPr
    w = props.find(qn("w:tblW"))
    w.set(qn("w:type"), "dxa")
    w.set(qn("w:w"), str(Mm(width_mm).twips))
    borders = _word("tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        borders.append(_word(side, val="nil"))
    props.insert_element_before(borders, "w:tblLayout", "w:tblLook")
    margins = _word("tblCellMar")
    for side in ("top", "left", "bottom", "right"):
        margins.append(_word(side, w=0, type="dxa"))
    props.insert_element_before(margins, "w:tblLook")
    for col in table.columns:
        col.width = Mm(width_mm / grid)
    for row in table.rows:
        row._tr.get_or_add_trPr().append(_word("cantSplit"))
        for cell in row.cells:
            cell.width = Mm(width_mm / grid)

    def center(row_no, start, count, picture):
        cell = table.cell(row_no, start)
        if count > 1:
            cell = cell.merge(table.cell(row_no, start + count - 1))
        cell.vertical_alignment = (
            WD_CELL_VERTICAL_ALIGNMENT.BOTTOM if picture else WD_CELL_VERTICAL_ALIGNMENT.TOP
        )
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        fmt = p.paragraph_format
        fmt.first_line_indent = fmt.left_indent = fmt.right_indent = Pt(0)
        fmt.line_spacing = 1.0
        fmt.keep_together = fmt.keep_with_next = True
        fmt.space_before = Pt(0 if picture else 2)
        fmt.space_after = Pt(0 if picture else 4)
        pr = p._p.get_or_add_pPr()
        pr.insert_element_before(_word("snapToGrid", val="0"), "w:spacing", "w:ind", "w:jc")
        return p

    labels = iter(ascii_lowercase)
    for r, row in enumerate(content):
        span = grid // len(row)
        for c, (raw, width, name, alt) in enumerate(row):
            label = "(" + next(labels) + ")"
            image = center(2 * r, c * span, span, True)
            run = image.add_run()
            run.font.size = Pt(1)
            inline = run.add_picture(BytesIO(raw), width=Mm(width))._inline
            inline.docPr.set("name", f"Fig. {figure}{label}")
            inline.docPr.set("descr", alt or name)
            sub = center(2 * r + 1, c * span, span, False)
            run = sub.add_run(f"{label} {name}")
            run.font.name = "Times New Roman"
            run.font.size = Pt(caption_pt)
            run._r.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "宋体")
    return table
