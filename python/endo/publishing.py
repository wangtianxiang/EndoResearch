"""Local report outputs. The DOCX importer extracts plain body text only."""
import base64
from html import escape
from io import BytesIO
import os
from pathlib import Path
import re
import unicodedata
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from defusedxml import ElementTree as xml


def _body(archive):
    entries = archive.infolist()
    names = {entry.filename.casefold() for entry in entries}
    if (len(entries) > 256 or len(entries) != len(names)
            or sum(e.file_size for e in entries) > 8 * 1024**2):
        raise ValueError
    for entry in entries:
        path = entry.filename.casefold()
        if (entry.compress_type not in (ZIP_STORED, ZIP_DEFLATED) or entry.flag_bits & 1
                or path.startswith("/") or "\\" in path or ".." in path.split("/")
                or "vbaproject" in path or path.startswith(("word/embeddings/", "word/activex/"))):
            raise ValueError
        if path.endswith(".rels") or path == "[content_types].xml":
            root = xml.fromstring(archive.read(entry), forbid_dtd=True)
            for node in root:
                kind = node.get("ContentType", "").lower()
                target = node.get("Target", "").strip()
                if ("macroenabled" in kind or "vba" in kind or "activex" in kind
                        or node.get("TargetMode", "").lower() == "external"
                        or ":" in target or target.startswith(("//", "\\"))):
                    raise ValueError
    if "[content_types].xml" not in names:
        raise ValueError
    # Never extract ZIP entries, follow relationships or interpret field instructions.
    word = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    root = xml.fromstring(archive.read("word/document.xml"), forbid_dtd=True)
    if root.tag != word + "document":
        raise ValueError
    chunks = []
    for node in root.find(word + "body").iter():
        if node.tag in (word + "p", word + "br", word + "cr"):
            chunks.append("\n")
        elif node.tag == word + "t":
            chunks.append(node.text or "")
        elif node.tag == word + "tab":
            chunks.append("\t")
        elif node.tag in (word + "altChunk", word + "object"):
            raise ValueError
    text = "".join(chunks).strip()
    if not text or len(text) > 100000:
        raise ValueError
    return text


def read_docx(content):
    try:
        if not isinstance(content, str) or len(content) > 1398104:
            raise ValueError
        raw = base64.b64decode(content, validate=True)
        if len(raw) > 1024**2:
            raise ValueError
        with ZipFile(BytesIO(raw)) as archive:
            return _body(archive)
    except Exception:
        raise ValueError("请提供不含宏、嵌入对象或外部链接的 DOCX。文件上限 1 MiB，正文上限 10 万字。") from None


INK, TEAL, PALE = "19364B", "076B66", "EAF4F3"


def _blocks(doc):
    zh = doc["language"] == "zh"
    yield "title", doc["title"]
    state = "草稿 · 版本 " if zh else "Draft · Version "
    yield "meta", "EndoResearch   /   " + state + str(doc["version"])
    if doc.get("profile", {}).get("journal"):
        yield "meta", ("拟投 · " if zh else "Target · ") + doc["profile"]["journal"]
    for section in doc["sections"]:
        yield "heading", section["heading"]
        yield "text", section["text"]
    for i, table in enumerate(doc["tables"], 1):
        yield "caption", ("表 " if zh else "Table ") + str(i) + "   " + table["caption"]
        yield "table", [table["headers"], *table["rows"]]
    for i, figure in enumerate(doc["figures"], 1):
        from PIL import Image
        raw = base64.b64decode(figure["png"], validate=True)
        with Image.open(BytesIO(raw), formats=["PNG"]) as image:
            width, height = image.size
            if width * height > 16000000:
                raise ValueError
            image.verify()
        yield "image", (raw, width, height, f"figure-{i:02}.png")
        yield "caption", ("图 " if zh else "Figure ") + str(i) + "   " + figure["caption"]
    for key, heading in (("warnings", "注意事项" if zh else "Cautions"),
                         ("references", "参考文献" if zh else "References")):
        if doc[key]:
            yield "heading", heading
            for i, item in enumerate(doc[key], 1):
                yield "text", (f"[{i}] " if key == "references" and doc.get("profile",{}).get("style") != "author-year" else "• ") + item


