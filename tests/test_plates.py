import sqlite3
from collections import Counter
from contextlib import closing

import pytest

from python.endo.projects import handle


@pytest.fixture
def project(tmp_path):
    return handle(tmp_path, {"op": "create", "title": "Example"})


def apply(root, project, op, **args):
    return handle(root, dict(id=project["id"], revision=project["revision"], op=op, **args))


def test_balance_and_swap(tmp_path, project):
    groups = {s["id"]: s["group_id"] for s in project["roster"]["samples"]}
    wells = project["layout"]["wells"]
    for offset in (0, 12):
        counts = Counter(groups[s] for s, _ in wells[offset:offset + 12])
        assert sorted(counts.values()) == [3, 3, 3, 3]
    swapped = apply(tmp_path, project, "plate.swap", source=0, target=15)
    moved = swapped["layout"]["wells"]
    assert (moved[0], moved[15]) == (wells[15], wells[0])
    assert len({s for s, _ in moved}) == 24
    assert apply(tmp_path, swapped, "open") == swapped
    assert apply(tmp_path, project, "plate.lock", source=0)["error"] == "STALE_REVISION"
    locked = apply(tmp_path, swapped, "plate.lock", source=15)
    for source, target in [(0, 15), (15, 0), (-1, 0), (0, 24), (0, 0), (True, 0)]:
        assert apply(tmp_path, locked, "plate.swap", source=source, target=target)["error"] == "PROJECT_ERROR"
    assert apply(tmp_path, locked, "open") == locked
    undone = apply(tmp_path, locked, "undo")
    assert undone["layout"] == swapped["layout"]
    initial = apply(tmp_path, undone, "undo")
    assert initial["layout"] == project["layout"]
    assert not initial["can_undo"]


@pytest.mark.parametrize("size", [6, 12, 24, 48, 96])
def test_plate_sizes_and_uniqueness(tmp_path, project, size):
    design = dict(project["design"], plate=str(size), n="7", repeats="2")
    current = apply(tmp_path, project, "save", name="", draft="", design=design)
    layout = current["layout"]
    assert layout["rows"] * layout["cols"] == size
    wells = layout["wells"]
    assert len({tuple(item) for item in wells if item}) == 56
    empty = wells.index(None)
    locked = apply(tmp_path, current, "plate.lock", source=empty)
    fixed = apply(tmp_path, locked, "plate.lock", source=1)
    ordered = apply(tmp_path, fixed, "plate.arrange", mode="sequential")
    result = ordered["layout"]["wells"]
    assert result[empty] is None and result[1] == wells[1]
    assert sorted(item for item in result if item) == sorted(item for item in wells if item)
    unlocked = apply(tmp_path, ordered, "plate.lock", source=empty)
    assert apply(tmp_path, unlocked, "plate.swap", source=0, target=empty)["layout"]["wells"][0] is None


def test_layout_change_needs_confirmation(tmp_path, project):
    fixed = apply(tmp_path, project, "plate.lock", source=0)
    changed = apply(tmp_path, fixed, "save", name="", draft="", design=dict(project["design"], n="7"))
    assert changed["layout"] is None
    assert apply(tmp_path, changed, "plate.arrange", mode="balanced")["error"] == "PROJECT_ERROR"
    reset = apply(tmp_path, changed, "plate.arrange", mode="balanced", reset=True)
    assert len(reset["layout"]["wells"]) == 36
    assert apply(tmp_path, apply(tmp_path, reset, "undo"), "undo")["layout"] == fixed["layout"]


def test_v3_migration(tmp_path, project):
    directory = tmp_path / project["id"]
    with closing(sqlite3.connect(directory / "project.sqlite")) as db:
        db.executescript("DROP TABLE plate_history; PRAGMA user_version=3;")
    assert apply(tmp_path, project, "open") == project
    assert len(list(directory.glob("backup-v3-*.sqlite"))) == 1
