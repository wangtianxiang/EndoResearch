import base64
import json
from pathlib import Path
import sqlite3

import pytest

from python.endo import evidence
from python.endo.projects import handle


def source(name):
    data = (Path(__file__).parents[1] / "docs/user/examples" / name).read_bytes()
    return dict(content=base64.b64encode(data).decode("ascii"), format="csv")


@pytest.fixture
def project(tmp_path):
    return handle(tmp_path, dict(op="create", title="Synthetic", draft="hidden notes", name="hidden name"))


@pytest.fixture
def db(tmp_path, project):
    path = tmp_path / project["id"] / "project.sqlite"
    conn = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    try:
        yield conn
    finally:
        conn.close()


def expression(tmp_path, project):
    args = dict(id=project["id"], revision=1, file=source("demo.csv"), mapping={})
    qc = handle(tmp_path, dict(args, op="qpcr.qc"))
    options = dict(reference="Ref", target="Target", control="Control", reviewed=True, calibrated=False,
                   sha256=qc["sha256"], exclude=[], reason="Keep synthetic observations")
    return handle(tmp_path, dict(args, op="qpcr.analyze", request_id="qpcr", options=options))["run_id"]


def matrix(tmp_path, project):
    rules = dict(layout="features", header=1, group=2, id=1, first=2)
    comparison = dict(kind="metabolite", scale="linear", control="Control", case="GroupB",
                      qc="QC", blank="Blank", fdr=.05, fold=2)
    return handle(tmp_path, dict(id=project["id"], revision=1, request_id="omics", op="omics.analyze",
                                 file=source("omics.csv"), rules=rules, comparison=comparison))["run_id"]


def selection(*sources):
    return dict(style="paper", language="en", method="welch",
                sources=[dict(kind=k, run_id=i) for k, i in sources])


def test_selected_evidence_and_english_manuscript(tmp_path, db, project):
    qpcr, omics = expression(tmp_path, project), matrix(tmp_path, project)
    assert [s["run_id"] for s in evidence.catalog(db, project)] == [project["id"], qpcr, omics]
    choice = selection(("qpcr", qpcr), ("omics", omics))
    doc = evidence.generate(db, project, choice)
    assert db.total_changes == 0
    assert doc["evidence"] == evidence.provenance(db, project, choice)
    assert "hidden" not in json.dumps(doc, allow_nan=False)
    assert [s["heading"] for s in doc["sections"]][:4] == ["Abstract", "Introduction", "Methods", "Results"]
    text = "\n".join(s["text"] for s in doc["sections"])
    for token in ("[S1]", "[S2]", "Keep synthetic observations", "Welch", "95% CI", "Benjamini", "GroupB",
                  "3 met both thresholds", "PC1 72.76%", "PC2 21.14%", qpcr, omics):
        assert token in text
    stats = doc["evidence"][0]["metrics"]
    assert stats["mean_1"] == 1.25 and stats["mean_2"] == 2.5 and stats["n"] == 4 and stats["qc_flags"] == 1
    assert stats["effect_1"] == -1 and stats["low_1"] < 0 < stats["high_1"]
    assert stats["p_1"] == pytest.approx(.5527864045)
    differential = doc["evidence"][1]["metrics"]
    assert differential["features"] == differential["tested"] == 6
    assert differential["significant"] == 3 and differential["missing"] == 1
    assert differential["feature_1"] == "F01" and differential["fc_1"] == 2
    assert differential["fdr_1"] == pytest.approx(.00153130049665)
    assert len(doc["figures"]) == 4
    for image in doc["figures"]:
        assert base64.b64decode(image["png"], validate=True).startswith(b"\x89PNG")
    assert all(len(row) == len(table["headers"]) and all(isinstance(v, str) for v in row)
               for table in doc["tables"] for row in table["rows"])


def test_chinese_report_uses_latest_figure_and_warns_about_method(tmp_path, db, project):
    key = expression(tmp_path, project)
    choice = dict(selection(("qpcr", key)), method="paired", style="report", language="zh")
    previous = evidence.provenance(db, project, choice)
    assert previous[0]["version"] == 0
    spec = dict(kind="bar", order=["GroupB", "Control"], title="Saved", ylabel="Expression",
                color="#008888", error="sd", width=720, height=480, font=11)
    plot = dict(id=project["id"], revision=1, run_id=key, spec=spec)
    first = handle(tmp_path, dict(plot, op="figure.create", request_id="plot"))
    second = handle(tmp_path, dict(plot, **first, op="figure.update", request_id="plot-update"))
    saved = handle(tmp_path, dict(id=project["id"], revision=1, op="save", name="", draft=""))
    doc = evidence.generate(db, saved, choice)
    assert doc["evidence"][0]["figure_id"] == second["figure_id"]
    assert doc["evidence"][0]["version"] == 2
    assert doc["evidence"][0]["revision"] == 1
    assert doc["evidence"][0]["metrics"]["method"] == "none"
    assert "p_1" not in doc["evidence"][0]["metrics"]
    assert any("所选检验不适用" in warning for warning in doc["warnings"])
    assert any("当前修订 2" in warning for warning in doc["warnings"])
    assert "SD" in doc["figures"][0]["caption"]
    assert len(doc["tables"]) == 1


def test_design_only_no_fabricated_measurements(db, project):
    source_id = project["id"]
    choice = dict(selection(("project", source_id)), style="meeting", language="zh")
    doc = evidence.generate(db, project, choice)
    assert doc["evidence"][0]["metrics"]["samples"] == 24
    assert not doc["figures"] and len(doc["tables"][0]["rows"]) == 4
    assert any("无法推断实验结果" in s["text"] for s in doc["sections"])
    reserved = dict(project, design=dict(project["design"], source="[[1:samples]]"))
    with pytest.raises(ValueError):
        evidence.generate(db, reserved, choice)
    changed = dict(project, design=dict(project["design"], batch="B"))
    assert evidence.provenance(db, changed, choice)[0]["sha256"] != doc["evidence"][0]["sha256"]
    for invalid in [dict(choice, language="other"), dict(choice, method="unknown"), selection(),
                    selection(("project", source_id), ("project", source_id)), selection(("project", "another")),
                    selection(("qpcr", "missing")), selection(("omics", "missing")), selection(("raw", source_id))]:
        with pytest.raises(ValueError):
            evidence.generate(db, project, invalid)


def test_nonfinite_saved_result_rejected(tmp_path, project, db):
    key = expression(tmp_path, project)
    with sqlite3.connect(tmp_path / project["id"] / "project.sqlite") as writer:
        raw = writer.execute("SELECT report FROM expression_runs WHERE id=?", (key,)).fetchone()[0]
        run = json.loads(raw)
        run["summary"][0]["mean"] = float("nan")
        writer.execute("UPDATE expression_runs SET report=? WHERE id=?", (json.dumps(run), key))
    writer.close()
    with pytest.raises(ValueError):
        evidence.provenance(db, project, selection(("qpcr", key)))
