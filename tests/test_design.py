import sqlite3
from contextlib import closing
from copy import deepcopy

import pytest

from python.endo.projects import handle


@pytest.fixture
def project(tmp_path):
    return handle(tmp_path, dict(op="create", title="Demo"))


def save(root, project, **changes):
    design = dict(project["design"], **changes)
    return handle(root, dict(op="save", id=project["id"], revision=project["revision"],
                             name="Demo", draft="", design=design))


def test_stable_samples_and_capacity(tmp_path, project):
    roster = project["roster"]
    assert len({s["id"] for s in roster["samples"]}) == 24
    assert (roster["plates"], roster["spare"]) == (2, 0)
    groups = deepcopy(project["design"]["groups"])
    groups[0]["label"] = "重新命名"
    renamed = save(tmp_path, project, groups=groups)
    assert renamed["roster"] == roster
    expanded = save(tmp_path, renamed, n="7", source="合成示例", period="示例", batch="A")
    assert expanded["roster"]["plates"] == 3
    assert expanded["roster"]["spare"] == 8
    assert [s for s in expanded["roster"]["samples"] if s["index"] <= 6] == roster["samples"]
    repeated = save(tmp_path, expanded, repeats="2", plate="24")
    assert repeated["roster"]["samples"] == expanded["roster"]["samples"]
    assert repeated["roster"]["wells"] == 56
    assert handle(tmp_path, dict(op="open", id=project["id"])) == repeated
    assert handle(tmp_path, dict(repeated, op="undo"))["design"] == expanded["design"]


@pytest.mark.parametrize("changes", [
    {"n": ""}, {"n": "1.5"}, {"repeats": "0"}, {"plate": "8"},
    {"volume": "0.5", "addition": "1"}, {"addition": "NaN"},
])
def test_invalid_drafts_recover_without_roster(tmp_path, project, changes):
    saved = save(tmp_path, project, **changes)
    assert saved["roster"]["errors"] and not saved["roster"]["samples"]
    assert handle(tmp_path, dict(op="open", id=project["id"])) == saved


def test_group_validation(tmp_path, project):
    groups = deepcopy(project["design"]["groups"])
    groups[0].update(concentration="-1", unit="invalid", label=groups[1]["label"])
    assert len(save(tmp_path, project, groups=groups)["roster"]["errors"]) == 2
    groups[1]["id"] = groups[0]["id"]
    assert save(tmp_path, dict(project, revision=2), groups=groups) == {"error": "PROJECT_ERROR"}


def test_v2_migration_and_legacy_save(tmp_path, project):
    folder = tmp_path / project["id"]
    with closing(sqlite3.connect(folder / "project.sqlite")) as db:
        db.executescript("ALTER TABLE history DROP COLUMN design; PRAGMA user_version=2;")
    assert handle(tmp_path, dict(op="list"))["projects"][0]["title"] == "Demo"
    assert not list(folder.glob("backup-v2-*.sqlite"))
    assert handle(tmp_path, dict(op="open", id=project["id"])) == project
    assert len(list(folder.glob("backup-v2-*.sqlite"))) == 1
    edited = save(tmp_path, project, n="7")
    legacy = handle(tmp_path, dict(op="save", id=project["id"], revision=2, name="B", draft=""))
    assert legacy["roster"] == edited["roster"]
