"""Bounded, offline bibliography interchange. Only bibliographic metadata is retained."""
from calendar import monthrange
import json
import re
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

from defusedxml import ElementTree as safe_xml


MAX_TEXT = 1024 * 1024
MAX_RECORDS = 250
# CSL type -> RIS code, BibTeX entry type, EndNote type code, EndNote name.
_TYPES = {
    "article-journal": ("JOUR", "article", "17", "Journal Article"),
    "book": ("BOOK", "book", "6", "Book"),
    "chapter": ("CHAP", "incollection", "5", "Book Section"),
    "paper-conference": ("CONF", "inproceedings", "10", "Conference Paper"),
    "thesis": ("THES", "phdthesis", "32", "Thesis"),
    "report": ("RPRT", "techreport", "27", "Report"),
    "webpage": ("ELEC", "online", "12", "Web Page"),
    "dataset": ("DATA", "dataset", "44", "Dataset"),
    "article": ("GEN", "misc", "13", "Generic"),
}
_LIMITS = {"id": 512, "title": 1000, "container-title": 500, "abstract": 50000,
           "volume": 100, "issue": 100, "page": 100, "DOI": 512, "PMID": 16, "URL": 2048}


def _text(value, limit=200):
    if type(value) not in (str, int):
        raise ValueError("请检查题录的文本或编号字段。")
    text = " ".join(str(value).split())
    if (len(text) > limit or "[[" in text or "]]" in text
            or re.search(r"[\x00-\x1f\x7f\ud800-\udfff\ufffe\uffff]", text)):
        raise ValueError("字段过长或含无效字符、保留的双括号。")
    return text


def _date(parts):
    if not isinstance(parts, list) or not 1 <= len(parts) <= 3:
        raise ValueError("请检查出版日期。")
    parts = [int(_text(n, 4)) for n in parts]
    if (not 1 <= parts[0] <= 9999 or len(parts) > 1 and not 1 <= parts[1] <= 12
            or len(parts) == 3 and not 1 <= parts[2] <= monthrange(*parts[:2])[1]):
        raise ValueError("请检查出版日期。")
    return {"date-parts": [parts]}


def _issued(value):
    match = re.search(r"(?<!\d)(\d{4})(?:[-/](\d{1,2})(?:[-/](\d{1,2}))?)?(?!\d)", value or "")
    if match:
        parts = [match[1]]
        for value in match.groups()[1:]:
            if not value or int(value) == 0:
                break
            parts.append(value)
        return _date(parts)


def _clean(raw):
    if not isinstance(raw, dict):
        raise ValueError("请使用对象形式的 CSL 题录。")
    item = {key: _text(raw[key], cap) for key, cap in _LIMITS.items() if raw.get(key) not in (None, "")}
    if not item.get("title"):
        raise ValueError("每条题录必须有标题。")
    item["type"] = _text(raw.get("type") or "article", 80)
    if "DOI" in item:
        doi = re.sub(r"^(?:doi:\s*|https?://(?:dx\.)?doi\.org/)", "", item["DOI"], flags=re.I)
        if not re.fullmatch(r'10\.\d{4,9}/[^\s<>"\\]+', doi):
            raise ValueError("请检查 DOI 格式。")
        item["DOI"] = doi
    if "PMID" in item and not re.fullmatch(r"[1-9][0-9]{0,11}", item["PMID"]):
        raise ValueError("请检查 PMID。")
    if "URL" in item:
        url = urlsplit(item["URL"])
        if (url.scheme not in ("https", "http") or not url.hostname or url.username is not None
                or re.search(r'[\s<>"\\]', item["URL"])):
            raise ValueError("题录仅支持 HTTP 或 HTTPS 网址。")
    authors = raw.get("author", [])
    if not isinstance(authors, list) or len(authors) > 256:
        raise ValueError("作者应为列表，每条最多 256 位。")
    names = []
    for author in authors:
        if not isinstance(author, dict):
            raise ValueError("请检查作者姓名。")
        name = {k: _text(author[k]) for k in ("family", "given", "literal", "suffix",
                                              "non-dropping-particle", "dropping-particle") if author.get(k)}
        if not (name.get("literal") or name.get("family") or name.get("given")):
            raise ValueError("作者姓名为空。")
        names.append(name)
    if names:
        item["author"] = names
    date = raw.get("issued")
    if date:
        if not isinstance(date, dict):
            raise ValueError("请检查 CSL 的 issued 字段。")
        if "date-parts" in date:
            parts = date["date-parts"]
            if not isinstance(parts, list) or not 1 <= len(parts) <= 2:
                raise ValueError("请检查 CSL 出版日期。")
            item["issued"] = {"date-parts": [_date(p)["date-parts"][0] for p in parts]}
        elif date.get("literal") or date.get("raw"):
            item["issued"] = {"literal": _text(date.get("literal") or date["raw"])}
    return item


