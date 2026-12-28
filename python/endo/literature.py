"""Opt-in metadata lookups. Matching an identifier does not verify a scientific claim."""
from html import unescape
import os
import re
from time import monotonic
from urllib.parse import quote

from defusedxml import ElementTree as xml
import httpx

LIMIT = 8
MAX_BYTES = 2 * 1024**2
PMID = re.compile(r"[1-9][0-9]{0,8}")
DOI = re.compile(r"10\.[0-9]{4,9}/[^\s<>\\]+")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
EUROPE = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
CROSSREF = "https://api.crossref.org/works"
OPENALEX = "https://api.openalex.org/works"
ZOTERO = "https://api.zotero.org/users/"
UNPAYWALL = "https://api.unpaywall.org/v2/"


def _fetch(url, params=None, *, article=False):
    # Only the host can opt in to its managed proxy and CA settings.
    network = os.environ.get("ENDORESEARCH_LITERATURE_NETWORK", "direct")
    if network not in ("system", "direct"):
        raise ValueError
    headers = {"Accept-Encoding": "identity", "User-Agent": "EndoResearch/1.0"}
    if url == OPENALEX:
        from .credentials import credential
        key = credential("openalex")
        if key:
            headers["Authorization"] = "Bearer " + key
    with httpx.Client(trust_env=network == "system", follow_redirects=False,
                      timeout=httpx.Timeout(15, connect=6),
                      limits=httpx.Limits(max_connections=1), headers=headers) as client:
        deadline = monotonic() + 18
        with client.stream("GET", url, params=params) as response:
            response.raise_for_status()
            if response.headers.get("content-encoding", "identity").lower() != "identity":
                raise ValueError
            buffer = bytearray()
            for chunk in response.iter_bytes(65536):
                if len(buffer) + len(chunk) > MAX_BYTES or monotonic() > deadline:
                    raise ValueError
                buffer.extend(chunk)
    if article:
        # NCBI includes a public DOCTYPE. Never resolve entities or DTD references.
        return xml.fromstring(bytes(buffer), forbid_entities=True, forbid_external=True)
    import json
    return json.loads(buffer)


def _text(value, limit=512):
    if isinstance(value, list):
        value = value[0] if value else ""
    if type(value) not in (str, int):
        return ""
    plain = re.sub(r"</?[A-Za-z][^<>]{0,200}>", " ", unescape(str(value)))
    return " ".join("".join(c if c.isprintable() else " " for c in plain).split())[:limit]


def _doi(value):
    value = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", value, flags=re.I)
    if (len(value) <= 256 and value.isprintable() and DOI.fullmatch(value)
            and not set(value.split("/")) & {".", ".."}):
        return value.lower()
    return ""


def _pmid(value):
    value = re.sub(r"^(?:https://pubmed\.ncbi\.nlm\.nih\.gov/|pmid:\s*)", "", value, flags=re.I)
    return value.rstrip("/") if PMID.fullmatch(value.rstrip("/")) else ""


def _record(provider, title, *, doi="", pmid="", authors=(), year="", journal="", abstract="",
            volume="", issue="", page="", key="", kind="article-journal"):
    title, doi, pmid = _text(title, 2048), _doi(_text(doi)), _pmid(_text(pmid))
    if not title:
        return None
    result = dict(title=title, type=kind, source=provider)
    if doi:
        result.update(DOI=doi, URL="https://doi.org/" + quote(doi, safe="/"))
    if pmid:
        result["PMID"] = pmid
        result.setdefault("URL", "https://pubmed.ncbi.nlm.nih.gov/" + pmid + "/")
    if doi or pmid or key:
        result["id"] = doi or ("PMID:" + pmid if pmid else provider + ":" + _text(key))
    for name, value in (("container-title", journal), ("volume", volume), ("issue", issue),
                        ("page", page), ("abstract", abstract)):
        clean = _text(value, 12000 if name == "abstract" else 512)
        if clean:
            result[name] = clean
    match = re.search(r"\b([12][0-9]{3})\b", _text(year))
    if match:
        result["issued"] = {"date-parts": [[int(match[1])]]}
    people = []
    for family, given in authors:
        if _text(family):
            people.append({"family": _text(family), "given": _text(given)})
    if people:
        result["author"] = people
    return result


