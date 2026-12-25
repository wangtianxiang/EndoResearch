import base64
import io
from decimal import Decimal

import pytest
from openpyxl import Workbook
from python.endo import preview, qpcr
from python.endo.projects import handle


@pytest.fixture
def project(tmp_path):
    return handle(tmp_path, dict(op="create", title="Expression"))


def test_full_plate_and_controls(tmp_path, project):
    config = dict(qpcr.defaults(), targets="A,B,C,D,E,F")
    saved = handle(tmp_path, dict(op="save", id=project["id"], revision=1, name="", draft="",
                                 design=dict(project["design"], n="24", qpcr=config)))
    reopened = handle(tmp_path, dict(op="open", id=saved["id"]))
    assert reopened["design"]["qpcr"] == config
    result = qpcr.plan(reopened, 6)
    assert result["plate_count"] == 6
    assert len(result["wells"]) == 384 and result["wells"][-1]["well"] == "P24"
    assert all(row["used"] == "48" and row["remaining"] == "-8" for row in result["balances"])
    assert "库存不足" in result["warnings"][0]
    reopened["design"]["qpcr"]["ntc"] = "1"
    plan = qpcr.plan(reopened, 1)
    assert plan["plate_count"] > 6 and "容量不足" in plan["warnings"][-1]
    assert len(plan["wells"]) <= 384
    assert handle(tmp_path, dict(op="undo", id=saved["id"], revision=2))["design"] == project["design"]


def test_local_reference_and_master_mix(project):
    p = project["design"]["qpcr"]
    p.update(size="96", scope="local", ntc="1", targets="A")
    plan = qpcr.plan(project, 1)
    assert plan["plate_count"] == 2
    assert all(row["used"] == "8" for row in plan["balances"])
    for page in (1, 2):
        report = qpcr.plan(project, page)
        wells = report["wells"]
        assert {w["sample_id"] for w in wells if w["role"] == "target"} == {
            w["sample_id"] for w in wells if w["role"] == "reference"}
        assert [w["sample_id"] for w in wells if w["role"] == "ntc"] == [None, None]
        for recipe in report["recipes"]:
            assert Decimal(recipe["water"]) == 7 * recipe["count"] * Decimal("1.1")
            assert Decimal(recipe["mix"]) == 11 * recipe["count"]
            assert recipe["ntc_water"] == "2"


@pytest.mark.parametrize("params", [dict(template="0"), dict(reaction="12"), dict(targets="a,A"),
                                    dict(extra="-1"), dict(stock="NaN"), dict(ntc="1.2")])
def test_invalid_inputs(project, params):
    project["design"]["qpcr"].update(params)
    assert qpcr.plan(project, 1)["errors"]


def test_impossible_reference_capacity(project):
    project["design"]["qpcr"].update(size="96", repeats="4")
    assert "容量不足" in qpcr.plan(project, 1)["errors"][0]


def upload(raw, kind="csv"):
    return dict(content=base64.b64encode(raw).decode(), format=kind)


def test_preview_sources_and_duplicates():
    lines = ["S,G,Well,Plate,Cq", "V,A,A01,1,22", "V,A,a1,1,Undetermined", "V,A,A1,2,"]
    book = Workbook()
    for line in lines:
        book.active.append(line.split(","))
    data = io.BytesIO()
    book.save(data)
    mapping = dict(sample="S", gene="G", well="Well", plate="Plate", ct="Cq")
    csv = upload("\n".join(lines).encode())
    result = preview.read(csv, mapping, "96")
    assert result["sha256"] == preview.read(csv, mapping, "96")["sha256"]
    assert result["rows"] == preview.read(upload(data.getvalue(), "xlsx"), mapping, "96")["rows"]
    assert result["rows"][1]["issues"] == ["重复孔，与第 2 行冲突", "未扩增"]
    assert result["rows"][2]["issues"] == ["缺失"]
    assert preview.read(upload(b"invalid", "xlsx"), {}, "96")["errors"]
    book.active["E2"] = "=1+2"
    data = io.BytesIO()
    book.save(data)
    assert preview.read(upload(data.getvalue(), "xlsx"), {}, "96")["errors"]


def test_wide_and_invalid_coordinates():
    source = upload(b"sample,group,gene,ct1,ct2\nV,C,A,21,22")
    rows = preview.read(source, {}, "384")["rows"]
    assert [(r["column"], r["line"], r["ct"]) for r in rows] == [("ct1", 2, "21"), ("ct2", 2, "22")]
    source = upload(b"sample,gene,well,ct\nV,A,P24,23")
    assert preview.read(source, {}, "96")["rows"][0]["issues"]
    assert not preview.read(source, {}, "384")["rows"][0]["issues"]


def test_legacy_update_preserves_pcr_and_read_grant(tmp_path, project):
    from python.endo.plate_tools import Grant
    from python.endo.projects import call_tool

    key = project["id"]
    config = dict(qpcr.defaults(), size="96", repeats="4")
    handle(tmp_path, dict(op="save", id=key, revision=1, name="", draft="",
                          design=dict(project["design"], qpcr=config)))
    legacy = dict(project["design"])
    del legacy["qpcr"]
    saved = handle(tmp_path, dict(op="save", id=key, revision=2, design=legacy, name="", draft=""))
    assert saved["design"]["qpcr"] == config
    request = dict(tool="qpcr_plan", expected_revision=3, project_id=key, plate=1)
    assert call_tool(tmp_path, Grant(key), request)["error"] == "CAPACITY"
    stale = dict(request, expected_revision=1)
    assert call_tool(tmp_path, Grant(key), stale)["error"] == "STALE_REVISION"
    assert call_tool(tmp_path, Grant("other"), request)["error"] == "PERMISSION_DENIED"
    upload_request = dict(tool="qpcr_import", expected_revision=3, project_id=key,
                          file=upload(b"sample,gene,ct\nV,A,23"), mapping={})
    assert call_tool(tmp_path, Grant(key), upload_request)["data"]["rows"][0]["ct"] == "23"
    assert handle(tmp_path, dict(op="open", id=key)) == saved
    assert not list((tmp_path / key / "raw").iterdir())
