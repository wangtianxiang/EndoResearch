"""Versioned local projects. Only the host chooses the library directory."""
import hashlib
import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from uuid import UUID, uuid4


class Conflict(Exception):
    def __init__(self, current):
        self.current = current


def valid_id(value):
    try:
        return isinstance(value, str) and str(UUID(value)) == value
    except ValueError:
        return False


def text(value, limit):
    if not isinstance(value, str) or len(value) > limit or "\0" in value:
        raise ValueError
    return value


def safe(path):
    if path.is_symlink() or path.is_junction():
        raise ValueError
    return path


def snapshot(db, key, revision=None):
    row = db.execute(
        "SELECT revision, name, draft FROM history WHERE revision=coalesce(?,"
        "(SELECT max(revision) FROM history))", (revision,)
    ).fetchone()
    info = db.execute("SELECT id, title, experiment_id FROM project").fetchone()
    if not row or not info or info[0] != key or not valid_id(info[2]):
        raise ValueError
    return dict(id=key, title=text(info[1], 100), experiment_id=info[2],
                revision=row[0], name=text(row[1], 100), draft=text(row[2], 10000))


def create(root, request):
    title = text(request["title"], 100).strip()
    if not title:
        raise ValueError
    key = str(uuid4())
    folder = Path(tempfile.mkdtemp(dir=root))
    try:
        for part in ("raw", "derived", "figures", "exports"):
            (folder / part).mkdir()
        with closing(sqlite3.connect(folder / "project.sqlite")) as db, db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE project(id TEXT PRIMARY KEY, title TEXT, experiment_id TEXT);
                CREATE TABLE history(revision INTEGER PRIMARY KEY, name TEXT, draft TEXT);
                CREATE TABLE raw_files(filename TEXT PRIMARY KEY, sha256 TEXT);
                PRAGMA user_version=2;
            """)
            db.execute("INSERT INTO project VALUES(?,?,?)", (key, title, str(uuid4())))
            db.execute("INSERT INTO history VALUES(1,?,?)",
                       (text(request.get("name", ""), 100), text(request.get("draft", ""), 10000)))
            result = snapshot(db, key)
        folder.rename(root / key)
        return result
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise


def open_project(root, request):
    key = request["id"]
    if not valid_id(key):
        raise ValueError
    folder = safe(root / key)
    path = safe(folder / "project.sqlite")
    for suffix in ("-wal", "-shm", "-journal"):
        safe(folder / (path.name + suffix))
    if not path.is_file() or path.stat().st_size == 0:
        raise ValueError
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db, db:
        db.execute("PRAGMA trusted_schema=OFF")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version not in (1, 2):
            raise ValueError
        if version == 1:
            snapshot(db, key)
            backup = folder / f"backup-v1-{uuid4()}.sqlite"
            with closing(sqlite3.connect(backup)) as dest:
                db.backup(dest)
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE raw_files(filename TEXT PRIMARY KEY, sha256 TEXT)")
            db.execute("PRAGMA user_version=2")
            db.commit()
        op = request["op"]
        db.execute("BEGIN" if op == "open" else "BEGIN IMMEDIATE")
        current = snapshot(db, key)
        if op == "open":
            return current
        revision = current["revision"]
        if type(request["revision"]) is not int or request["revision"] != revision:
            raise Conflict(current)
        if op == "undo" and revision > 1:
            data = snapshot(db, key, revision - 1)
        elif op == "save":
            data = request
        elif op == "index_raw":
            raw = safe(folder / "raw")
            names = set()
            for item in sorted(raw.iterdir()):
                if not safe(item).is_file():
                    raise ValueError
                names.add(item.name)
                with item.open("rb") as stream:
                    digest = hashlib.file_digest(stream, "sha256").hexdigest()
                db.execute("INSERT OR IGNORE INTO raw_files VALUES(?,?)", (item.name, digest))
                if db.execute("SELECT sha256 FROM raw_files WHERE filename=?",
                              (item.name,)).fetchone()[0] != digest:
                    raise ValueError
            hashes = dict(db.execute("SELECT filename, sha256 FROM raw_files"))
            if hashes.keys() != names:
                raise ValueError
            return {"hashes": hashes}
        else:
            raise ValueError
        db.execute("INSERT INTO history VALUES(?,?,?)",
                   (revision + 1, text(data["name"], 100), text(data["draft"], 10000)))
        return snapshot(db, key)


def handle(root, request):
    try:
        root.mkdir(parents=True, exist_ok=True)
        if request["op"] == "create":
            return create(root, request)
        if request["op"] == "list":
            projects = []
            for folder in root.iterdir():
                try:
                    if not valid_id(folder.name):
                        continue
                    item = open_project(root, {"op": "open", "id": folder.name})
                    projects.append({"id": folder.name, "title": item["title"]})
                except (ValueError, sqlite3.Error, OSError, TypeError):
                    projects.append({"id": folder.name, "title": "无法读取的项目"})
            return {"projects": projects}
        return open_project(root, request)
    except Conflict as error:
        return {"error": "STALE_REVISION", "current": error.current}
    except (ValueError, KeyError, TypeError, OSError, sqlite3.Error, OverflowError):
        return {"error": "PROJECT_ERROR"}