def _pubmed(ids):
    if not ids:
        return []
    if not all(isinstance(i, str) and PMID.fullmatch(i) for i in ids):
        raise ValueError
    root = _fetch(EUTILS + "efetch.fcgi", dict(db="pubmed", id=",".join(ids), retmode="xml"), article=True)
    records = []
    for item in root.findall("PubmedArticle")[:LIMIT]:
        citation = item.find("MedlineCitation")
        if citation.findtext("PMID") not in ids:
            raise ValueError
        article = citation.find("Article")
        def body(path):
            return " ".join("".join(node.itertext()) for node in article.findall(path))
        authors = [(a.findtext("LastName") or a.findtext("CollectiveName"), a.findtext("ForeName"))
                   for a in article.findall("AuthorList/Author")]
        records.append(_record(
            "PubMed", body("ArticleTitle"), pmid=citation.findtext("PMID"),
            doi=item.findtext("PubmedData/ArticleIdList/ArticleId[@IdType='doi']"),
            authors=authors, journal=body("Journal/Title"), abstract=body("Abstract/AbstractText"),
            year=body("Journal/JournalIssue/PubDate/Year") or body("ArticleDate/Year")
            or body("Journal/JournalIssue/PubDate/MedlineDate"), volume=body("Journal/JournalIssue/Volume"),
            issue=body("Journal/JournalIssue/Issue"), page=body("Pagination/MedlinePgn")))
    return records


def _csl(data, provider, key=""):
    date = data.get("issued") or data.get("published") or {}
    authors = [(a.get("family") or a.get("literal") or a.get("name"), a.get("given"))
               for a in data.get("author", [])]
    kind = data.get("type", "article-journal")
    if kind not in ("article-journal", "book", "chapter", "paper-conference", "thesis", "report"):
        kind = {"journal-article": "article-journal", "book-chapter": "chapter", "proceedings-article": "paper-conference"}.get(kind, "article")
    return _record(provider, data.get("title"), doi=data.get("DOI"), pmid=data.get("PMID"),
                   year=date.get("date-parts", [[]])[0], journal=data.get("container-title"),
                   authors=authors, abstract=data.get("abstract"), volume=data.get("volume"),
                   issue=data.get("issue"), page=data.get("page"), kind=kind, key=key)


def _europe(data):
    authors = [(a.get("lastName") or a.get("fullName"), a.get("firstName"))
               for a in (data.get("authorList") or {}).get("author", [])]
    info = data.get("journalInfo") or {}
    return _record("Europe PMC", data.get("title"), doi=data.get("doi"), pmid=data.get("pmid"),
                   authors=authors, year=data.get("pubYear"), key=data.get("id"),
                   abstract=data.get("abstractText"), journal=(info.get("journal") or {}).get("title")
                   or data.get("journalTitle"), volume=info.get("volume"), issue=info.get("issue"),
                   page=data.get("pageInfo"))


def _alex(data):
    ids = data.get("ids") or {}
    authors = [((a.get("author") or {}).get("display_name"), "") for a in data.get("authorships", [])]
    source = (data.get("primary_location") or {}).get("source") or {}
    return _record("OpenAlex", data.get("title") or data.get("display_name"),
                   doi=data.get("doi") or ids.get("doi"), pmid=ids.get("pmid"), authors=authors,
                   year=data.get("publication_year"), journal=source.get("display_name"), key=data.get("id"))