def _web(doc, blocks, dest):
    def md(text):
        return re.sub(r"([\\`*_{}\[\]()#+.!|~>-])", r"\\\1", escape(text)).replace("\n", "<br>")

    def html(text):
        return escape(text).replace("\n", "<br>")

    source = [f'<!doctype html><html lang="{doc["language"]}"><meta charset="utf-8">',
              '<meta name="viewport" content="width=device-width,initial-scale=1">',
              '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
              'img-src data:; style-src \'unsafe-inline\'">',
              f'<title>{escape(doc["title"])}</title>',
              f"""<style>body{{margin:auto;padding:4vw;max-width:56rem;color:#{INK};
                 font:17px/1.7 system-ui,sans-serif;overflow-wrap:anywhere}}
                 h2,strong{{color:#{TEAL}}}img{{max-width:100%;max-height:70vh}}
                 div{{overflow:auto}}table{{border-collapse:collapse;width:100%}}
                 th,td{{text-align:left;padding:.5rem;min-width:5rem}}
                 tr:nth-child(odd){{background:#{PALE}}}th{{background:#{INK};color:white}}
                 </style><body>"""]
    markdown = []
    for kind, item in blocks:
        if kind == "table":
            lines = ["| " + " | ".join(map(md, row)) + " |" for row in item]
            lines.insert(1, "|" + "---|" * len(item[0]))
            markdown.append("\n".join(lines))
            source.append("<div><table>")
            for i, row in enumerate(item):
                tag = "td" if i else "th"
                source.append("<tr>" + "".join(f"<{tag}>{html(c)}</{tag}>" for c in row) + "</tr>")
            source.append("</table></div>")
        elif kind == "image":
            raw, _, _, name = item
            (dest / name).write_bytes(raw)
            markdown.append(f"![{name}]({name})")
            source.append(f'<img alt="{name}" src="data:image/png;base64,{base64.b64encode(raw).decode()}">')
        else:
            tag = {"title": "h1", "heading": "h2", "caption": "strong", "meta": "small"}.get(kind, "p")
            source.append(f"<{tag}>{html(item)}</{tag}>")
            markdown.append({"title": "# ", "heading": "## "}.get(kind, "") + md(item))
    (dest / "report.html").write_text("\n".join(source + ["</body></html>"]), encoding="utf-8")
    (dest / "report.md").write_text("\n\n".join(markdown), encoding="utf-8")


def _fit(width, height, x, y):
    factor = min(x / width, y / height)
    return int(width * factor), int(height * factor)


def _panels(rows):
    # Repeat the identifying column in every horizontal panel of a wide table.
    for i in range(1, max(2, len(rows[0])), 5):
        yield [[row[0], *row[i:i+5]] for row in rows]


def _word(blocks, dest, profile):
    from docx import Document
    from docx.shared import Inches, Pt, RGBColor
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement

    document = Document()
    for style, color in (("Normal", INK), ("Title", INK), ("Heading 1", TEAL), ("Caption", TEAL)):
        fmt = document.styles[style]
        fmt.font.name = profile.get("font","Calibri")
        fmt.font.color.rgb = RGBColor.from_string(color)
        fmt.element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    document.styles["Normal"].font.size = Pt(profile.get("size",11))
    document.styles["Normal"].paragraph_format.line_spacing = float(profile.get("spacing",1.15))
    for kind, value in blocks:
        if kind == "table":
            for panel in _panels(value):
                table = document.add_table(rows=0, cols=len(panel[0]), style="Light Shading Accent 1")
                for i, cells in enumerate(panel):
                    row = table.add_row()
                    if i == 0:
                        row._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
                    for cell, text in zip(row.cells, cells):
                        cell.text = text
                document.add_paragraph()
        elif kind == "image":
            raw, w, h, _ = value
            document.add_picture(BytesIO(raw), *_fit(w, h, Inches(5.9), Inches(6.2)))
            document.paragraphs[-1].alignment = 1
            document.paragraphs[-1].paragraph_format.keep_with_next = True
        else:
            style = {"title": "Title", "heading": "Heading 1", "caption": "Caption"}.get(kind)
            document.add_paragraph(value, style=style)
    document.save(dest / "report.docx")


