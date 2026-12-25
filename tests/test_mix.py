import csv
from decimal import Decimal

import pytest

from python.endo.mix import split
from python.endo.projects import handle


@pytest.fixture
def project(tmp_path):
    return handle(tmp_path, {"op": "create", "title": "Synthetic"})


def update(root, project, **fields):
    return handle(root, dict(op="save", id=project["id"], revision=project["revision"],
                             name="", draft="", design=dict(project["design"], **fields)))


def report(root, project, scope="plate", op="mix.calculate", plate=1):
    return handle(root, dict(op=op, id=project["id"], revision=project["revision"],
                             scope=scope, plate=plate))


def test_totals_and_vehicle(tmp_path, project):
    for plate in (1, 2):
        result = report(tmp_path, project, plate=plate)
        assert result["total"] == "13200"
        assert result["solvent"] == "0.1"
        assert [r["required"] for r in result["rows"]] == ["0", "5", "10", "25"]
        assert result["rows"][0]["diluent"] == "3.3"
        for row in result["rows"]:
            assert row["count"] == 3
            assert row["addition"] == "3.3"
            assert row["medium"] == "3296.7"
    assert report(tmp_path, project, "all")["total"] == "26400"
    changed = update(tmp_path, project, mix=dict(project["design"]["mix"], events="3"))
    assert report(tmp_path, changed, "events")["total"] == "79200"


def test_split_and_impossible_dilution(tmp_path, project):
    for target in (5, 10, 25):
        assert split(Decimal(100), Decimal(target), Decimal(100)) == (target, 100 - target)
    with pytest.raises(ValueError):
        split(Decimal(100), Decimal(25), Decimal(10))
    changed = update(tmp_path, project, mix=dict(project["design"]["mix"], stock="10"))
    assert "无法稀释" in report(tmp_path, changed, op="mix.export")["errors"][0]
    assert not list((tmp_path / project["id"] / "exports").iterdir())


def test_limits(tmp_path, project):
    changed = update(tmp_path, project, volume="500")
    assert "0.2%" in report(tmp_path, changed)["errors"][0]
    mix = dict(changed["design"]["mix"], minimum="1")
    fixed = update(tmp_path, changed, addition="0.5", mix=mix)
    assert "按组预混" in report(tmp_path, fixed)["warnings"][0]
    weighted = update(tmp_path, fixed, mix=dict(mix, vehiclePct="50", mediumPct="0.05"))
    assert report(tmp_path, weighted)["solvent"] == "0.09995"


def test_swap_preserves_totals_and_rejects_stale_export(tmp_path, project):
    all_before = report(tmp_path, project, "all")
    before = report(tmp_path, project)
    moved = handle(tmp_path, dict(op="plate.swap", id=project["id"], revision=1, source=0, target=15))
    assert report(tmp_path, moved, "all") == all_before
    assert report(tmp_path, moved)["rows"][0]["count"] == before["rows"][0]["count"] - 1
    assert report(tmp_path, project, op="mix.export")["error"] == "STALE_REVISION"


def test_export_matches_summary(tmp_path, project):
    groups = project["design"]["groups"]
    groups[1].update(label="=1+1", concentration="5000", unit="nM")
    groups[2].update(concentration="0.01", unit="mM")
    changed = update(tmp_path, project, groups=groups)
    shown = report(tmp_path, changed)
    assert [r["required"] for r in shown["rows"]] == ["0", "5", "10", "25"]
    output = report(tmp_path, changed, op="mix.export")
    with (tmp_path / project["id"] / "exports" / output["filename"]).open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    assert rows[1]["组名"] == "'=1+1"
    for row, expected in zip(rows, shown["rows"], strict=True):
        assert row["终浓度"] == expected["target"]
        assert row["母液(μL)"] == expected["stock"]


@pytest.mark.parametrize("key,value", [("events", "0"), ("limit", "101"), ("stock", "0"),
                                       ("minimum", ""), ("vehiclePct", "-1"), ("overage", "NaN")])
def test_invalid_inputs(tmp_path, project, key, value):
    changed = update(tmp_path, project, mix=dict(project["design"]["mix"], **{key: value}))
    assert report(tmp_path, changed)["errors"]


def test_legacy_design_preserves_settings(tmp_path, project):
    changed = update(tmp_path, project, mix=dict(project["design"]["mix"], events="2"))
    legacy = dict(changed["design"])
    del legacy["mix"]
    saved = handle(tmp_path, dict(op="save", id=project["id"], revision=2, name="",
                                  draft="", design=legacy))
    assert saved["design"]["mix"]["events"] == "2"