def _kind(index, value):
    return next((key for key, vals in _TYPES.items() if vals[index].lower() == value.lower()), "article")


def _person(value):
    name = " ".join(value.split())
    if name.startswith("{") and name.endswith("}") or name.endswith(","):
        return dict(literal=name.strip("{}, "))
    if "," in name:
        pieces = [s.strip() for s in name.split(",")]
        person = dict(family=pieces[0], given=pieces[-1])
        if len(pieces) == 3:
            person["suffix"] = pieces[1]
        return person
    pieces = name.rsplit(" ", 1)
    return dict(family=pieces[-1], given=pieces[0] if len(pieces) > 1 else "")


def _name(person):
    if "literal" in person:
        return person["literal"] + ","
    family = " ".join(person[k] for k in ("non-dropping-particle", "family") if k in person)
    given = " ".join(person[k] for k in ("given", "dropping-particle") if k in person)
    return ", ".join(x for x in (family, person.get("suffix"), given) if x)


def _date_str(item):
    date = item.get("issued", {})
    if "date-parts" not in date:
        return date.get("literal", "")
    return "-".join(f"{value:02}" for value in date["date-parts"][0])


def _ris(text):
    import rispy
    # rispy otherwise silently drops unfinished records.
    lines, count, opened = [], 0, False
    for index, line in enumerate(text.splitlines()):
        if index >= 30000:
            raise ValueError
        if not line.strip() or (not opened and re.fullmatch(r"\d+\.", line.strip())):
            continue
        match = re.fullmatch(r"([A-Z][A-Z0-9])\s+-\s*(.*)", line)
        if not match:
            if not opened:
                raise ValueError
            if len(lines[-1]) + len(line) > 51000:
                raise ValueError
            lines[-1] += " " + line.strip()
            continue
        tag, value = match.groups()
        if tag == "TY" and not opened:
            opened = True
            count += 1
        elif not opened or tag == "TY":
            raise ValueError
        if tag == "ER":
            opened = False
        lines.append(f"{tag}  - {value}")
    if opened or count > MAX_RECORDS:
        raise ValueError
    mapping = dict(rispy.TAG_KEY_MAPPING, PM="pmid")
    records = rispy.loads("\n".join(lines), mapping=mapping, skip_unknown_tags=True)
    if len(records) != count:
        raise ValueError
    for r in records:
        page = r.get("start_page", "")
        if r.get("end_page"):
            page += "-" + r["end_page"]
        accession = r.get("accession_number", "")
        pmid = r.get("pmid")
        if not pmid and (accession.upper().startswith("PMID:") or
                         r.get("name_of_database", "").lower() in ("pubmed", "medline")):
            pmid = accession.split(":")[-1].strip()
        kind = {"JFULL": "article-journal", "CPAPER": "paper-conference", "EBOOK": "book"}.get(
            r["type_of_reference"], _kind(0, r["type_of_reference"]))
        yield {"type": kind, "title": r.get("title") or r.get("primary_title"), "id": r.get("id"),
               "author": [_person(a) for a in r.get("authors") or r.get("first_authors", [])],
               "container-title": next((r[k] for k in ("journal_name", "alternate_title3", "secondary_title",
                                                        "alternate_title2", "alternate_title1") if r.get(k)), None),
               "issued": _issued(r.get("year") or r.get("publication_year") or r.get("date")),
               "volume": r.get("volume"), "issue": r.get("number"), "page": page,
               "DOI": r.get("doi"), "PMID": pmid, "URL": r.get("urls", [None])[0],
               "abstract": r.get("abstract") or r.get("notes_abstract")}


