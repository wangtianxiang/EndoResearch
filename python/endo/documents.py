"""Project-scoped, immutable manuscript revisions backed by frozen source evidence."""
import difflib
import json
import re
import tempfile
from pathlib import Path
from uuid import uuid4

from . import audit, submission, formats
from .plate_tools import error

READ = submission.READ | {"document.catalog", "document.preview", "document.get", "document.check",
        "document.diff", "document.extract"}
OPS = READ | {"document.create", "document.update", "document.export"}
TOKEN = re.compile(r"\[\[(\d+):([a-zA-Z0-9_]+)\]\]")


def text(s, limit=20000):
    if not isinstance(s, str) or len(s) > limit or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", s):
        raise ValueError
    return s


def generated(db, current, selection):
    from . import evidence
    if not isinstance(selection, dict) or set(selection) != {"sources", "style", "language", "method"}:
        raise ValueError
    doc = evidence.generate(db, current, selection)
    doc.update(selection=selection, references=[], locked=[], version=0, document_id="")
    return doc


def store(db, doc):
    if sum(len(s["text"]) for s in doc["sections"]) + sum(map(len,doc["references"])) > 150000:
        return error("DOCUMENT_SIZE", "changes", "正文和文献合计上限为 15 万字，请分卷保存。")
    db.execute("""CREATE TABLE IF NOT EXISTS manuscripts(
        id TEXT, version INTEGER, title TEXT, body TEXT, PRIMARY KEY(id,version))""")
    db.execute("INSERT INTO manuscripts VALUES(?,?,?,?)", (doc["document_id"], doc["version"],
               doc["title"], json.dumps(doc, ensure_ascii=False, allow_nan=False)))
    return dict(document_id=doc["document_id"], version=doc["version"])


def load(db, key, version):
    if type(version) is not int or version < 1 or not audit.exists(db, "manuscripts"):
        raise ValueError
    row = db.execute("SELECT body FROM manuscripts WHERE id=? AND version=?", (key, version)).fetchone()
    if not row:
        raise ValueError
    return json.loads(row[0])


def expand(value, doc):
    def metric(match):
        index = int(match.group(1)) - 1
        if not 0 <= index < len(doc["evidence"]):
            raise ValueError
        return str(doc["evidence"][index]["metrics"][match.group(2)])
    def citation(match):
        i = int(match.group(1))
        if not 1 <= i <= len(doc.get("library", [])):
            raise ValueError
        return submission.marker(doc, i)
    result = TOKEN.sub(metric, re.sub(r"\[\[ref:(\d+)\]\]", citation, value))
    if "[[" in result or "]]" in result:
        raise ValueError
    return result


def update(doc, changes):
    if not isinstance(changes, dict) or not changes or changes.keys() - {"title", "section", "references", "profile", "library"}:
        raise ValueError
    if "profile" in changes:
        doc["profile"] = submission.validate(changes["profile"])
    if "library" in changes:
        items = submission.library(changes["library"])
        old = doc.get("library", [])
        if len(items) < len(old) or any(a["record"] != b["record"] for a,b in zip(old,items)):
            return error("CITATION_CONFLICT", "library", "已保存题录不能重排或覆盖。请追加更正。")
        doc["library"] = items
    if "title" in changes:
        title = text(changes["title"], 250).strip()
        if not title:
            raise ValueError
        doc["title"] = title
    if "references" in changes:
        refs = changes["references"]
        if not isinstance(refs, list) or len(refs) > 250:
            raise ValueError
        doc["references"] = [text(s, 2000) for s in refs]
    if "section" in changes:
        section = changes["section"]
        if not isinstance(section, dict) or set(section) != {"index","heading","text","locked"}:
            raise ValueError
        index = section["index"]
        if (type(index) is not int or not 0 <= index <= len(doc["sections"]) or index >= 100
                or type(section["locked"]) is not bool):
            raise ValueError
        value = dict(heading=text(section["heading"], 200).strip(), text=text(section["text"], 100000))
        if not value["heading"]:
            raise ValueError
        expand(value["text"], doc)
        if index in doc["locked"]:
            if value != doc["sections"][index] or section["locked"]:
                return error("LOCKED_SECTION", "section", "请先单独解锁，再修改正文。")
            doc["locked"].remove(index)
        else:
            if index == len(doc["sections"]):
                doc["sections"].append(value)
            else:
                doc["sections"][index] = value
            if section["locked"]:
                doc["locked"].append(index)


def lines(doc):
    return [doc["title"], *[line for i, s in enumerate(doc["sections"]) for line in
            [s["heading"] + (" [locked]" if i in doc["locked"] else ""), *s["text"].splitlines()]],
            *submission.cited(doc), json.dumps(doc.get("profile",{}), ensure_ascii=False, sort_keys=True),
            *[r["status"] + " " + r["locator"] for r in doc.get("library",[])]]


