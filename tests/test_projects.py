import hashlib
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pytest

from python.endo.projects import handle


@pytest.fixture
def project(tmp_path):
    return handle(tmp_path, {"op": "create", "title": "测试项目"})


def test_roundtrip_and_undo(tmp_path, project):
    key = project["id"]
    save = dict(project, op="save", name="示例", draft="问题")
    saved = handle(tmp_path, save)
    assert saved["revision"] == 2
    assert saved["experiment_id"] == project["experiment_id"]
    assert handle(tmp_path, dict(op="open", id=key)) == saved
    assert handle(tmp_path, dict(op="list"))["projects"] == [dict(id=key, title="测试项目")]
    assert handle(tmp_path, dict(saved, op="undo")) == dict(project, revision=3)


def test_concurrent_edit(tmp_path, project):
    def save(name):
        return handle(tmp_path, dict(project, op="save", name=name))

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(save, ["A", "B"]))
    current = handle(tmp_path, dict(op="open", id=project["id"]))
    assert current["revision"] == 2
    assert current in results
    assert {"error": "STALE_REVISION", "current": current} in results


def test_corrupt_and_invalid(tmp_path, project):
    path = tmp_path / project["id"] / "project.sqlite"
    path.write_bytes(b"corrupt")
    for key in [project["id"], "../other", None]:
        assert handle(tmp_path, dict(op="open", id=key)) == {"error": "PROJECT_ERROR"}
    assert path.read_bytes() == b"corrupt"
    assert handle(tmp_path, dict(op="create", title="  ")) == {"error": "PROJECT_ERROR"}


def test_backup_and_migration(tmp_path, project):
    directory = tmp_path / project["id"]
    with closing(sqlite3.connect(directory / "project.sqlite")) as db:
        db.executescript("DROP TABLE raw_files; PRAGMA user_version=1;")
    assert handle(tmp_path, dict(op="open", id=project["id"])) == project
    with closing(sqlite3.connect(next(directory.glob("backup-v1-*.sqlite")))) as backup:
        assert backup.execute("PRAGMA user_version").fetchone() == (1,)
    assert handle(tmp_path, dict(project, op="index_raw")) == {"hashes": {}}


def test_raw_files(tmp_path, project):
    raw = tmp_path / project["id"] / "raw" / "demo.csv"
    raw.write_bytes(b"sample")
    request = dict(project, op="index_raw")
    assert handle(tmp_path, request)["hashes"][raw.name] == hashlib.sha256(b"sample").hexdigest()
    raw.write_bytes(b"changed")
    assert handle(tmp_path, request) == {"error": "PROJECT_ERROR"}
    assert raw.read_bytes() == b"changed"