def _lookup(provider, query):
    if provider == "pubmed":
        result = _fetch(EUTILS + "esearch.fcgi", dict(db="pubmed", term=query, retmode="json", retmax=LIMIT))
        return _pubmed(result["esearchresult"]["idlist"][:LIMIT])
    if provider == "europepmc":
        data = _fetch(EUROPE, dict(query=query, format="json", resultType="core", pageSize=LIMIT))
        return [_europe(row) for row in data["resultList"]["result"][:LIMIT]]
    if provider == "openalex":
        data = _fetch(OPENALEX, {"search": query, "per-page": LIMIT})
        return [_alex(row) for row in data["results"][:LIMIT]]
    if provider == "crossref":
        data = _fetch(CROSSREF, {"query.bibliographic": query, "rows": LIMIT})
        return [_csl(row, "Crossref") for row in data["message"]["items"][:LIMIT]]
    if provider == "zotero" and re.fullmatch(r"[1-9][0-9]{0,11}", query):
        data = _fetch(ZOTERO + query + "/items/top", dict(format="json", include="csljson", limit=LIMIT))
        return [_csl(row["csljson"], "Zotero", row.get("key")) for row in data[:LIMIT] if row.get("csljson")]
    if provider == "unpaywall":
        identifier, _, email = query.partition(" ")
        doi = _doi(identifier)
        if doi and EMAIL.fullmatch(email):
            data = _fetch(UNPAYWALL + quote(doi, safe="/"), dict(email=email))
            if _doi(data["doi"]) != doi:
                raise ValueError
            record = _record("Unpaywall", data.get("title"), doi=doi, year=data.get("year"),
                             authors=[(a.get("family"), a.get("given")) for a in data.get("z_authors") or []],
                             journal=data.get("journal_name"))
            if record and type(data.get("is_oa")) is bool:
                record["is_oa"] = data["is_oa"]
            return [record]
    raise ValueError


def _clean(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 256 or not value.isprintable() or not value.strip():
        raise ValueError
    return value.strip()


def _failure(exc, default):
    # URLs can contain search terms or contact details. Never return server messages.
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        if code == 429:
            if exc.request.url.host == "api.openalex.org":
                return "OpenAlex 请求受限或额度耗尽。请稍后重试、配置个人额度或手动改选其他数据库。"
            return "文献服务请求过于频繁，请稍后重试。"
        if code in (401, 403):
            return "服务拒绝访问，请核实公开访问权限、凭据和机构网络设置。"
        if code == 404:
            return "服务未找到该记录。请核对标识符或公开库编号。"
        if code >= 500:
            return "文献服务暂时不可用，请稍后重试。"
    if isinstance(exc, httpx.TimeoutException):
        return "文献服务响应超时，请稍后重试。"
    if isinstance(exc, (httpx.NetworkError, httpx.ProxyError)):
        return "无法连接文献服务。请检查网络、证书和代理设置，详见手册的文献与投稿章节。"
    return default


def search(provider, query):
    """Send only the confirmed query to one provider. Zotero accepts public user ID only."""
    try:
        return [r for r in _lookup(provider, _clean(query)) if r]
    except Exception as exc:
        raise ValueError(_failure(exc, "未能检索文献。请核对来源、输入、访问权限和网络，稍后重试。")) from None


def verify(identifier):
    """Return matching bibliographic metadata only. No evaluation of claims or citations."""
    try:
        value = _clean(identifier)
        doi, pmid = _doi(value), _pmid(value)
        if doi:
            record = _csl(_fetch(CROSSREF + "/" + quote(doi, safe="/"))["message"], "Crossref")
            if record and record.get("DOI") == doi:
                return record
        elif pmid:
            records = _pubmed([pmid])
            if len(records) == 1 and records[0] and records[0].get("PMID") == pmid:
                return records[0]
    except Exception as exc:
        raise ValueError(_failure(exc, "无法核对该 DOI 或 PMID 的元数据。请检查标识符和服务可用性。")) from None
    raise ValueError("未找到标识符完全匹配的题录，请核对 DOI 或 PMID。")