def review(db, current, doc):
    from . import evidence
    zh = doc["language"] == "zh"
    issues = list(doc["warnings"]) + submission.checks(doc)
    try:
        latest = evidence.provenance(db, current, doc["selection"])
        for old, new in zip(doc["evidence"], latest, strict=True):
            keys = sorted(k for k in set(old["metrics"]) | set(new["metrics"])
                          if old["metrics"].get(k) != new["metrics"].get(k))
            if keys or any(old.get(k) != new.get(k) for k in ("sha256", "version", "figure_id")):
                issues.append(("来源已变化，请重新生成并复核 " if zh else "Source changed. Regenerate and review ") +
                              old["run_id"] + " " + ", ".join(keys[:20]))
    except (ValueError, KeyError):
        issues.append("来源无法核对。" if zh else "Source unavailable for verification.")
    base = load(db, doc["document_id"], 1)
    for i, s in enumerate(doc["sections"]):
        if i >= len(base["sections"]) or s != base["sections"][i]:
            unbound = re.findall(r"(?<![a-zA-Z0-9_.])[+-]?\d+(?:\.\d+)?(?:[Ee][+-]?\d+)?%?", TOKEN.sub("", re.sub(r"\[\[ref:\d+\]\]", "", s["text"])))
            if unbound:
                issues.append(s["heading"] + (" · 手改数字请核实 " if zh else " · Verify edited numbers ") +
                              ", ".join(unbound[:20]))
        if not s["text"].strip() or re.search(r"待补|待填|待核|TODO|\[insert|to be completed|placeholder", s["text"], re.I):
            issues.append(s["heading"] + (" · 仍需补充" if zh else " · Incomplete"))
    if doc["references"]:
        issues.append("请逐条核对引用与原文。" if zh else "Verify each citation against the source text.")
    issues.append("草稿。请人工核实结论、作者、伦理和引用。" if zh else
                  "Draft. Check interpretation, authorship, ethics and citations.")
    return list(dict.fromkeys(issues))


def publish(folder, doc):
    from . import publishing
    name = "report-" + str(uuid4())
    folder.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        stage = Path(tmp) / name
        stage.mkdir()
        rendered = dict(doc, references=submission.cited(doc), sections=[dict(s, text=expand(s["text"], doc)) for s in doc["sections"]])
        publishing.export(rendered, stage)
        if doc.get("profile"):
            (stage / "journal.json").write_text(json.dumps(doc["profile"],ensure_ascii=False,indent=2), encoding="utf8")
        if doc.get("library"):
            records = [item["record"] for item in doc["library"]]
            (stage / "citation-review.json").write_text(json.dumps(doc["library"],ensure_ascii=False,indent=2),encoding="utf8")
            for fmt, suffix in (("csl","json"),("ris","ris"),("bibtex","bib"),("endnote","xml")):
                try:
                    data = formats.serialize(fmt, records)
                except ValueError:
                    (stage / ("references-" + fmt + "-error.txt")).write_text("Check format limits and special characters.", encoding="utf8")
                else:
                    (stage / ("references." + suffix)).write_text(data, encoding="utf8")
        (stage / "evidence.json").write_text(json.dumps({k: doc[k] for k in (
            "document_id", "version", "selection", "evidence", "warnings")}, ensure_ascii=False, indent=2), encoding="utf8")
        files = sorted(name + "/" + p.name for p in stage.iterdir() if p.is_file())
        stage.rename(folder / name)
    return dict(filename=name, files=files)


def dispatch(db, request, current, folder, scoped):
    from . import evidence
    op = request["op"]
    if op not in READ and not request.get("request_id"):
        raise ValueError
    if op in submission.READ:
        # Release the read lock before parsing a file or waiting on a remote catalog.
        db.rollback()
        return submission.reference(request)
    if op == "document.catalog":
        rows = []
        if audit.exists(db, "manuscripts"):
            rows = db.execute("SELECT id,version,title FROM manuscripts ORDER BY rowid DESC")
        return dict(sources=evidence.catalog(db, current),
                    documents=[dict(document_id=k, version=v, title=t) for k,v,t in rows])
    if op == "document.extract":
        from .publishing import read_docx
        return dict(text=read_docx(request["content"]))
    if op in ("document.preview", "document.create"):
        doc = generated(db, current, request["selection"])
        digest = audit.fingerprint(dict(doc, figures=[f["caption"] for f in doc["figures"]]), False)
        if op == "document.preview":
            return dict(document=doc, digest=digest)
        if request["digest"] != digest:
            return error("STALE_PREVIEW", "digest", "来源或选项已变化，请重新预览。")
        doc.update(document_id=str(uuid4()), version=1)
        receipt = store(db, doc)
    else:
        key, version = request["document_id"], request["version"]
        doc = load(db, key, version)
        if op == "document.get":
            return dict(document=doc)
        if op == "document.check":
            return dict(issues=review(db, current, doc))
        if op == "document.diff":
            previous = load(db, key, request["previous"])
            return dict(diff="\n".join(difflib.unified_diff(lines(previous), lines(doc), lineterm="")))
        if op == "document.export":
            doc["warnings"] = review(db, current, doc)
            receipt = publish(folder, doc)
        else:
            latest = db.execute("SELECT MAX(version) FROM manuscripts WHERE id=?", (key,)).fetchone()[0]
            if version != latest:
                return error("STALE_DOCUMENT", "version", "已有新版，保留当前草稿并比较后再修改。")
            failure = update(doc, request["changes"])
            if failure:
                return failure
            doc["version"] += 1
            receipt = store(db, doc)
    if "error" in receipt:
        return receipt
    audit.record(db, request, current["revision"], scoped, receipt)
    return receipt