def _font():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfbase.ttfonts import TTFont, TTFError

    if os.name == "nt":
        file = Path(os.environ.get("SystemRoot", "C:/Windows")) / "Fonts" / "simsun.ttc"
        if file.is_file():
            try:
                pdfmetrics.registerFont(TTFont("SimSun", str(file)))
                return "SimSun"
            except (OSError, TTFError):
                pass
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    return "STSong-Light"


def _pdf(doc, blocks, dest):
    from reportlab.lib.colors import HexColor
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Table, Image, Spacer

    font = _font()
    path = dest / "report.pdf"
    report = SimpleDocTemplate(str(path), pagesize=A4, title=doc["title"], author="EndoResearch",
                               leftMargin=48, rightMargin=48, topMargin=50, bottomMargin=56)

    def paragraph(text, size=11, tint=INK, gap=8):
        style = ParagraphStyle("Report", fontName=font, fontSize=size, leading=size * 1.5,
                               wordWrap="CJK", textColor=HexColor("#" + tint), spaceAfter=gap)
        return Paragraph(escape(text).replace("\n", "<br/>"), style)

    def footer(canvas, template):
        canvas.saveState()
        canvas.setFont(font, 9)
        canvas.setFillColor(HexColor("#" + TEAL))
        canvas.drawString(54, 32, f'EndoResearch    /    v{doc["version"]}')
        canvas.drawRightString(A4[0] - 54, 32, str(template.page))
        canvas.restoreState()

    flow = []
    for kind, item in blocks:
        if kind == "table":
            for rows in _panels(item):
                data = [[paragraph(c, 9, INK if i else "FFFFFF", 0) for c in row]
                        for i, row in enumerate(rows)]
                flow.append(Table(data, colWidths=[485 / len(data[0])] * len(data[0]),
                                  repeatRows=1, splitInRow=1, style=[
                                      ("BACKGROUND", (0, 0), (-1, 0), HexColor("#" + TEAL)),
                                      ("ROWBACKGROUNDS", (0, 1), (-1, -1),
                                       [HexColor("#" + PALE), HexColor("#FFFFFF")]),
                                      ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                      ("TOPPADDING", (0, 0), (-1, -1), 5),
                                      ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
                flow.append(Spacer(1, 12))
        elif kind == "image":
            raw, width, height, _ = item
            flow.append(Image(BytesIO(raw), *_fit(width, height, 480, 545)))
            flow[-1].keepWithNext = True
        else:
            size = {"title": 23, "heading": 16, "caption": 10, "meta": 9}.get(kind, 11)
            flow.append(paragraph(item, size, INK if kind in ("title", "text") else TEAL))
            if kind in ("title", "heading") or kind == "caption" and item.startswith(("表 ", "Table ")):
                flow[-1].keepWithNext = True
    report.build(flow, onFirstPage=footer, onLaterPages=footer)


def _lines(text, capacity):
    """Wrap by estimated em width, reserving extra space for wide glyphs."""
    lines = []
    for paragraph in text.expandtabs(4).split("\n"):
        line, used = "", 0
        for token in re.findall(r"[A-Za-z0-9_./-]+|.", paragraph):
            widths = [1.08 if unicodedata.east_asian_width(c) in "FW" or c in "WMwm@%"
                      else .78 if c.isupper() else .61 for c in token]
            if line and used + sum(widths) > capacity:
                lines.append(line)
                line, used = "", 0
            for char, width in zip(token, widths):
                if used + width > capacity:
                    lines.append(line)
                    line, used = "", 0
                line += char
                used += width
        lines.append(line)
    return lines


def _slides(doc, blocks, dest):
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Inches, Pt

    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(13.33), Inches(7.5)

    def label(slide, text, top, size, tint=INK, bold=False):
        height = Pt(size * 1.35 * (1 + text.count("\n")) + 8)
        box = slide.shapes.add_textbox(Inches(.65), Inches(top), Inches(12), height)
        frame = box.text_frame
        frame.word_wrap = False
        frame.auto_size = None
        frame.text = text
        for paragraph in frame.paragraphs:
            paragraph.line_spacing = Pt(size * 1.35)
            paragraph.space_after = Pt(0)
            paragraph.font.name = "Microsoft YaHei" if doc["language"] == "zh" else "Calibri"
            paragraph.font.size = Pt(size)
            paragraph.font.bold = bold
            paragraph.font.color.rgb = RGBColor.from_string(tint)

    def page(heading):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        state = "草稿" if doc["language"] == "zh" else "Draft"
        label(slide, f'EndoResearch     /     {state}   v{doc["version"]}     /     {len(deck.slides):02}',
              .16, 12, TEAL, True)
        if heading:
            label(slide, heading, .61, 23, INK, True)
        return slide

    def prose(heading, lines):
        for i in range(0, len(lines), 13):
            batch = "\n".join(lines[i:i+13])
            if batch.strip() or i == 0:
                label(page(heading), batch, 1.42, 20)

    def grid(heading, rows):
        cols = len(rows[0])
        capacity = 58 / cols
        wrapped = [[_lines(cell, capacity) for cell in row] for row in rows]
        heights = [max(map(len, row)) for row in wrapped]
        if max(heights) > 7:
            # Extremely long cells are more legible as records than a compressed table.
            for row in rows[1:] or [rows[0]]:
                prose(heading, _lines("\n".join(f"{k}    {v}" for k, v in zip(rows[0], row)), 40))
            return
        remaining = list(range(1, len(rows)))
        while True:
            batch = [0]
            used = heights[0] + 1
            while remaining and used + heights[remaining[0]] + 1 <= 18:
                used += heights[remaining[0]] + 1
                batch.append(remaining.pop(0))
            table = page(heading).shapes.add_table(len(batch), cols, Inches(.7), Inches(1.5),
                                                   Inches(12), Inches(5)).table
            for j, i in enumerate(batch):
                table.rows[j].height = Pt((heights[i] + 1) * 20)
                for k, lines in enumerate(wrapped[i]):
                    cell = table.cell(j, k)
                    cell.fill.solid()
                    bg = TEAL if not j else PALE if j % 2 else "FFFFFF"
                    cell.fill.fore_color.rgb = RGBColor.from_string(bg)
                    cell.text = "\n".join(lines)
                    cell.text_frame.word_wrap = False
                    for paragraph in cell.text_frame.paragraphs:
                        paragraph.font.size = Pt(13)
                        paragraph.font.bold = not j
                        paragraph.font.color.rgb = RGBColor.from_string("FFFFFF" if not j else INK)
                        paragraph.line_spacing = Pt(18)
                        paragraph.space_after = Pt(0)
            if not remaining:
                break

    title = _lines(doc["title"], 24)
    for i in range(0, len(title), 7):
        label(page(""), "\n".join(title[i:i+7]), 1.5, 32, INK, True)
    heading, pending = "", []
    for i, (kind, value) in enumerate(blocks):
        if kind in ("title", "meta"):
            continue
        if kind == "text":
            pending += _lines(value, 40) + [""]
            continue
        if pending:
            prose(heading, pending[:-1])
            pending = []
        if kind in ("heading", "caption"):
            if kind == "caption" and blocks[i - 1][0] == "image":
                continue
            lines = _lines(value, 34)
            heading = lines[0]
            if len(lines) > 1:
                prose("", lines)
        elif kind == "table":
            for panel in _panels(value):
                grid(heading, panel)
        elif kind == "image":
            raw, w, h, _ = value
            lines = _lines(blocks[i + 1][1], 34)
            slide = page(lines[0])
            width, height = _fit(w, h, Inches(12), Inches(5.8))
            slide.shapes.add_picture(BytesIO(raw), (deck.slide_width - width) // 2, Inches(1.4),
                                     width, height)
            if len(lines) > 1:
                prose("", lines)
    if pending:
        prose(heading, pending[:-1])
    deck.save(dest / "slides.pptx")


def export(doc, directory):
    """Caller stages the complete package in a fresh directory before committing."""
    dest = Path(directory)
    dest.mkdir(exist_ok=True)
    if any(dest.iterdir()):
        raise ValueError("导出目录必须为空。")
    blocks = list(_blocks(doc))
    _web(doc, blocks, dest)
    _word(blocks, dest, doc.get("profile",{}))
    _pdf(doc, blocks, dest)
    _slides(doc, blocks, dest)
    return sorted(p.name for p in dest.iterdir())
