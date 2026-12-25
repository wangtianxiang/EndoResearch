import json

from docx import Document
import pytest

from python.endo import documents, literature, submission
from python.endo.plate_tools import Grant
from python.endo.projects import call_tool, handle


def test_lookup_is_independently_authorized(tmp_path, monkeypatch):
    seen = []
    key = handle(tmp_path, dict(op="create", title="Example"))["id"]
    request = dict(project_id=key, expected_revision=1, tool="reference_search",
                   database="pubmed", query="example", consent=True)
    monkeypatch.setattr(literature, "search", lambda *args: seen.append(args) or [{"title": "Example"}])
    allowed = Grant(key, literature=True)
    assert call_tool(tmp_path, Grant(key, True), request)["error"] == "PERMISSION_DENIED"
    assert call_tool(tmp_path, allowed, dict(request, consent=False))["error"] == "PERMISSION_DENIED"
    assert not seen
    assert call_tool(tmp_path, allowed, request)["data"]["matches"][0]["title"] == "Example"
    assert seen == [("pubmed", "example")]


def test_citations_and_submission(tmp_path):
    key = handle(tmp_path, dict(op="create", title="Example"))["id"]

    def invoke(op, **fields):
        return handle(tmp_path, dict(op="document."+op, id=key, revision=1, **fields))

    selection = dict(style="paper", language="en", method="none", sources=[dict(kind="project", run_id=key)])
    draft = invoke("preview", selection=selection)
    first = invoke("create", selection=selection, digest=draft["digest"], request_id="first")
    profile = dict(journal="Demo", guide="https://example.org", checked="2020-01-01", font="Arial",
                   size=12, spacing=2, style="author-year", max_words=1, max_abstract=0,
                   max_figures=0, max_tables=0, max_refs=0, required="Funding,Other declaration")
    record = dict(title="Example", author=[dict(family="Demo")], issued={"date-parts": [[2025]]}, PMID="123")
    entry = dict(record=record, status="abstract", locator="")
    section = dict(index=0, heading="Abstract", text="A claim [[ref:1]]", locked=True)
    changes = dict(profile=profile, library=[entry], section=section)
    second = invoke("update", **first, changes=changes, request_id="second")
    assert second["version"] == 2
    assert invoke("update", **second, changes=dict(library=[]), request_id="delete")["error"] == "CITATION_CONFLICT"
    warnings = str(invoke("check", **second)["issues"])
    assert "Full-text evidence" in warnings and "Other declaration" in warnings and "Approximate total" in warnings
    assert "library" not in invoke("get", **first)["document"]
    target = tmp_path / key / "exports" / invoke("export", **second, request_id="export")["filename"]
    word = Document(target / "report.docx")
    assert any("A claim (Demo, 2025)" in p.text for p in word.paragraphs)
    assert word.styles["Normal"].font.name == "Arial"
    assert word.styles["Normal"].paragraph_format.line_spacing == 2
    assert json.loads((target / "journal.json").read_text(encoding="utf8")) == profile
    for suffix in ("json", "ris", "bib", "xml"):
        assert (target / ("references."+suffix)).is_file()
    for items in ([entry, entry], [dict(entry, status="fulltext")], [dict(entry, record=[])]):
        with pytest.raises(ValueError):
            submission.library(items)
    for invalid in (dict(size=8), dict(max_refs=True), dict(guide="file:///tmp"), dict(checked="2099-01-01")):
        with pytest.raises(ValueError):
            submission.validate(dict(profile, **invalid))
    with pytest.raises(ValueError):
        documents.expand("[[ref:2]]", {"library": [entry]})
