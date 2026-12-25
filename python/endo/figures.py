"""Versioned expression plots. Only reviewed run points are accepted."""
import base64
import csv
import io
import json
from pathlib import Path
import re
import tempfile
from uuid import uuid4

from . import analysis, audit
from .plate_tools import error

READ = {"figure.list", "figure.preview"}
OPS = READ | {"figure.create", "figure.update", "figure.export"}


def validate(spec, run):
    keys = {"kind", "error", "color", "title", "ylabel", "width", "height", "font", "order"}
    if not isinstance(spec, dict) or spec.keys() != keys:
        raise ValueError
    if (spec["kind"] not in ("scatter", "bar", "paired") or spec["error"] not in ("sd", "sem")
            or not re.fullmatch("#[0-9a-fA-F]{6}", spec["color"])
            or any(not isinstance(spec[k], str) or len(spec[k]) > 80 for k in ("title", "ylabel"))
            or any(type(spec[k]) is not int or not low <= spec[k] <= high
                   for k, low, high in (("width", 480, 2400), ("height", 360, 1800), ("font", 8, 20)))
            or not isinstance(spec["order"], list)
            or sorted(spec["order"]) != sorted(g["group"] for g in run["summary"])):
        raise ValueError
    if spec["kind"] == "paired":
        keys = {(p["pair"], p["group"]) for p in run["points"]}
        if (any(not k for k, _ in keys) or len(keys) != len(run["points"]) or len(spec["order"]) < 2
                or len(keys) != len({k for k, _ in keys}) * len(spec["order"])):
            raise ValueError


