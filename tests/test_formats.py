"""Synthetic bibliographic records. Never contact remote services."""
import json

import pytest

from python.endo import formats


ARTICLE = {"type": "article-journal", "id": "alpha", "title": "A & B: 10% 增加",
           "author": [{"family": "Lee", "given": "N."}, {"literal": "A and B Study Group"}],
           "issued": {"date-parts": [[2024, 2, 29]]}, "container-title": "Example Data",
           "abstract": "Synthetic metadata", "volume": "3", "issue": "1", "page": "1-5",
           "DOI": "10.1234/test_1", "PMID": "12345", "URL": "https://example.invalid/a?x=1&y=2"}
BOOK = {"type": "book", "id": "beta", "title": "Second record"}


@pytest.mark.parametrize("kind", ["csl", "ris", "bibtex", "endnote"])
def test_interchange(kind):
    records = [ARTICLE, BOOK]
    encoded = formats.serialize(kind, records)
    assert formats.parse(kind, "\ufeff" + encoded) == records
    assert formats.serialize(kind, formats.parse(kind, encoded)) == encoded


def test_zotero_csl_and_citations():
    zotero = dict(ARTICLE, id=12, DOI="https://doi.org/10.1234/test_1", note="private note",
                  attachment="file:///private.pdf")
    item, = formats.parse("csl", json.dumps(zotero))
    assert item == dict(ARTICLE, id="12")
    for style in ("author-year", "numeric"):
        citation = formats.citation(item, style)
        assert all(v in citation for v in ("Lee", "2024", "A & B", ARTICLE["DOI"], ARTICLE["PMID"]))
        assert "\n" not in citation and len(citation) <= 2000 and not citation.startswith("1")
        assert ("(2024)" in citation) == (style == "author-year")
    with pytest.raises(ValueError):
        formats.citation(item, "custom")
    with pytest.raises(ValueError):
        formats.parse("csl", json.dumps([zotero] * 251))


def test_zotero_bibtex_literal_month_and_case_protection():
    text = r"""@article{li2024,
      title = {A {DNA} study \& analysis},
      journal = {Example},
      year = 2024,
      month = jan,
      author = {Alex Li and Smith, B.},
      pages = {5--9},
      file = {Full Text:private.pdf:application/pdf}
    }"""
    item, = formats.parse("bibtex", text)
    assert item["title"] == "A DNA study & analysis" and item["page"] == "5-9"
    assert item["author"][0] == {"family": "Li", "given": "Alex"}
    assert item["issued"]["date-parts"][0][0] == 2024
    assert "private" not in json.dumps(item)


def test_ris_variants_and_endnote_inline_style():
    ris = ("TY  - JOUR\r\nT1  - Study\r\nA1  - Doe, Q.\r\nJF  - Journal\r\nY1  - 2020///\r\n"
           "N2  - Line one\r\n   line two\r\nAN  - PMID: 123\r\nER  -\r\n")
    xml = """<xml><records><record><ref-type name="Journal Article">17</ref-type>
    <contributors><authors><author>Doe, Q.</author></authors></contributors>
    <titles><title><style>Study</style></title></titles><periodical><full-title>Journal</full-title></periodical>
    <dates><year>2020</year></dates><abstract>Line <style>one</style> line two</abstract>
    <accession-num>123</accession-num></record></records></xml>"""
    item, = formats.parse("endnote", xml)
    assert item["abstract"] == "Line one line two" and item["PMID"] == "123"
    assert formats.parse("ris", ris) == [item]


@pytest.mark.parametrize("kind,value", [
    ("bibtex", r"@article{a,title={\input{local}}}"),
    ("bibtex", '@string{a = "title"}\n@article{a, title=a}'),
    ("bibtex", '@preamble{"arbitrary"}\n@article{a,title={Title}}'),
    ("bibtex", '@article{a,title=unknown}'),
    ("bibtex", '@article{a,title={line} # {two}}'),
    ("bibtex", '@article{a,title={' + '{' * 20 + 'text' + '}' * 20 + '}}'),
    ("ris", "TY  - JOUR\nTI  - Good\nER  -\nTY  - JOUR\nTI  - Incomplete"),
    ("endnote", '<!DOCTYPE xml [<!ENTITY x SYSTEM "file:///private">]><xml><records><record>'
                '<titles><title>&x;</title></titles></record></records></xml>'),
    ("csl", '{"title":"[[1:metric]]"}'),
    ("csl", '{"title":"Study","URL":"javascript:bad"}'),
    ("csl", '{"title":"Study","issued":{"date-parts":[[2023,2,29]]}}'),
    ("csl", '{"title":"Study","author":[{}]}'),
    ("csl", '{"type":"article"}'),
    pytest.param("csl", "x" * 1048577, id="oversize-csl"),
    ("unknown", "{}"),
])
def test_invalid_or_active_input(kind, value):
    with pytest.raises(ValueError):
        formats.parse(kind, value)


def test_plaintext_and_bibtex_output_guards():
    malicious = dict(ARTICLE, title="First line\nER  -\nTY  - JOUR\nTI  - Second")
    ris = formats.serialize("ris", [malicious])
    assert len(formats.parse("ris", ris)) == 1
    with pytest.raises(ValueError):
        formats.serialize("bibtex", [dict(ARTICLE, title=r"evil}\input{file}")])
    with pytest.raises(ValueError):
        formats.citation(dict(ARTICLE, title="[[2:metric]]"), "numeric")