def _endnote(text):
    root = safe_xml.fromstring(text, forbid_dtd=True)
    stack = [(root, 1)]
    while stack:
        node, depth = stack.pop()
        if depth > 32:
            raise ValueError
        node.tag = node.tag.split("}")[-1]
        stack.extend((c, depth + 1) for c in node)
    records = root if root.tag == "records" else root.find("records")
    if records is None or len(records) > MAX_RECORDS:
        raise ValueError
    for r in records.findall("record"):
        def get(path):
            node = r.find(path)
            return "".join(node.itertext()).strip() if node is not None else ""

        ref_type = r.find("ref-type")
        kind = _kind(2, get("ref-type"))
        if ref_type is not None and kind == "article":
            kind = _kind(3, ref_type.get("name", ""))
        accession = get("accession-num")
        pmid = get("pmid") or (accession if accession.isdigit() else "")
        date = _issued(get("dates/pub-dates/date")) or _issued(get("dates/year"))
        yield {"type": kind, "title": get("titles/title"), "id": get("rec-number"),
               "author": [_person("".join(a.itertext())) for a in r.findall("contributors/authors/author")],
               "issued": date,
               "container-title": get("titles/secondary-title") or get("periodical/full-title"),
               "volume": get("volume"), "issue": get("number"), "page": get("pages"),
               "DOI": get("electronic-resource-num"), "PMID": pmid,
               "URL": get("urls/related-urls/url"), "abstract": get("abstract")}


def _bibtex(text):
    import warnings
    from bibtexparser.bparser import BibTexParser
    from pyparsing import PyparsingWarning

    # Never expand TeX, named strings, preambles, concatenations or cross-references.
    if re.search(r"\\(?![&%$#_])|\^\^|@\s*(?:preamble|string)\s*[{(]", text, re.I):
        raise ValueError("仅支持字面量 BibTeX，不支持 TeX 命令或宏。")
    depth = 0
    for char in text:
        depth += (char == "{") - (char == "}")
        if not 0 <= depth <= 12:
            raise ValueError
    expected = len(re.findall(r"@[A-Za-z]+\s*[{(]", text))
    if depth or not 1 <= expected <= MAX_RECORDS or text.count("{") > 20000:
        raise ValueError
    # bibtexparser 1.4 uses compatibility names deprecated by pyparsing 3.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", PyparsingWarning)
        parser = BibTexParser(interpolate_strings=False, common_strings=False,
                              ignore_nonstandard_types=False, add_missing_from_crossref=False)
        db = parser.parse(text)
    if db.strings or db.preambles or len(db.entries) != expected:
        raise ValueError
    for entry in db.entries:
        for key, value in entry.items():
            if not isinstance(value, str):
                # Zotero writes literal month abbreviations as unquoted names.
                if (key == "month" and len(value.expr) == 1 and getattr(value.expr[0], "name", "") in
                        "jan feb mar apr may jun jul aug sep oct nov dec".split()):
                    continue
                raise ValueError("请将 BibTeX 字段另存为字面量。")
            entry[key] = re.sub(r"\\([&%$#_])", r"\1", value)
        authors = entry.get("author", "")
        if re.search(r"\{[^{}]*\{", authors):
            raise ValueError
        names = []
        if authors:
            # Protect corporate names with embedded 'and' from splitting.
            authors = re.sub(r"\{[^{}]*\}", lambda m: re.sub(r"\s+", "\x01", m[0]), authors)
            names = [_person(a.replace("\x01", " ")) for a in re.split(r"\s+and\s+", authors, flags=re.I)]
        for key, value in entry.items():
            if isinstance(value, str):
                entry[key] = value.replace("{", "").replace("}", "")
        kind = {"inbook": "chapter", "mastersthesis": "thesis", "conference": "paper-conference"}.get(
            entry["ENTRYTYPE"], _kind(1, entry["ENTRYTYPE"]))
        yield {"type": kind, "id": entry.get("sourceid") or entry["ID"], "title": entry.get("title"),
               "author": names, "issued": _issued(entry.get("date") or entry.get("year")),
               "container-title": entry.get("journal") or entry.get("journaltitle") or entry.get("booktitle"),
               "DOI": entry.get("doi"), "PMID": entry.get("pmid"), "URL": entry.get("url"),
               "volume": entry.get("volume"), "issue": entry.get("number"),
               "page": entry.get("pages", "").replace("--", "-"), "abstract": entry.get("abstract")}


