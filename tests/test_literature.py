"""Offline fixtures only. All HTTP traffic is routed through MockTransport."""
import httpx
import pytest

from python.endo import credentials, literature


@pytest.fixture
def api(monkeypatch):
    monkeypatch.delenv("ENDORESEARCH_LITERATURE_NETWORK", raising=False)
    monkeypatch.setattr(credentials, "credential", lambda _: None)
    calls, replies = [], []
    client = httpx.Client

    def respond(request):
        calls.append(request)
        assert request.method == "GET" and not request.content
        assert "authorization" not in request.headers and "cookie" not in request.headers
        value = replies.pop(0)
        if isinstance(value, httpx.Response):
            return value
        return httpx.Response(200, **({"content": value} if isinstance(value, bytes) else {"json": value}))

    def isolated(**options):
        assert not options["trust_env"] and not options["follow_redirects"]
        return client(transport=httpx.MockTransport(respond), **options)

    monkeypatch.setattr(httpx, "Client", isolated)
    return calls, replies


ARTICLE = b"""<!DOCTYPE PubmedArticleSet PUBLIC "NCBI" "https://example.invalid/pubmed.dtd">
<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>1234</PMID><Article>
<ArticleTitle>Test <i>study</i></ArticleTitle>
<AuthorList><Author><LastName>A</LastName><ForeName>B</ForeName></Author></AuthorList>
<Journal><Title>Journal</Title><JournalIssue><PubDate><Year>2022</Year></PubDate></JournalIssue></Journal>
<Abstract><AbstractText>Part one</AbstractText><AbstractText>Part two</AbstractText></Abstract>
</Article></MedlineCitation><PubmedData><ArticleIdList><ArticleId IdType="doi">10.1234/T</ArticleId>
</ArticleIdList></PubmedData></PubmedArticle></PubmedArticleSet>"""
CSL = {"title": ["Test study"], "DOI": "10.1234/T", "container-title": ["Journal"],
       "issued": {"date-parts": [[2022, 5]]}, "type": "journal-article",
       "author": [{"family": "A", "given": "B"}], "URL": "https://example.invalid/never-follow"}


def test_pubmed_and_exact_metadata(api):
    calls, replies = api
    replies.extend([{"esearchresult": {"idlist": ["1234"]}}, ARTICLE, ARTICLE, {"message": CSL}])
    record, = literature.search("pubmed", "test & study")
    assert record == literature.verify("PMID: 1234")
    assert record["abstract"] == "Part one Part two" and record["PMID"] == "1234"
    crossref = literature.verify("https://doi.org/10.1234/T")
    for key in ("title", "DOI", "author", "issued", "container-title", "type"):
        assert record[key] == crossref[key]
    assert crossref["URL"] == "https://doi.org/10.1234/t"
    assert calls[0].url.params["term"] == "test & study"
    assert calls[1].url.params["id"] == "1234"
    assert calls[3].url.host == "api.crossref.org"
    assert len(calls) == 4


@pytest.mark.parametrize("provider,host,query,payload", [
    ("crossref", "api.crossref.org", "test", {"message": {"items": [CSL] * 12}}),
    ("europepmc", "www.ebi.ac.uk", "test", {"resultList": {"result": [
        {"title": "Test study", "doi": "10.1234/T", "pubYear": "2022", "pmid": "1234"}]}}),
    ("openalex", "api.openalex.org", "test", {"results": [
        {"display_name": "Test study", "ids": {"doi": "https://doi.org/10.1234/T"},
         "publication_year": 2022}]}),
    ("zotero", "api.zotero.org", "123", [{"key": "X", "csljson": CSL}]),
    ("unpaywall", "api.unpaywall.org", "10.1234/T author@example.org",
     {"doi": "10.1234/t", "title": "Test study", "year": 2022, "is_oa": True}),
])
def test_providers(api, provider, host, query, payload):
    calls, replies = api
    replies.append(payload)
    records = literature.search(provider, query)
    assert len(calls) == 1 and calls[0].url.host == host
    assert 1 <= len(records) <= 8
    for record in records:
        assert record["title"] == "Test study" and record["DOI"] == "10.1234/t"
        assert record["issued"] == {"date-parts": [[2022]]}
    if provider == "unpaywall":
        assert records[0]["is_oa"] and calls[0].url.params["email"] == "author@example.org"


def test_reject_invalid_input_and_private_endpoints(api):
    calls, _ = api
    for provider, query in [("unknown", "abc"), ("pubmed", "a" * 257), ("openalex", "a\nb"),
                            ("unpaywall", "10.1234/T"), ("zotero", "../private"), ("zotero", "")]:
        with pytest.raises(ValueError):
            literature.search(provider, query)
    for value in ("https://example.org", "10.1234/../../x", "PMID: 123,456", None):
        with pytest.raises(ValueError):
            literature.verify(value)
    assert not calls


def test_no_redirect_or_unconfirmed_identifier(api):
    calls, replies = api
    for value in [httpx.Response(302, headers={"location": "http://example.invalid/network"}),
                  {"message": dict(CSL, DOI="10.1234/other")}, b"x" * (literature.MAX_BYTES + 1)]:
        replies.append(value)
        with pytest.raises(ValueError) as error:
            literature.verify("10.1234/confidential")
        assert "confidential" not in str(error.value)
    replies.extend([ARTICLE, b'<!DOCTYPE x [<!ENTITY y SYSTEM "file:///example">]><x>&y;</x>'])
    for _ in range(2):
        with pytest.raises(ValueError):
            literature.verify("PMID: 123")
    assert len(calls) == 5


@pytest.mark.parametrize("code,provider,hint", [
    (429, "openalex", "额度"), (429, "crossref", "频繁"),
    (403, "crossref", "拒绝"), (404, "crossref", "未找到"), (503, "pubmed", "暂时"),
])
def test_remote_errors_do_not_echo_queries(api, code, provider, hint):
    calls, replies = api
    replies.append(httpx.Response(code, text="private-response"))
    with pytest.raises(ValueError, match=hint) as exc:
        literature.search(provider, "private-query")
    assert "private" not in str(exc.value)
    assert len(calls) == 1


def test_managed_network_and_credential_scope(monkeypatch):
    client = httpx.Client
    calls, keys = [], []

    def respond(request):
        calls.append((request.url.host, request.headers.get("authorization")))
        return httpx.Response(200, json={"results": [], "message": {"items": []}})

    def isolated(**options):
        assert options["trust_env"] and not options["follow_redirects"]
        return client(transport=httpx.MockTransport(respond), **options)

    monkeypatch.setattr(httpx, "Client", isolated)
    monkeypatch.setattr(credentials, "credential", lambda name: keys.append(name) or "fixture")
    monkeypatch.setenv("ENDORESEARCH_LITERATURE_NETWORK", "invalid")
    with pytest.raises(ValueError):
        literature.search("openalex", "study")
    assert not calls and not keys
    monkeypatch.setenv("ENDORESEARCH_LITERATURE_NETWORK", "system")
    for provider in ("openalex", "crossref"):
        assert literature.search(provider, "study") == []
    assert keys == ["openalex"]
    assert calls == [("api.openalex.org", "Bearer fixture"), ("api.crossref.org", None)]
