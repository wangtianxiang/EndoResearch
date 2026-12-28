import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from python.endo.plate_tools import Grant
from python.endo.projects import call_tool, handle
from python.endo.tools import TOOLS


@pytest.fixture(scope="module")
def contracts():
    folder = Path(__file__).resolve().parents[1] / "contracts"
    registry = Registry()
    for path in folder.glob("*.schema.json"):
        schema = json.loads(path.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        registry = registry.with_resource(path.as_uri(), Resource.from_contents(schema))
    return [Draft202012Validator({"$ref": (folder / name).as_uri()}, registry=registry,
                                format_checker=Draft202012Validator.FORMAT_CHECKER)
            for name in ("tool.schema.json", "tool-result.schema.json")]


@pytest.fixture
def project(tmp_path):
    return handle(tmp_path, dict(op="create", title="Synthetic", draft="hidden note", name="hidden name"))


def test_contracts_and_shared_revisions(tmp_path, project, contracts):
    inputs, outputs = contracts
    key = project["id"]
    from python.endo.protocol import schemas
    _, results = schemas(key)
    seen = set()

    def send(tool, **fields):
        seen.add(tool)
        request = dict(tool=tool, project_id=key, **fields)
        inputs.validate(request)
        assert not inputs.is_valid(dict(request, allow_write=True))
        if TOOLS[tool].write:
            denied = call_tool(tmp_path, Grant(key), request)
            outputs.validate(denied)
            assert denied["error"] == "PERMISSION_DENIED"
        result = call_tool(tmp_path, Grant(key, True), request)
        outputs.validate(result)
        if "error" not in result:
            Draft202012Validator(results[tool]).validate(result)
        assert "hidden" not in json.dumps(result)
        return result

    assert send("qpcr_plan", expected_revision=1, plate=1)["data"]["plate_count"] == 1
    source = dict(format="csv", content="c2FtcGxlLGdlbmUsY3QKQSxCLDIy")
    preview = send("qpcr_import", expected_revision=1, file=source, mapping={})
    assert preview["data"]["rows"][0]["ct"] == "22"
    assert send("qpcr_import", expected_revision=1, file=dict(source, content=""), mapping={})["error"] == "INVALID_QPCR"
    assert "design" not in send("project_open")["data"]
    context = send("project_get_context")["data"]
    assert context["experiment_id"] == project["experiment_id"]
    assert send("sample_list")["data"] == project["roster"]
    design = dict(context["design"], n="7")
    update = dict(expected_revision=1, request_id="design", design=design)
    first = send("experiment_update", **update)
    assert first["revision"] == 2
    assert len(send("sample_list")["data"]["samples"]) == 28
    assert send("plate_design", expected_revision=2, mode="sequential", request_id="arrange")["revision"] == 3
    plate = dict(object_id="plate01")
    start = send("plate_get", **plate)
    move = {"mode": "swap", "from": "A1", "to": "A2"}
    moved = send("plate_move", **plate, expected_revision=3, request_id="swap", args=move)
    assert moved["wells"][1] == start["wells"][0]
    locked = send("plate_lock", **plate, expected_revision=4, request_id="lock", well="A1")
    assert locked["locked"] == [0]
    assert send("history_undo", expected_revision=5, request_id="undo")["revision"] == 6
    assert send("plate_get", **plate)["locked"] == []
    assert send("experiment_update", **update) == first
    assert send("history_undo", expected_revision=6, request_id="design")["error"] == "REQUEST_ID_REUSED"
    stale = send("history_undo", expected_revision=4, request_id="late")
    assert stale["retryable"] and stale["revision"] == 6
    shared = handle(tmp_path, dict(op="open", id=key))
    assert shared["draft"] == project["draft"] and shared["name"] == project["name"]
    assert shared["design"] == design

    query = dict(expected_revision=6, plate=1, scope="all")
    report = send("mix_calculate", **query)
    assert report["data"]["total"] == "30800"
    export = send("mix_export", request_id="csv", **query)
    assert export["data"] == report["data"]
    assert send("mix_export", request_id="csv", **query) == export
    folder = tmp_path / key
    assert [p.name for p in (folder / "exports").iterdir()] == export["artifact_refs"]
    (folder / "raw" / "hidden.csv").write_bytes(b"1,2")
    assert send("raw_index", expected_revision=6, request_id="raw")["data"] == {"file_count": 1}
    events = send("project_changes", after=6)
    assert events["revision"] == 6
    assert [e["op"] for e in events["data"]["events"]] == ["mix.export", "index_raw"]
    assert events["data"]["events"][0]["artifact"] == export["artifact_refs"][0]
    assert send("project_changes", after=events["data"]["cursor"])["data"]["events"] == []
    from base64 import b64encode
    from test_analysis import CSV, OPTIONS
    data = dict(file=dict(format="csv", content=b64encode(CSV.encode()).decode()), mapping={}, expected_revision=6)
    qc = send("qpcr_qc", **data)["data"]
    opts = dict(OPTIONS, sha256=qc["sha256"])
    assert send("qpcr_analyze", **data, options=dict(opts, reviewed=False), request_id="no")["error"] == "QC_REQUIRED"
    saved = send("qpcr_analyze", **data, options=opts, request_id="yes")
    assert send("qpcr_analyze", **data, options=opts, request_id="yes") == saved
    run_id = saved["data"]["run_id"]
    assert [r["run_id"] for r in send("analysis_list", expected_revision=6)["data"]["runs"]] == [run_id]
    assert send("analysis_get", expected_revision=6, run_id=run_id)["data"]["baseline"] == 10
    assert send("stats_run", expected_revision=6, run_id=run_id, method="welch")["data"]["comparisons"]
    plot_query = dict(expected_revision=6, run_id=run_id)
    spec = dict(kind="scatter", order=["L", "V"], title="T", ylabel="Expression", color="#008888",
                error="sd", width=720, height=480, font=11)
    image = send("figure_preview", **plot_query, spec=spec)["data"]
    assert image["png"].startswith("iVBOR") and len(image["anchors"]) == 4
    assert send("figure_preview", **plot_query, spec=dict(spec, kind="paired"))["error"] == "INVALID_REQUEST"
    v1 = send("figure_create", **plot_query, spec=spec, request_id="chart")["data"]
    v2 = send("figure_update", **plot_query, **v1, spec=dict(spec, error="sem"), request_id="sem")["data"]
    assert send("figure_update", **plot_query, **v1, spec=spec, request_id="late-plot")["error"] == "STALE_FIGURE"
    assert [r["spec"]["error"] for r in send("figure_list", **plot_query)["data"]["figures"]] == ["sem", "sd"]
    out = send("figure_export", **plot_query, **v2, request_id="render")
    assert send("figure_export", **plot_query, **v2, request_id="render") == out
    files = [folder / "exports" / f for f in out["artifact_refs"]]
    assert all(p.stat().st_size for p in files) and len(files) == 4
    assert files[2].read_bytes().startswith(b"%PDF")
    assert run_id in files[3].read_text(encoding="utf-8-sig")
    plate_request = dict(plate=2, expected_revision=6, request_id="print-plate")
    printed = send("plate_export", **plate_request)
    assert send("plate_export", **plate_request) == printed
    assert send("plate_export", **dict(plate_request, plate=1))["error"] == "REQUEST_ID_REUSED"
    svg, pdf, csv = [folder / "exports" / name for name in printed["artifact_refs"]]
    assert len({svg.parent, pdf.parent, csv.parent}) == 1
    assert "Plate 2" in svg.read_text(encoding="utf8") and pdf.read_bytes().startswith(b"%PDF")
    assert "板 2" in csv.read_text(encoding="utf-8-sig")
    assert printed["data"] == send("mix_calculate", plate=2, expected_revision=6, scope="plate")["data"]
    assert send("plate_export", plate=99, expected_revision=6, request_id="invalid")["error"] == "INVALID_REQUEST"
    import base64
    data = (Path(__file__).parents[1] / "docs/user/examples/omics.csv").read_bytes()
    source = dict(format="csv", content=base64.b64encode(data).decode())
    assert send("omics_inspect", expected_revision=6, file=source, sheet="")["data"]["sheets"] == ["CSV"]
    rules = dict(layout="features", header=1, group=2, id=1, first=2)
    params = dict(expected_revision=6, file=source, rules=rules)
    matrix = send("omics_preview", **params)["data"]
    assert matrix["groups"].count("QC") == 2
    assert send("omics_preview", **dict(params, expected_revision=5))["error"] == "STALE_REVISION"
    template = dict(**params, template="Table", request_id="map1")
    saved = send("omics_template", **template)
    assert send("omics_template", **template) == saved
    assert send("omics_template", **dict(template, request_id="map2"))["error"] == "TEMPLATE_EXISTS"
    rule = send("omics_catalog", expected_revision=6)["data"]["templates"][0]["rules"]
    assert rule["signature"] == matrix["signature"]
    comparison = dict(kind="metabolite", scale="linear", control="Control", case="GroupB",
                      qc="QC", blank="Blank", fdr=.05, fold=2)
    create = dict(params, rules=rule, comparison=comparison, request_id="omics-run")
    run = send("omics_analyze", **create)
    assert send("omics_analyze", **create) == run
    assert send("omics_analyze", **dict(create, comparison=dict(comparison, fold=1)))["error"] == "REQUEST_ID_REUSED"
    omics_query = dict(expected_revision=6, run_id=run["data"]["run_id"])
    report = send("omics_get", **omics_query)["data"]
    assert report["result"]["rows"][0]["fc"] == 2
    assert report["images"]["pca"].startswith("iVBOR")
    exported = send("omics_export", **omics_query, request_id="omics-out")
    assert send("omics_export", **omics_query, request_id="omics-out") == exported
    output = folder / "exports" / exported["data"]["filename"]
    assert (output / "figure-spec.json").is_file() and (output / "replay.py").is_file()
    assert (output / "rows.csv").read_text("utf-8-sig").startswith("feature,")
    subprocess.run([sys.executable, "-I", str(output / "analyze.py")], check=True, timeout=60)
    assert json.loads((output / "analysis-recomputed.json").read_text("utf8"))["rows"] == report["result"]["rows"]
    sources = send("document_catalog", expected_revision=6)["data"]["sources"]
    assert {s["kind"] for s in sources} == {"project", "qpcr", "omics"}
    selection = dict(language="en", style="paper", method="welch", sources=[dict(kind="project", run_id=key)])
    preview = send("document_preview", selection=selection, expected_revision=6)["data"]
    create_doc = dict(expected_revision=6, selection=selection, digest=preview["digest"], request_id="paper")
    assert send("document_create", **dict(create_doc, digest="0"*64))["error"] == "STALE_PREVIEW"
    first_doc = send("document_create", **create_doc)
    assert send("document_create", **create_doc) == first_doc
    version = dict(first_doc["data"], expected_revision=6)
    doc = send("document_get", **version)["data"]["document"]
    assert doc["evidence"][0]["metrics"]["samples"] == 28
    section = dict(index=1, heading="Scope", text="Planned n = [[1:samples]]. Verify 432.", locked=True)
    modified = send("document_update", **version, changes=dict(section=section), request_id="edit")
    assert send("document_update", **version, changes=dict(title="Late"), request_id="late")["error"] == "STALE_DOCUMENT"
    second = dict(modified["data"], expected_revision=6)
    assert send("document_update", **second, changes=dict(section=dict(section,text="Replaced")),
                request_id="locked")["error"] == "LOCKED_SECTION"
    assert "432" in send("document_diff", **second, previous=1)["data"]["diff"]
    assert "432" in str(send("document_check", **second)["data"]["issues"])
    files = send("document_export", **second, request_id="publish")
    assert send("document_export", **second, request_id="publish") == files
    directory = folder / "exports" / files["data"]["filename"]
    assert all((folder / "exports" / p).is_file() for p in files["artifact_refs"])
    uploaded = b64encode((directory / "report.docx").read_bytes()).decode()
    assert "Planned n = 28" in send("document_extract", content=uploaded, expected_revision=6)["data"]["text"]
    assert send("reference_search", expected_revision=6, database="pubmed", query="test",
                consent=True)["error"] == "PERMISSION_DENIED"
    assert send("reference_verify", expected_revision=6, identifier="123", consent=True)["error"] == "PERMISSION_DENIED"
    records = send("reference_parse", expected_revision=6, encoding="csl",
                   bibliography='[{"title":"Demo"}]')["data"]["records"]
    assert "Demo" in send("reference_format", expected_revision=6, encoding="ris", records=records,
                          citation_style="numeric")["data"]["bibliography"]
    proposal = {"mode": "random", "seed": 12}
    assert send("plate_preview", expected_revision=6, proposal=proposal)["data"]["digest"]
    send("plate_templates", expected_revision=6)
    send("plate_template", expected_revision=6, request_id="blue", template="demo")
    assert send("plate_apply", expected_revision=6, proposal=proposal, digest="0"*64,
                request_id="stale")["error"] == "STALE_PREVIEW"
    send("plate_batch", expected_revision=6, batch={"action": "lock", "sources": [99999]}, request_id="batch")
    assert seen == TOOLS.keys()
    assert send("experiment_update", expected_revision=6, request_id="draft",
                design=dict(design, n=""))["warnings"]
    assert send("mix_calculate", **dict(query, expected_revision=7))["error"] == "INVALID_MIX"


def test_read_only_legacy_and_pagination(tmp_path, project):
    key = project["id"]
    path = tmp_path / key / "project.sqlite"
    request = dict(tool="project_changes", project_id=key, after=0)
    with closing(sqlite3.connect(path)) as db:
        db.execute("DROP TABLE project_events")
        db.execute("PRAGMA user_version=3")
        assert call_tool(tmp_path, Grant(key), request)["error"] == "MIGRATION_REQUIRED"
        assert db.execute("PRAGMA user_version").fetchone() == (3,)
        db.execute("PRAGMA user_version=4")
        assert call_tool(tmp_path, Grant(key), request)["data"] == dict(cursor=0, events=[])
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='project_events'").fetchone()
        assert handle(tmp_path, dict(op="save", id=key, revision=1, name="", draft=""))["revision"] == 2
        db.executemany("INSERT INTO project_events(revision,op) VALUES(2,?)", [("index_raw",)] * 100)
        db.commit()
    page = call_tool(tmp_path, Grant(key), request)
    assert page["revision"] == 2 and page["data"]["cursor"] == 100
    assert len(call_tool(tmp_path, Grant(key), dict(request, after=100))["data"]["events"]) == 1
    for invalid in (True, -1, 2**63):
        assert call_tool(tmp_path, Grant(key), dict(request, after=invalid))["error"] == "INVALID_REQUEST"


def test_competing_cli_writes_have_one_winner(tmp_path, project):
    key = project["id"]
    command = [sys.executable, "-m", "endo.cli", str(tmp_path), "--project-id", key, "--allow-write"]
    cwd = Path(__file__).resolve().parents[1] / "python"
    with (subprocess.Popen(command, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as a,
          subprocess.Popen(command, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as b):
        for proc, mode in [(a, "balanced"), (b, "sequential")]:
            payload = dict(tool="plate_design", project_id=key, mode=mode,
                           expected_revision=1, request_id=mode)
            proc.stdin.write(json.dumps(payload).encode())
            proc.stdin.close()
        replies = [json.load(proc.stdout) for proc in (a, b)]
    assert a.returncode == b.returncode == 0
    assert sorted(r.get("error", "") for r in replies) == ["", "STALE_REVISION"]
    assert all(r["revision"] == 2 for r in replies)
    assert handle(tmp_path, dict(op="project.changes", id=key, after=1))["cursor"] == 2


def test_layout_report_fails_atomically(tmp_path, project, monkeypatch):
    from matplotlib.figure import Figure

    key = project["id"]
    command = dict(tool="plate_export", project_id=key, expected_revision=1, plate=1, request_id="retry")
    grant = Grant(key, True)
    original = Figure.savefig

    def interrupt(self, path, **kwargs):
        if path.suffix == ".pdf":
            raise OSError
        original(self, path, **kwargs)

    monkeypatch.setattr(Figure, "savefig", interrupt)
    assert call_tool(tmp_path, grant, command)["error"] == "INVALID_REQUEST"
    assert not list((tmp_path / key / "exports").iterdir())
    monkeypatch.undo()
    receipt = call_tool(tmp_path, grant, command)
    assert len(receipt["artifact_refs"]) == 3
    assert receipt == call_tool(tmp_path, grant, command)
    assert len(list((tmp_path / key / "exports").iterdir())) == 1
