"""Expression analysis from a reviewed, immutable input snapshot."""
import base64
from collections import defaultdict
from decimal import Decimal
import json
import math
from statistics import mean, stdev
from uuid import uuid4

from . import audit, preview
from .plate_tools import error

READ = {"qpcr.qc", "analysis.list", "analysis.get", "stats.run"}
OPS = READ | {"qpcr.analyze"}


def qc(data):
    groups = defaultdict(list)
    for row in data["rows"]:
        groups[row["plate"], row["sample"], row["gene"], row["role"]].append(row)
    checks = []
    for (plate, sample, gene, role), rows in groups.items():
        valid = [Decimal(r["ct"]) for r in rows if not r["issues"]]
        flags = sorted({flag for r in rows for flag in r["issues"]})
        spread = max(valid) - min(valid) if valid else None
        if spread is not None and spread > Decimal("0.50"):
            flags.append("复孔极差超过 0.50")
        if role == "ntc" and valid:
            flags.append("NTC 有扩增")
        checks.append(dict(plate=plate, sample=sample, gene=gene, role=role, flags=flags,
                           spread=str(spread) if spread is not None else None,
                           sources=[f"{r['line']}:{r['column']}" for r in rows]))
    return dict(sha256=data["sha256"], checks=checks, melt="未评估")


def normalize(rows, options):
    ref, target, control = (options[k] for k in ("reference", "target", "control"))
    if not all(isinstance(s, str) and s.strip() for s in (ref, target, control)) or ref == target:
        raise ValueError
    values = defaultdict(list)
    meta, sources = {}, defaultdict(list)
    exclusions = options["exclude"]
    if (not isinstance(exclusions, list) or not set(exclusions) <=
            {f"{r['line']}:{r['column']}" for r in rows}):
        raise ValueError
    excluded = set(exclusions)
    skipped = []
    plates = set()
    for row in rows:
        key = f"{row['line']}:{row['column']}"
        if row["role"] not in ("sample", "ntc", "calibrator"):
            return error("QC_REQUIRED", "role", "请核对角色列。")
        if key in excluded or row["role"] != "sample" or row["gene"] not in (ref, target):
            continue
        sample = row["sample"]
        identity = (row["group"], row["pair"], row["batch"])
        if not identity[0] or meta.setdefault(sample, identity) != identity:
            return error("SAMPLE_IDENTITY", "sample", "请核对样本分组、批次及配对标识。")
        if row["issues"]:
            if set(row["issues"]) - {"未扩增", "缺失"}:
                return error("QC_REQUIRED", "exclude", "请排除或修正无效孔和重复孔。")
            skipped.append(key)
            continue
        plates.add(row["plate"])
        values[sample, row["gene"]].append(Decimal(row["ct"]))
        sources[sample].append(key)
    if len(plates) > 1 and options.get("calibrated") is not True:
        return error("QC_REQUIRED", "calibrated", "请先确认跨板已校准且可比。")
    points, incomplete = [], []
    for sample, (group, pair, batch) in meta.items():
        a, b = values[sample, target], values[sample, ref]
        if not a or not b:
            incomplete.append(sample)
            continue
        delta = mean(a) - mean(b)
        if abs(delta) > 500:
            raise ValueError
        points.append(dict(sample=sample, group=group, pair=pair, batch=batch,
                           delta=float(delta), sources=sources[sample]))
    baseline = [p["delta"] for p in points if p["group"] == control]
    if not baseline:
        return error("NO_CONTROL", "control", "没有内参和目标均有效的对照样本。")
    center = mean(baseline)
    groups = defaultdict(list)
    for p in points:
        p["ddct"] = p["delta"] - center
        p["expression"] = 2 ** -p["ddct"]
        groups[p["group"]].append(p["expression"])
    summary = []
    for group, numbers in groups.items():
        n = len(numbers)
        sd = stdev(numbers) if n > 1 else None
        summary.append(dict(group=group, n=n, mean=mean(numbers), sd=sd,
                            sem=sd / math.sqrt(n) if n > 1 else None))
    return dict(baseline=center, points=points, summary=summary, incomplete=incomplete, skipped=skipped)


def get(db, run_id):
    if not isinstance(run_id, str) or not audit.exists(db, "expression_runs"):
        raise ValueError
    row = db.execute("SELECT report FROM expression_runs WHERE id=?", (run_id,)).fetchone()
    if not row:
        raise ValueError
    return json.loads(row[0])


def dispatch(db, request, project, scoped):
    op = request["op"]
    if op == "analysis.list":
        rows = db.execute("SELECT id,revision,target FROM expression_runs ORDER BY rowid DESC") if (
            audit.exists(db, "expression_runs")) else []
        return dict(runs=[dict(run_id=i, source_revision=r, target=t) for i, r, t in rows])
    if op in ("analysis.get", "stats.run"):
        run = get(db, request["run_id"])
        if op == "analysis.get":
            return run
        from .inference import compare
        return compare(run, request["method"])
    data = preview.read(request["file"], request["mapping"], project["design"]["qpcr"]["size"])
    if data["errors"] or not data["rows"]:
        return error("INVALID_QPCR", "file", "请先完成文件预览和列映射。")
    check = qc(data)
    if op == "qpcr.qc":
        return check
    opts = request["options"]
    fields = {"target", "reference", "control", "reason", "exclude", "reviewed", "calibrated", "sha256"}
    if (not isinstance(opts, dict) or opts.keys() != fields or opts.get("reviewed") is not True
            or type(opts["calibrated"]) is not bool
            or opts.get("sha256") != data["sha256"] or not isinstance(opts.get("reason"), str)
            or not 1 <= len(opts["reason"].strip()) <= 500):
        return error("QC_REQUIRED", "options", "请核对数据和复孔，记录保留或排除理由。")
    report = normalize(data["rows"], opts)
    if "error" in report:
        return report
    run_id = str(uuid4())
    report.update(run_id=run_id, source_revision=project["revision"], engine="expression-1",
                  options=opts, qc=check, mapping=data["mapping"], rows=data["rows"])
    db.execute("""CREATE TABLE IF NOT EXISTS expression_runs(
        id TEXT PRIMARY KEY, revision INTEGER, target TEXT, report TEXT, original BLOB,
        created TEXT DEFAULT CURRENT_TIMESTAMP)""")
    db.execute("INSERT INTO expression_runs(id,revision,target,report,original) VALUES(?,?,?,?,?)",
               (run_id, project["revision"], opts["target"], json.dumps(report, allow_nan=False),
                base64.b64decode(request["file"]["content"])))
    receipt = dict(run_id=run_id)
    audit.record(db, request, project["revision"], scoped, receipt)
    return receipt
