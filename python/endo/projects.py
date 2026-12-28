"""Versioned local projects. Only the host chooses the library directory."""
import hashlib
import json
import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from uuid import UUID, uuid4

from . import studio, documents, omics, assistant, analysis, figures, audit, mix, plate_tools, plates, tools, qpcr, preview
from .design import check_shape, defaults, generate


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


def history_state(db, revision):
    state = db.execute("SELECT layout, parent FROM plate_history WHERE revision=?",
                       (revision,)).fetchone()
    return state or (None, revision - 1 if revision > 1 else None)


def snapshot(db, key, revision=None):
    row = db.execute(
        "SELECT revision, name, draft, design FROM history WHERE revision=coalesce(?,"
        "(SELECT max(revision) FROM history))", (revision,)
    ).fetchone()
    info = db.execute("SELECT id, title, experiment_id FROM project").fetchone()
    if not row or not info or info[0] != key or not valid_id(info[2]):
        raise ValueError
    design = defaults(info[2]) if row[3] is None else check_shape(json.loads(row[3]))
    roster = generate(info[2], design)
    saved, parent = history_state(db, row[0])
    layout = plates.restore(design, roster, json.loads(saved) if saved else None)
    return dict(design=design, roster=roster, layout=layout, can_undo=parent is not None,
                id=key, title=text(info[1], 100), experiment_id=info[2],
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
                CREATE TABLE history(revision INTEGER PRIMARY KEY, name TEXT, draft TEXT, design TEXT);
                CREATE TABLE raw_files(filename TEXT PRIMARY KEY, sha256 TEXT);
                CREATE TABLE plate_history(revision INTEGER PRIMARY KEY, layout TEXT, parent INTEGER);
                PRAGMA user_version=4;
            """)
            db.execute("INSERT INTO project VALUES(?,?,?)", (key, title, str(uuid4())))
            design = json.dumps(check_shape(request["design"])) if "design" in request else None
            db.execute("INSERT INTO history VALUES(1,?,?,?)",
                       (text(request.get("name", ""), 100), text(request.get("draft", ""), 10000), design))
            audit.record(db, {"op": "create"}, 1)
            result = snapshot(db, key)
        folder.rename(root / key)
        return result
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise


def open_project(root, request, *, summary=False, scoped=False):
    key = request["id"]
    if not valid_id(key):
        raise ValueError
    folder = safe(root / key)
    path = safe(folder / "project.sqlite")
    for suffix in ("-wal", "-shm", "-journal"):
        safe(folder / (path.name + suffix))
    if not path.is_file() or path.stat().st_size == 0:
        raise ValueError
    op = "open" if summary else request["op"]
    read = op in studio.READ or op in documents.READ or op in omics.READ or op in ("assistant.history", "assistant.status") or op in figures.READ or op in analysis.READ or op in ("qpcr.plan", "qpcr.import", "open", "mix.calculate", "project.changes")
    mode = "ro" if summary or (scoped and read) or op == "project.changes" else "rw"
    with closing(sqlite3.connect(path.as_uri() + "?mode=" + mode, uri=True)) as db, db:
        db.execute("PRAGMA trusted_schema=OFF")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version not in (1, 2, 3, 4):
            raise ValueError
        if summary:
            row = db.execute("SELECT title FROM project WHERE id=?", (key,)).fetchone()
            if not row:
                raise ValueError
            return dict(id=key, title=text(row[0], 100))
        if version < 4 and (scoped or op == "project.changes"):
            return plate_tools.error("MIGRATION_REQUIRED", "project_id", "Upgrade the project first")
        if version < 4:
            if db.execute("SELECT id FROM project").fetchone() != (key,):
                raise ValueError
            backup = folder / f"backup-v{version}-{uuid4()}.sqlite"
            with closing(sqlite3.connect(backup)) as dest:
                db.backup(dest)
            db.execute("BEGIN IMMEDIATE")
            if version == 1:
                db.execute("CREATE TABLE raw_files(filename TEXT PRIMARY KEY, sha256 TEXT)")
            if "design" not in {column[1] for column in db.execute("PRAGMA table_info(history)")}:
                db.execute("ALTER TABLE history ADD COLUMN design TEXT")
            db.execute("CREATE TABLE IF NOT EXISTS plate_history("
                       "revision INTEGER PRIMARY KEY, layout TEXT, parent INTEGER)")
            db.execute("PRAGMA user_version=4")
            snapshot(db, key)
            db.commit()
        db.execute("BEGIN" if read else "BEGIN IMMEDIATE")
        if db.execute("SELECT id FROM project").fetchone() != (key,):
            raise ValueError
        if op == "project.changes":
            return audit.changes(db, request["after"])
        original = request
        if not read:
            prior = audit.replay(db, request, scoped)
            if prior is not None:
                return snapshot(db, key, prior) if isinstance(prior, int) else prior
        current = snapshot(db, key)
        if op == "open":
            return current
        revision = current["revision"]
        if op in ("assistant.history", "assistant.status", "assistant.note"):
            return assistant.dispatch(db, request, revision)
        signature = None
        if op == "plate.swap" and "request_id" in request:
            signature = plate_tools.register_swap(db, request, scoped)
            if isinstance(signature, dict):
                return signature
            if isinstance(signature, int):
                return snapshot(db, key, signature)
        if type(request["revision"]) is not int or request["revision"] != revision:
            raise Conflict(current)
        if op == "plate.templates":
            return studio.catalog(db)
        if op == "plate.template":
            return studio.save(db, current, request, scoped)
        if op in ("plate.preview", "plate.apply"):
            try:
                planned = studio.propose(db, current, request["proposal"])
            except (ValueError, ArithmeticError, KeyError, TypeError) as exc:
                message = str(exc) if isinstance(exc, ValueError) else ""
                return plate_tools.error("INVALID_PLAN", "proposal", message or "请检查分组、板型和配液参数。")
            if op == "plate.preview":
                return planned
            if not request.get("request_id") or planned["digest"] != request.get("digest"):
                return plate_tools.error("STALE_PREVIEW", "digest", "方案已改变，请重新预览并确认。")
            if planned["issues"]:
                return plate_tools.error("INVALID_PLAN", "proposal", "；".join(planned["issues"]))
        if op in documents.OPS:
            return documents.dispatch(db, request, current, safe(folder / "exports"), scoped)
        if op in omics.OPS:
            return omics.dispatch(db, request, safe(folder / "exports"), scoped)
        if op in figures.OPS:
            return figures.dispatch(db, request, safe(folder / "exports"), scoped)
        if op in analysis.OPS:
            return analysis.dispatch(db, request, current, scoped)
        if op == "qpcr.plan":
            return qpcr.plan(current, request["plate"])
        if op == "qpcr.import":
            return preview.read(request["file"], request["mapping"], current["design"]["qpcr"]["size"])
        if op == "plate.export":
            if "request_id" not in request:
                raise ValueError
            from . import plate_report
            plate = request["plate"]
            report = mix.calculate(current, "plate", plate)
            if not report["errors"]:
                report["files"] = plate_report.export(safe(folder / "exports"), current, report, plate)
                report["filename"] = report["files"][0].split("/")[0]
                audit.record(db, original, revision, scoped, report)
            return report
        if op in ("mix.calculate", "mix.export"):
            scope, plate = request["scope"], request["plate"]
            report = mix.calculate(current, scope, plate)
            if op == "mix.export" and not report["errors"]:
                report["filename"] = mix.export(safe(folder / "exports"), current, report, scope, plate)
                audit.record(db, original, revision, scoped, report)
            return report
        saved, previous = history_state(db, revision)
        parent = revision
        if op == "undo" and previous is not None:
            data = snapshot(db, key, previous)
            saved, parent = history_state(db, previous)
        elif op == "plate.apply":
            data = dict(current, design=planned["design"])
            saved = json.dumps(planned["layout"])
        elif op in ("plate.batch", "plate.arrange", "plate.lock", "plate.swap"):
            data = current
            if scoped and op in ("plate.swap", "plate.lock"):
                request = dict(request)
                layout = current["layout"]
                if not layout:
                    raise ValueError
                plate = request["object_id"]
                if op == "plate.lock":
                    request["source"] = plate_tools.position(layout, plate, request["well"])
                else:
                    args = request["args"]
                    request["source"] = plate_tools.position(layout, plate, args["from"])
                    request["target"] = plate_tools.position(layout, args.get("target_plate", plate), args["to"])
            try:
                saved = json.dumps(plates.change(current, request))
            except ValueError as exc:
                if op != "plate.batch":
                    raise
                return plate_tools.error("INVALID_BATCH", "batch", str(exc) or "请检查选区与板位。")
            if signature is not None:
                db.execute("INSERT INTO plate_moves(revision, request_id, parameters) VALUES(?,?,?)",
                           (revision + 1, request["request_id"], signature))
        elif op == "save":
            data = dict(current, design=request["design"]) if scoped else request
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
            result = {"file_count": len(hashes)} if scoped else {"hashes": hashes}
            audit.record(db, original, revision, scoped, result)
            return result
        else:
            raise ValueError
        draft = data.get("design", current["design"])
        if isinstance(draft, dict) and "mix" not in draft:
            draft = dict(draft, mix=current["design"]["mix"])
        if isinstance(draft, dict) and "qpcr" not in draft:
            draft = dict(draft, qpcr=current["design"]["qpcr"])
        design = check_shape(draft)
        db.execute("INSERT INTO history VALUES(?,?,?,?)",
                   (revision + 1, text(data["name"], 100), text(data["draft"], 10000),
                    json.dumps(design)))
        db.execute("INSERT INTO plate_history VALUES(?,?,?)", (revision + 1, saved, parent))
        audit.record(db, original, revision + 1, scoped)
        return snapshot(db, key)


def handle(root, request):
    try:
        root.mkdir(parents=True, exist_ok=True)
        if request["op"] in ("assistant.model", "assistant.cancel"):
            from . import providers
            return providers.dispatch(root, request)
        if request["op"] == "assistant.tool":
            return assistant.invoke(root, request)
        if request["op"] == "create":
            return create(root, request)
        if request["op"] == "list":
            projects = []
            for folder in root.iterdir():
                try:
                    if not valid_id(folder.name):
                        continue
                    projects.append(open_project(root, {"id": folder.name}, summary=True))
                except (ValueError, sqlite3.Error, OSError, TypeError):
                    projects.append({"id": folder.name, "title": "无法读取的项目"})
            return {"projects": projects}
        return open_project(root, request)
    except Conflict as error:
        return {"error": "STALE_REVISION", "current": error.current}
    except (ValueError, KeyError, TypeError, OSError, sqlite3.Error, OverflowError):
        return {"error": "PROJECT_ERROR"}

def call_tool(root, grant, payload):
    """Transport-independent interface. Authority comes from the host only."""
    try:
        request = tools.translate(grant, payload)
        if "error" in request:
            return request
        project = open_project(safe(root), request, scoped=True)
        if "error" in project:
            return project
        return tools.view(payload["tool"], project, request)
    except Conflict as conflict:
        return plate_tools.error("STALE_REVISION", "expected_revision", "Refresh the project",
                                 revision=conflict.current["revision"])
    except (ValueError, KeyError, TypeError, OSError, sqlite3.Error, OverflowError):
        return plate_tools.error("INVALID_REQUEST", "tool", "Check the project and tool arguments")
