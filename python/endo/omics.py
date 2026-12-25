"""Immutable project-scoped matrix analyses. No model or transport dependencies."""
import csv
import json
import tempfile
from pathlib import Path
from uuid import uuid4

from . import audit
from .plate_tools import error

READ = {"omics.inspect", "omics.preview", "omics.catalog", "omics.get"}
OPS = READ | {"omics.template", "omics.analyze", "omics.export"}


def catalog(db):
    templates, runs = [], []
    if audit.exists(db, "matrix_templates"):
        templates = [dict(name=name, rules=json.loads(rules)) for name, rules in
                     db.execute("SELECT name,rules FROM matrix_templates ORDER BY rowid DESC")]
    if audit.exists(db, "matrix_runs"):
        runs = [dict(run_id=key, revision=rev, comparison=json.loads(opts)) for key, rev, opts in
                db.execute("SELECT id,revision,options FROM matrix_runs ORDER BY rowid DESC")]
    return dict(templates=templates, runs=runs)


def load(db, key):
    row = None
    if audit.exists(db, "matrix_runs"):
        row = db.execute("SELECT revision,options,rules,matrix,result FROM matrix_runs WHERE id=?",
                         (key,)).fetchone()
    if not row:
        raise ValueError
    return dict(run_id=key, source_revision=row[0], comparison=json.loads(row[1]),
                rules=json.loads(row[2]), matrix=json.loads(row[3]), result=json.loads(row[4]))


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def spreadsheet(value):
    if isinstance(value, list):
        value = " | ".join(value)
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def export(folder, run):
    from . import omics_plots, omics_stats

    folder.mkdir(exist_ok=True)
    name = "omics-" + str(uuid4())
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        stage = Path(tmp) / name
        stage.mkdir()
        omics_plots.export(run["result"], run["comparison"], stage)
        data = dict(matrix=run["matrix"], options=run["comparison"], rules=run["rules"],
                    run_id=run["run_id"], source_revision=run["source_revision"])
        (stage / "analysis-input.json").write_text(encode(data), encoding="utf8")
        (stage / "analyze.py").write_bytes(Path(omics_stats.__file__).with_suffix(".py").read_bytes())
        for table in ("rows", "samples"):
            rows = run["result"][table]
            with (stage / (table + ".csv")).open("w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f)
                writer.writerow(rows[0])
                writer.writerows([spreadsheet(row[k]) for k in rows[0]] for row in rows)
        files = sorted(name + "/" + p.name for p in stage.iterdir() if p.is_file())
        stage.rename(folder / name)
    return dict(filename=name, files=files, run_id=run["run_id"])


def dispatch(db, request, folder, scoped):
    from . import matrix

    op = request["op"]
    if op not in READ and not request.get("request_id"):
        raise ValueError
    revision = request["revision"]
    if op == "omics.catalog":
        return catalog(db)
    if op in ("omics.get", "omics.export"):
        run = load(db, request["run_id"])
        if op == "omics.get":
            from . import omics_plots
            run["sha256"] = run.pop("matrix")["sha256"]
            return dict(run, **omics_plots.render(run["result"], run["comparison"]))
        receipt = export(folder, run)
    else:
        file = request["file"]
        try:
            if op == "omics.inspect":
                return matrix.inspect_file(file, request["sheet"])
            rules = request["rules"]
            if not isinstance(rules, dict) or set(rules) - {
                    "sheet", "layout", "header", "id", "group", "first", "feature",
                    "value", "signature", "missing", "groups"}:
                raise ValueError("映射中有未知字段，请重新设置。")
            if any(type(rules[k]) is not int or rules[k] < 1 for k in ("first", "feature", "value") if k in rules):
                raise ValueError("请填写有效列号。")
            if "groups" in rules and (not isinstance(rules["groups"], list)
                                      or not all(isinstance(g, str) for g in rules["groups"])):
                raise ValueError("请检查手动填写的组名。")
            parsed = matrix.parse(file, rules)
        except ValueError as exc:
            return error("INVALID_MATRIX", "file", str(exc) or "检查文件格式与映射。")
        if op == "omics.preview":
            return parsed
        if op == "omics.template":
            name = request["template"]
            if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80:
                raise ValueError
            # Never carry manually entered sample assignments to another file.
            saved = dict(rules, signature=parsed["signature"])
            saved.pop("groups", None)
            db.execute("CREATE TABLE IF NOT EXISTS matrix_templates(name TEXT PRIMARY KEY,rules TEXT)")
            if not db.execute("INSERT OR IGNORE INTO matrix_templates VALUES(?,?)",
                              (name.strip(), encode(saved))).rowcount:
                return error("TEMPLATE_EXISTS", "template", "模板已存在，请换一个名称。")
            receipt = dict(template=name.strip())
        else:
            from . import omics_stats
            options = request["comparison"]
            if not isinstance(options, dict) or set(options) != {
                    "control", "case", "scale", "kind", "fold", "fdr", "blank", "qc"}:
                return error("INVALID_COMPARISON", "comparison", "请核对比较字段，未设置的组名填空字符串。")
            try:
                result = omics_stats.analyze(parsed, options)
            except ValueError as exc:
                return error("INVALID_COMPARISON", "comparison", str(exc) or "检查分组和数值尺度。")
            key = str(uuid4())
            db.execute("""CREATE TABLE IF NOT EXISTS matrix_runs(
                       id TEXT PRIMARY KEY, revision INTEGER, options TEXT, rules TEXT,
                       matrix TEXT, result TEXT, source TEXT)""")
            db.execute("INSERT INTO matrix_runs VALUES(?,?,?,?,?,?,?)",
                       (key, revision, encode(options), encode(rules), encode(parsed), encode(result), encode(file)))
            receipt = dict(run_id=key, sha256=parsed["sha256"])
    audit.record(db, request, revision, scoped, receipt)
    return receipt
