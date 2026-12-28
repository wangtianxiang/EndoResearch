import csv

import pytest

from python.endo import mix
from python.endo.formulation import suggest_addition
from python.endo.projects import handle


@pytest.fixture
def project(tmp_path):
    p = handle(tmp_path, dict(op="create", title="Synthetic"))
    p["design"]["mix"].update(inventory="10", stockLimit="100", workingLimit="25", finalLimit="25",
                              events="3", conditions="Synthetic example")
    return p


def export(root, project):
    p = handle(root, dict(op="save", id=project["id"], revision=project["revision"],
                          name="", draft="", design=project["design"]))
    return handle(root, dict(op="mix.export", id=p["id"], revision=p["revision"], scope="plate", plate=1))


def test_inventory_checked_for_all_events_even_in_plate_view(tmp_path, project):
    for scope in ("plate", "all", "events"):
        q = mix.calculate(project, scope, 1)["quality"]
        assert (q["demand"], q["remaining"], q["status"]) == ("7.92", "2.08", "ready")
        assert bool(q["steps"]) == (scope == "plate")
    project["design"]["mix"].update(inventory="7.92", conditions="=example")
    result = export(tmp_path, project)
    assert result["quality"]["remaining"] == "0"
    filename = tmp_path / project["id"] / "exports" / result["filename"]
    with filename.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert rows[0]["条件与依据"] == "'=example"
    assert rows[0]["本板操作清单"].count("□") == 8
    for letter in "ABC":
        for col in range(1, 5):
            assert f"{letter}{col}" in rows[0]["本板操作清单"]
    assert "处理组 C" in rows[0]["本板操作清单"] and not rows[1]["本板操作清单"]


@pytest.mark.parametrize("field,value,problem", [
    ("stockLimit", "99", "母液溶解度"), ("workingLimit", "24", "加样液溶解度"),
    ("finalLimit", "24", "终液溶解度"), ("inventory", "7.91999", "库存不足"),
    ("inventory", "NaN", "十进制"), ("stockLimit", "-10", "十进制")
])
def test_infeasible_export_blocked(tmp_path, project, field, value, problem):
    project["design"]["mix"][field] = value
    assert problem in " ".join(export(tmp_path, project)["errors"])
    assert not list((tmp_path / project["id"] / "exports").iterdir())


@pytest.mark.parametrize("changes", [
    {"stockLimit": ""}, {"conditions": " "}, {"minimum": "0.2"},
    {"measured": "对照组=0", "zeroTolerance": "0"}, {"measured": "处理组 B=10"},
])
def test_unverified_has_no_checklist(project, changes):
    project["design"]["mix"].update(changes)
    result = mix.calculate(project, "plate", 1)
    assert result["warnings"] and not result["quality"]["steps"]
    assert result["quality"]["status"] == "review"


def test_direct_measurement_and_thresholds(project):
    m = project["design"]["mix"]
    m.update(measured="处理组 C=25\n对照组=0.1\n处理组 A=4.75\n处理组 B=10", zeroTolerance="0.1", tolerance="5")
    result = mix.calculate(project, "plate", 1)
    assert result["quality"]["status"] == "ready"
    assert [r["deviation"] for r in result["rows"]] == ["0.1 μM", "5%", "0%", "0%"]
    m.update(zeroTolerance="0", tolerance="4.99")
    assert len(mix.calculate(project, "plate", 1)["errors"]) == 2
    m.update(measured="处理组 C=25.001")
    assert "检测结果超过" in mix.calculate(project, "plate", 1)["errors"][0]


def test_linear_signal_inversion(project):
    project["design"]["mix"].update(calibration="0,0.2\n10,20.2\n25,50.2", minR2="0.99",
                                    readings="对照组=0.2\n处理组 A=10.2\n处理组 B=20.2\n处理组 C=50.2",
                                    tolerance="0", zeroTolerance="0")
    result = mix.calculate(project, "plate", 1)
    assert "R² = 1" in result["quality"]["curve"]
    assert [r["observed"] for r in result["rows"]] == ["0", "5", "10", "25"]


@pytest.mark.parametrize("changes,error", [
    ({"calibration": "0,0\n10,10"}, "3 种"),
    ({"calibration": "0,0\n10,30\n25,20"}, "低于阈值"),
    ({"minR2": ""}, "最低 R²"), ({"readings": "处理组 C=25.01"}, "禁止外推"),
    ({"readings": "未知组=1"}, "核对组名"), ({"readings": "对照组=0\n对照组=0"}, "重复"),
    ({"measured": "对照组=0"}, "选择一种"), ({"readings": ""}, "配套"),
])
def test_invalid_calibration(project, changes, error):
    m = project["design"]["mix"]
    m.update(calibration="0,0\n10,10\n25,25", minR2="0.99", readings="处理组 C=25")
    m.update(changes)
    assert error in mix.calculate(project, "plate", 1)["errors"][0]


def test_suggest_conservative_volume(project):
    design = project["design"]
    assert suggest_addition(design) == "1"
    m = design["mix"]
    m.update(workingLimit="")
    assert suggest_addition(design) == "0.25"
    m.update(workingLimit="24")
    with pytest.raises(ValueError):
        suggest_addition(design)
    m.update(limit="0.2")
    design["addition"] = suggest_addition(design)
    assert design["addition"] == "1.042"
    assert not mix.calculate(project, "plate", 1)["errors"]


def test_heterogeneous_repeats_and_prefix(tmp_path, project):
    d = project["design"]
    d["groups"][1].update(n="2", repeats="2", prefix="X", conditions={"series": "1"})
    d["mix"].update(measured="处理组 A=5", tolerance="1")
    p = handle(tmp_path, dict(op="save", id=project["id"], revision=project["revision"],
                              name="", draft="", design=d))
    result = mix.calculate(p, "events", 1)
    assert result["rows"][1]["count"] == 4
    assert result["rows"][1]["observed"] == "5"
    assert result["quality"]["demand"] == "7.59"
