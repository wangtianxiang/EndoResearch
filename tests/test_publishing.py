import base64
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED

from docx import Document
from PIL import Image
from pptx import Presentation
import pytest

from python.endo.publishing import export, read_docx


def _package(**files):
    raw = BytesIO()
    with ZipFile(raw, "w", ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        for key, data in files.items():
            archive.writestr(key, data)
    return base64.b64encode(raw.getvalue()).decode()


BODY = ('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:body><w:p><w:r><w:t>Hello</w:t><w:tab/><w:t>世界</w:t></w:r></w:p></w:body></w:document>')


def test_extract_safe_body_only():
    plain = {"word/document.xml": BODY}
    assert read_docx(_package(**plain)) == "Hello\t世界"
    for name, value in [
        ("word/vbaProject.bin", b"macro"),
        ("word/embeddings/oleObject.bin", b"ole"),
        ("word/_rels/document.xml.rels", '<Relationships><Relationship TargetMode="External" '
                                         'Target="file:///synthetic"/></Relationships>'),
        ("word/document.xml", '<!DOCTYPE root [<!ENTITY x "x">]>' + BODY),
        ("word/document.xml", BODY.replace("Hello", "x" * 100001)),
        ("../name", "unsafe"), ("word/large", b" " * (8 * 1024**2)),
    ]:
        with pytest.raises(ValueError):
            read_docx(_package(**{**plain, name: value}))
    for content in ("not a zip", "X" * 1398105, {}, ""):
        with pytest.raises(ValueError):
            read_docx(content)


@pytest.mark.parametrize("language", ["zh", "en"])
def test_export_round_trip(tmp_path, language):
    png = BytesIO()
    Image.new("RGB", (450, 300), "#08796f").save(png, "PNG")
    text = "研究结果和证据  Assessment of the results. " * 65 + "END"
    doc = dict(title="胰岛素 / Insulin", language=language, version=2,
               sections=[dict(heading="结果 Results", text=text), dict(heading="Safety", text="<script>")],
               tables=[dict(caption="样本 summary", headers=["ID", "FC", "p", "q", "a", "b", "c"],
                            rows=[[str(i), "2.5", "0.1234", "0.145", "A", "B", f"last{i}"]
                                  for i in range(17)])],
               figures=[dict(caption="图例 Caption", png=base64.b64encode(png.getvalue()).decode())],
               warnings=["待复核 Review"], references=["Author 2026"])
    dest = tmp_path / "package"
    files = export(doc, dest)
    assert set(files) == {"report.docx", "report.md", "report.html", "slides.pptx", "report.pdf",
                          "figure-01.png"}
    assert (dest / "report.pdf").read_bytes().startswith(b"%PDF")
    body = read_docx(base64.b64encode((dest / "report.docx").read_bytes()).decode())
    assert text in body and len(Document(dest / "report.docx").inline_shapes) == 1
    web = (dest / "report.html").read_text(encoding="utf-8")
    markdown = (dest / "report.md").read_text(encoding="utf-8")
    assert "<script>" not in web + markdown
    assert "data:image/png;base64," in web and "figure-01.png" in markdown
    deck = Presentation(dest / "slides.pptx")
    slides = []
    pictures = 0
    for slide in deck.slides:
        for shape in slide.shapes:
            if shape.has_text_frame:
                slides.append(shape.text)
            if shape.has_table:
                slides.extend(cell.text for cell in shape.table.iter_cells())
            if shape.shape_type == 13:
                pictures += 1
    assert pictures == 1
    for output in (body, web, markdown, " ".join(slides)):
        for token in ("胰岛素", "END", "last16", "Author 2026", "Review", "Caption"):
            assert token in output
    with pytest.raises(ValueError):
        export(doc, dest)