def _records(values):
    if not isinstance(values, list) or not 1 <= len(values) <= MAX_RECORDS:
        raise ValueError("每次请提供 1 至 250 条题录。")
    return [_clean(item) for item in values]


def parse(format, text):
    """Extract the shared CSL subset from a single bibliography."""
    try:
        if not isinstance(text, str) or not 0 < len(text.encode("utf-8")) <= MAX_TEXT:
            raise ValueError
        text = text.lstrip("\ufeff").strip()
        if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", text):
            raise ValueError
        if format == "csl":
            raw = json.loads(text)
            return _records([raw] if isinstance(raw, dict) else raw)
        return _records(list({"ris": _ris, "endnote": _endnote, "bibtex": _bibtex}[format](text)))
    except Exception:
        # Never copy parser exceptions, file contents or local paths to clients.
        raise ValueError("无法读取题录。请核对格式、标题、标识符和作者，限 250 条、1 MiB。") from None


def _to_ris(items):
    import rispy

    class Writer(rispy.RisWriter):
        def set_header(self, count):
            return ""

    records = []
    for item in items:
        row = dict(type_of_reference=_TYPES.get(item["type"], _TYPES["article"])[0])
        for field, key in (("title", "title"), ("id", "id"), ("volume", "volume"), ("issue", "number"),
                           ("abstract", "abstract"), ("container-title", "secondary_title"), ("DOI", "doi")):
            if item.get(field):
                row[key] = item[field]
        if "author" in item:
            row["authors"] = [_name(author) for author in item["author"]]
        if "issued" in item:
            row["year"] = _date_str(item).replace("-", "/")
        if "URL" in item:
            row["urls"] = [item["URL"]]
        if "PMID" in item:
            row.update(name_of_database="PubMed", accession_number=item["PMID"])
        if "page" in item:
            start, _, end = item["page"].partition("-")
            row["start_page"] = start
            if end:
                row["end_page"] = end
        records.append(row)
    return rispy.dumps(records, implementation=Writer)


def _to_endnote(items):
    root = ET.Element("xml")
    records = ET.SubElement(root, "records")
    for item in items:
        r = ET.SubElement(records, "record")
        _, _, code, label = _TYPES.get(item["type"], _TYPES["article"])
        ET.SubElement(r, "ref-type", name=label).text = code
        for field, key in (("id", "rec-number"), ("volume", "volume"), ("issue", "number"),
                           ("abstract", "abstract"), ("page", "pages"), ("PMID", "accession-num"),
                           ("DOI", "electronic-resource-num")):
            if item.get(field):
                ET.SubElement(r, key).text = item[field]
        titles = ET.SubElement(r, "titles")
        ET.SubElement(titles, "title").text = item["title"]
        if "container-title" in item:
            ET.SubElement(titles, "secondary-title").text = item["container-title"]
        if "author" in item:
            authors = ET.SubElement(ET.SubElement(r, "contributors"), "authors")
            for a in item["author"]:
                ET.SubElement(authors, "author").text = _name(a)
        if "issued" in item:
            dates = ET.SubElement(r, "dates")
            date = _date_str(item)
            ET.SubElement(dates, "year").text = date[:4]
            ET.SubElement(ET.SubElement(dates, "pub-dates"), "date").text = date
        if "URL" in item:
            urls = ET.SubElement(ET.SubElement(r, "urls"), "related-urls")
            ET.SubElement(urls, "url").text = item["URL"]
    return ET.tostring(root, encoding="utf-8", xml_declaration=True).decode()


