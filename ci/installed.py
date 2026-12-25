"""Verify an installed copy from outside its runtime. Synthetic CI fixtures only."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").digest()


def compare_files(built, installed):
    expected = {p.relative_to(built) for p in built.rglob("*") if p.is_file()}
    actual = {p.relative_to(installed) for p in installed.rglob("*") if p.is_file()}
    if not expected or actual != expected:
        raise RuntimeError("Installed engine inventory mismatch")
    for item in expected:
        if item.suffix.lower() in (".sqlite", ".sqlite3", ".key", ".env") or ".git" in item.parts:
            raise RuntimeError("Unexpected data file")
        if digest(built / item) != digest(installed / item):
            raise RuntimeError("Installed engine file changed")


def legacy_project(engine, library):
    def cli(**request):
        raw = subprocess.check_output([engine, library], input=json.dumps(request).encode(), timeout=30)
        return json.loads(raw)

    key = cli(op="create", title="Synthetic migration check")["id"]
    folder = library / key
    dbfile = folder / "project.sqlite"
    with closing(sqlite3.connect(dbfile)) as db:
        db.executescript("DROP TABLE plate_history; DROP TABLE project_events; PRAGMA user_version=3;")
    before = digest(dbfile)
    result = cli(op="open", id=key)
    backups = list(folder.glob("backup-v3-*.sqlite"))
    if len(backups) != 1 or result.get("revision") != 1 or result.get("id") != key or digest(dbfile) == before:
        raise RuntimeError("Migration or backup failed")
    verify(folder)
    return key


def verify(folder):
    for version, path in [(4, folder / "project.sqlite"), (3, next(folder.glob("backup-v3-*.sqlite")))]:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            if (db.execute("PRAGMA user_version").fetchone()[0] != version
                    or db.execute("PRAGMA integrity_check").fetchone() != ("ok",)
                    or db.execute("SELECT id FROM project").fetchone() != (folder.name,)):
                raise RuntimeError("Project or backup damaged")


if __name__ == "__main__":
    if os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
        raise SystemExit("Installation checks require a disposable hosted runner")
    library = Path(os.environ["LOCALAPPDATA"]) / "com.wangtianxiang.endoresearch" / "projects"
    if sys.argv[1] == "installed":
        built, installed = map(Path, sys.argv[2:])
        compare_files(built.parent, installed.parent)
        print(legacy_project(installed, library))
    elif sys.argv[1] == "uninstalled":
        verify(library / sys.argv[2])
    else:
        raise SystemExit("Unknown check")