def report_font():
    from matplotlib import font_manager
    fonts = {f.name for f in font_manager.fontManager.ttflist}
    preferred = ("Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "Noto Sans CJK JP")
    return next((f for f in preferred if f in fonts), "DejaVu Sans")


def render(run, spec, formats):
    from matplotlib import rc_context
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    font = report_font()
    with rc_context({"font.family": font, "font.size": spec["font"], "pdf.fonttype": 3 if font.startswith("Noto Sans CJK") else 42,
                     "text.usetex": False, "text.parse_math": False, "svg.fonttype": "path"}):
        fig = Figure(figsize=(spec["width"]/100, spec["height"]/100), dpi=100, layout="constrained")
        FigureCanvasAgg(fig)
        ax = fig.subplots()
        ax.set_axisbelow(True)
        ax.grid(axis="y", color="#e0e9ee")
        ax.spines[["top", "right"]].set_visible(False)
        labels, positions, pairs = [], [], {}
        groups = {g["group"]: g for g in run["summary"]}
        for i, name in enumerate(spec["order"]):
            g = groups[name]
            labels.append(f"{name}\nn={g['n']}")
            points = [p for p in run["points"] if p["group"] == name]
            if spec["kind"] == "bar":
                ax.bar(i, g["mean"], width=.64, color=spec["color"], alpha=.2)
            for j, p in enumerate(points):
                x = i + (.36 * (j / max(1, len(points)-1) - .5) if len(points) > 1 else 0)
                positions.append((x, p))
                if spec["kind"] == "paired":
                    pairs.setdefault(p["pair"], []).append((x, p["expression"]))
            ax.hlines(g["mean"], i-.27, i+.27, colors="#182f42", lw=2, zorder=4)
            if g[spec["error"]] is not None:
                ax.errorbar(i, g["mean"], yerr=g[spec["error"]], color="#182f42", capsize=5, zorder=3)
        for pair in pairs.values():
            ax.plot(*zip(*pair), color="#97a9b8", lw=1, zorder=1)
        ax.scatter([x for x, _ in positions], [p["expression"] for _, p in positions],
                   color=spec["color"], edgecolors="white", zorder=2)
        ax.set_xticks(range(len(labels)), labels, rotation=25 if len(labels) > 5 else 0)
        ax.set_xlim(-.55, len(labels)-.45)
        ax.set_ylabel(spec["ylabel"])
        ax.set_title(spec["title"])
        excluded = len(run["options"]["exclude"]) + len(run["skipped"])
        ax.set_xlabel(f"2^(-ΔΔCt)  •  mean ± {spec['error'].upper()}  •  excluded wells: {excluded}"
                      f"  •  incomplete samples: {len(run['incomplete'])}")
        images = {}
        for fmt in formats:
            out = io.BytesIO()
            fig.savefig(out, format=fmt, dpi=100)
            images[fmt] = out.getvalue()
        fig.canvas.draw()
        anchors = []
        for x, point in positions:
            px, py = ax.transData.transform((x, point["expression"]))
            anchors.append(dict(sample=point["sample"], x=float(px/spec["width"]), y=float(1-py/spec["height"])))
        return images, anchors


def export(folder, run, spec):
    images, _ = render(run, spec, ["svg", "png", "pdf"])
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(["run_id", "sha256", "sample", "group", "pair", "delta_ct", "ddct", "expression", "sources"])
    for p in run["points"]:
        values = [run["run_id"], run["qc"]["sha256"], p["sample"], p["group"], p["pair"],
                  p["delta"], p["ddct"], p["expression"], "|".join(p["sources"])]
        writer.writerow(["'" + s if isinstance(s, str) and s.startswith(("=", "+", "-", "@")) else s
                         for s in values])
    images["csv"] = buffer.getvalue().encode("utf-8-sig")
    folder.mkdir(exist_ok=True)
    name = "expression-" + str(uuid4())
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        stage = Path(tmp) / name
        stage.mkdir()
        for fmt, raw in images.items():
            (stage / ("figure." + fmt)).write_bytes(raw)
        stage.rename(folder / name)
    return [name + "/figure." + fmt for fmt in images]


def dispatch(db, request, folder, scoped):
    op = request["op"]
    run = analysis.get(db, request["run_id"])
    rows = []
    if audit.exists(db, "figures"):
        rows = db.execute("SELECT id,version,spec FROM figures WHERE run_id=? ORDER BY rowid DESC",
                          (run["run_id"],)).fetchall()
    if op == "figure.list":
        return dict(figures=[dict(figure_id=i, version=v, spec=json.loads(s)) for i, v, s in rows])
    spec = request.get("spec")
    if op in ("figure.update", "figure.export"):
        versions = [(v, s) for i, v, s in rows if i == request["figure_id"]]
        if not versions or type(request["version"]) is not int or request["version"] < 1:
            raise ValueError
        if op == "figure.update" and versions[0][0] != request["version"]:
            return error("STALE_FIGURE", "version", "已有新版，请重新选择图形。")
        if op == "figure.export":
            spec = json.loads(dict(versions)[request["version"]])
    validate(spec, run)
    if op == "figure.preview":
        images, anchors = render(run, spec, ["png"])
        return dict(png=base64.b64encode(images["png"]).decode(), anchors=anchors)
    if op == "figure.export":
        files = export(folder, run, spec)
        receipt = dict(files=files, filename=files[0].split("/")[0], figure_id=request["figure_id"],
                       version=request["version"])
        db.execute("CREATE TABLE IF NOT EXISTS figure_exports(id TEXT,version INTEGER,path TEXT,revision INTEGER)")
        db.execute("INSERT INTO figure_exports VALUES(?,?,?,?)",
                   (receipt["figure_id"], receipt["version"], receipt["filename"], request["revision"]))
    else:
        db.execute("""CREATE TABLE IF NOT EXISTS figures(id TEXT, version INTEGER, run_id TEXT,
                   spec TEXT, revision INTEGER, PRIMARY KEY(id,version))""")
        key = request["figure_id"] if op == "figure.update" else str(uuid4())
        version = request["version"] + 1 if op == "figure.update" else 1
        db.execute("INSERT INTO figures VALUES(?,?,?,?,?)",
                   (key, version, run["run_id"], json.dumps(spec), request["revision"]))
        receipt = dict(figure_id=key, version=version)
    audit.record(db, request, request["revision"], scoped, receipt)
    return receipt
