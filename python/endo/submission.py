"""Manuscript-local sources and author-supplied submission constraints."""
import json
import re
from datetime import date

from . import formats
from .plate_tools import error

NETWORK = {"reference.search", "reference.verify"}
READ = NETWORK | {"reference.parse", "reference.format"}


def reference(req):
    op = req["op"]
    if op in NETWORK:
        if req.get("consent") is not True:
            return error("PERMISSION_DENIED", "consent", "请确认发送检索信息。")
        from . import literature
        try:
            if op == "reference.verify":
                return dict(metadata=literature.verify(req["identifier"]))
            return dict(matches=literature.search(req["database"], req["query"]))
        except ValueError as exc:
            return error("LOOKUP_FAILED", "query", str(exc))
    try:
        if op == "reference.parse":
            return dict(records=formats.parse(req["encoding"], req["bibliography"]))
        records = req["records"]
        if not isinstance(records, list) or req["citation_style"] not in ("numeric", "author-year"):
            raise ValueError
        return dict(bibliography=formats.serialize(req["encoding"], records),
                    citations=[formats.citation(r, req["citation_style"]) for r in records])
    except ValueError:
        return error("INVALID_BIBLIOGRAPHY", "records", "请检查题录格式、必填标题、编号和长度。")


def validate(profile):
    if not isinstance(profile, dict) or set(profile) != {
            "journal", "guide", "checked", "font", "size", "spacing", "style", "max_words",
            "max_abstract", "max_figures", "max_tables", "max_refs", "required"}:
        raise ValueError
    for name in ("journal", "guide", "checked", "required"):
        v = profile[name]
        if not isinstance(v, str) or len(v) > 512 or (v and not v.isprintable()):
            raise ValueError
    if profile["guide"] and not profile["guide"].startswith("https://"):
        raise ValueError
    if profile["checked"] and date.fromisoformat(profile["checked"]) > date.today():
        raise ValueError
    if (profile["font"] not in ("Calibri", "Arial", "Times New Roman")
            or profile["style"] not in ("numeric", "author-year")
            or profile["size"] not in (10, 11, 12)
            or type(profile["spacing"]) not in (float, int) or profile["spacing"] not in (1, 1.5, 2)):
        raise ValueError
    for name in ("max_words", "max_abstract", "max_figures", "max_tables", "max_refs"):
        if type(profile[name]) is not int or not 0 <= profile[name] <= 1000000:
            raise ValueError
    return profile


def library(items):
    if not isinstance(items, list) or len(items) > 250:
        raise ValueError
    clean = []
    seen = set()
    for item in items:
        if not isinstance(item, dict) or set(item) != {"record", "locator", "status"}:
            raise ValueError
        if item["status"] not in ("unverified", "metadata", "abstract", "fulltext"):
            raise ValueError
        note = item["locator"]
        if not isinstance(note, str) or len(note) > 500 or (note and not note.isprintable()):
            raise ValueError
        if item["status"] == "fulltext" and not note.strip():
            raise ValueError
        if not isinstance(item["record"], dict):
            raise ValueError
        record = formats.parse("csl", json.dumps(item["record"], ensure_ascii=False))[0]
        identifiers = {(k,record[k].casefold()) for k in ("DOI","PMID") if record.get(k)}
        if seen & identifiers:
            raise ValueError
        seen.update(identifiers)
        clean.append(dict(record=record, locator=note, status=item["status"]))
    if len(json.dumps(clean, ensure_ascii=False).encode()) > 1024**2:
        raise ValueError
    return clean


def marker(doc, number):
    record = doc["library"][number-1]["record"]
    if doc.get("profile", {}).get("style") == "author-year":
        author = (record.get("author") or [{}])[0]
        name = author.get("family") or author.get("literal") or author.get("given") or record["title"][:36]
        year = record.get("issued",{}).get("date-parts",[["n.d."]])[0][0]
        return f"({name}, {year})"
    return f"[{number}]"


def cited(doc):
    style = doc.get("profile", {}).get("style","numeric")
    return [formats.citation(item["record"], style) for item in doc.get("library",[])] + doc["references"]


def checks(doc):
    zh = doc["language"] == "zh"
    t = lambda a,b: a if zh else b
    notes = []
    body = "\n".join(s["text"] for s in doc["sections"])
    for i,item in enumerate(doc.get("library",[]),1):
        if f"[[ref:{i}]]" not in body:
            notes.append(f"#{i} " + t("未在正文中引用。","Not cited in the text."))
        if item["status"] != "fulltext":
            notes.append(f"#{i} " + t("尚未登记原文支持位置。","Full-text evidence has not been logged."))
    if doc.get("library"):
        notes.append(t("文献状态由作者登记，标识符核对不能确认论点。","Author-recorded checks. Identifier matches do not verify claims."))
    profile = doc.get("profile")
    if not profile:
        return notes
    if not profile["checked"] or not profile["guide"]:
        notes.append(t("投稿指南地址或核对日期缺失。","Missing guide URL or review date."))
    def count(value):
        return len(re.findall(r"[\u3400-\u9fff]|[a-zA-Z0-9]+(?:['’-][a-zA-Z0-9]+)*",value))
    abstract = "\n".join(s["text"] for s in doc["sections"] if s["heading"].casefold() in ("abstract","摘要"))
    for name, value, label in (
            ("max_words",count(body),t("全文估算","Approximate total")),
            ("max_abstract",count(abstract),t("摘要估算","Approximate abstract")),
            ("max_figures",len(doc["figures"]),t("图","Figures")),
            ("max_tables",len(doc["tables"]),t("表","Tables")),
            ("max_refs",len(cited(doc)),t("参考文献","References"))):
        if profile[name] and value > profile[name]:
            notes.append(f"{label} {value} > {profile[name]}")
    for required in re.split("[,，]",profile["required"]):
        if required.strip() and not any(required.strip().casefold()==s["heading"].strip().casefold()
                                       and s["text"].strip() for s in doc["sections"]):
            notes.append(t("缺少章节 · ","Missing section · ")+required.strip())
    return notes
