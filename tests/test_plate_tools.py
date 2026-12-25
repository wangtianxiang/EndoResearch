import json
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import pytest

from python.endo.plate_tools import Grant
from python.endo.projects import call_tool, handle


@pytest.fixture
def case(tmp_path):
    project = handle(tmp_path, dict(op="create", title="Demo", draft="private note"))
    read = dict(tool="plate_get", project_id=project["id"], object_id="plate01")
    move = dict(read, tool="plate_move", request_id="move-1", expected_revision=1,
                args={"from": "A1", "to": "B2", "target_plate": "plate02", "mode": "swap"})
    return project, read, move


def cli(root, key, request, write=False):
    cmd = [sys.executable, "-m", "endo.cli", str(root), "--project-id", key]
    if write:
        cmd.append("--allow-write")
    result = subprocess.run(cmd, cwd=Path(__file__).resolve().parents[1] / "python",
                            input=json.dumps(request).encode(), capture_output=True, check=True)
    assert not result.stderr
    return json.loads(result.stdout)


def test_standalone_shared_swap(tmp_path, case):
    project, read, move = case
    key = project["id"]
    grant = Grant(key, True)
    plate = cli(tmp_path, key, read)
    assert plate["wells"] == project["layout"]["wells"][:12]
    assert "draft" not in plate
    assert cli(tmp_path, key, move)["error"] == "PERMISSION_DENIED"
    assert cli(tmp_path, key, dict(move, writable=True))["error"] == "PERMISSION_DENIED"
    moved = cli(tmp_path, key, move, True)
    assert moved["revision"] == 2
    assert moved["wells"][0] == project["layout"]["wells"][17]
    assert call_tool(tmp_path, grant, dict(read, object_id="plate02"))["wells"][5] == plate["wells"][0]
    handle(tmp_path, dict(op="undo", id=key, revision=2))
    assert call_tool(tmp_path, grant, move) == moved
    assert cli(tmp_path, key, read)["revision"] == 3
    assert call_tool(tmp_path, grant, dict(move, expected_revision=3))["error"] == "REQUEST_ID_REUSED"
    with closing(sqlite3.connect(tmp_path / key / "project.sqlite")) as db:
        assert db.execute("SELECT revision, request_id FROM plate_moves").fetchall() == [(2, "move-1")]


def test_concurrent_legacy_and_scoped(tmp_path, case):
    project, _, move = case
    key = project["id"]
    legacy = dict(op="plate.swap", id=key, source=0, target=17, revision=1, request_id="gui")
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(cli, tmp_path, key, move, True)
        second = pool.submit(handle, tmp_path, legacy)
        outcomes = [first.result(), second.result()]
    assert sum("error" not in item for item in outcomes) == 1
    assert [item["error"] for item in outcomes if "error" in item] == ["STALE_REVISION"]
    current = handle(tmp_path, dict(op="open", id=key))
    assert current["revision"] == 2 and current["layout"]["wells"][0] == project["layout"]["wells"][17]


def test_scoped_rejections(tmp_path, case):
    project, read, move = case
    grant = Grant(project["id"], True)
    for changed in [dict(project_id="../other"), dict(project_id="other"), dict(tool="shell"),
                    dict(object_id="plate00"), dict(args={}), dict(request_id=""),
                    dict(args={"mode": "swap", "from": "A1", "to": "A8"}),
                    dict(args={"mode": "swap", "from": "../A1", "to": "B2"})]:
        assert "error" in call_tool(tmp_path, grant, dict(move, **changed))
    assert call_tool(tmp_path, grant, read)["revision"] == 1
    assert cli(tmp_path, project["id"], dict(op="create", title="Other"), True)["error"]
    assert len(list(tmp_path.iterdir())) == 1


def test_legacy_request_replay(tmp_path, case):
    project, _, _ = case
    request = dict(op="plate.swap", id=project["id"], source=0, target=17, revision=1, request_id="gui")
    result = handle(tmp_path, request)
    assert result["revision"] == 2 and handle(tmp_path, request) == result
    assert handle(tmp_path, dict(request, target=1))["error"] == "REQUEST_ID_REUSED"


@pytest.mark.skipif(sys.platform == "win32", reason="Creating links may require Windows developer mode")
def test_reject_project_symlink(tmp_path, case):
    project, read, _ = case
    folder = tmp_path / project["id"]
    folder.rename(tmp_path / "hidden")
    folder.symlink_to(tmp_path / "hidden", target_is_directory=True)
    assert "error" in cli(tmp_path, project["id"], read)