def _tex(text):
    if re.search(r"[{}\\^~]", text):
        raise ValueError("字段含 BibTeX 保留字符。请使用 CSL JSON 导出。")
    return re.sub(r"([&%$#_])", r"\\\1", text)


def _to_bibtex(items):
    entries, used = [], set()
    for i, item in enumerate(items, 1):
        kind = _TYPES.get(item["type"], _TYPES["article"])[1]
        key = item.get("id", "")
        fields = {}
        if not re.fullmatch(r"[A-Za-z0-9:.-]+", key) or key in used:
            if key:
                fields["sourceid"] = _tex(key)
            key = f"ref{i}"
            while key in used:
                key += "a"
        used.add(key)
        journal = "booktitle" if kind in ("incollection", "inproceedings") else "journal"
        for field, name in (("title", "title"), ("DOI", "doi"), ("PMID", "pmid"), ("URL", "url"),
                            ("page", "pages"), ("abstract", "abstract"), ("volume", "volume"),
                            ("issue", "number"), ("container-title", journal)):
            if item.get(field):
                fields[name] = _tex(item[field])
        if "author" in item:
            fields["author"] = " and ".join("{" + _tex(a["literal"]) + "}" if "literal" in a else _tex(_name(a))
                                           for a in item["author"])
        if "issued" in item:
            date = _tex(_date_str(item))
            fields.update(date=date, year=date[:4])
        body = ",\n".join(f"  {field} = {{{value}}}" for field, value in fields.items())
        entries.append(f"@{kind}{{{key},\n{body}\n}}")
    return "\n\n".join(entries) + "\n"


def serialize(format, records):
    items = _records(records)
    if format == "csl":
        text = json.dumps(items, ensure_ascii=False, indent=2)
    elif format in ("ris", "endnote", "bibtex"):
        text = {"ris": _to_ris, "endnote": _to_endnote, "bibtex": _to_bibtex}[format](items)
    else:
        raise ValueError("不支持该题录格式。")
    if len(text.encode("utf-8")) > MAX_TEXT:
        raise ValueError("导出超过 1 MiB，请分批导出。")
    return text


def citation(record, style):
    """A plain-text reference line. The calling document controls numbering."""
    item = _clean(record)
    authors = item.get("author", [])
    names = "; ".join(_name(a).rstrip(",") for a in authors[:3])
    if len(authors) > 3:
        names += "; et al."
    year = _date_str(item)[:4] or "n.d."
    venue = item.get("container-title", "")
    number = item.get("volume", "") + (f"({item['issue']})" if item.get("issue") else "")
    if item.get("page"):
        number += (": " if number else "") + item["page"]
    if style == "numeric":
        parts = [names, item["title"], venue, year + ("; " + number if number else "")]
    elif style == "author-year":
        parts = [f"{names} ({year})".strip(), item["title"], venue, number]
    else:
        raise ValueError("请选择数字顺序或作者年份格式。")
    line = ". ".join(s.rstrip(".") for s in parts if s) + "."
    identifier = (" DOI: " + item["DOI"] if item.get("DOI") else "")
    if item.get("PMID"):
        identifier += " PMID: " + item["PMID"]
    if len(line + identifier) > 2000:
        raise ValueError("引文超过 2000 字，请检查元数据。")
    return line + identifier
