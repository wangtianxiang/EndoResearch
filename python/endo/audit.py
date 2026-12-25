"""An append-only cursor for revision changes and non-revision operations."""
import hashlib
import json
import re

from .plate_tools import error


def exists(db, name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()


def changes(db, after):
    if type(after) is not int or not 0 <= after < 2**63:
        raise ValueError
    revision = db.execute("SELECT max(revision) FROM history").fetchone()[0]
    events = []
    if exists(db, "project_events"):
        rows = db.execute("SELECT seq, revision, op, artifact FROM project_events "
                          "WHERE seq > ? ORDER BY seq LIMIT 100", (after,))
        events = [dict(seq=i, revision=r, op=op, artifact=ref) for i, r, op, ref in rows]
    return dict(revision=revision, cursor=events[-1]["seq"] if events else after, events=events)


def fingerprint(request, scoped):
    encoded = json.dumps([scoped, request], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def replay(db, request, scoped):
    token = request.get("request_id")
    if token is None and "request_id" not in request:
        return None
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", token):
        raise ValueError
    reused = error("REQUEST_ID_REUSED", "request_id", "Request parameters differ")
    if exists(db, "project_events"):
        row = db.execute("SELECT signature, revision, result FROM project_events WHERE request_id=?",
                         (token,)).fetchone()
        if row:
            if row[0] != fingerprint(request, scoped):
                return reused
            return json.loads(row[2]) if row[2] is not None else row[1]
    if request["op"] != "plate.swap" and exists(db, "plate_moves"):
        if db.execute("SELECT 1 FROM plate_moves WHERE request_id=?", (token,)).fetchone():
            return reused
    return None


def record(db, request, revision, scoped=False, result=None):
    db.execute("""CREATE TABLE IF NOT EXISTS project_events(
        seq INTEGER PRIMARY KEY, revision INTEGER NOT NULL, op TEXT NOT NULL,
        request_id TEXT UNIQUE, signature TEXT, artifact TEXT, result TEXT,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
    token = request.get("request_id")
    db.execute("INSERT INTO project_events(revision,op,request_id,signature,artifact,result)"
               " VALUES(?,?,?,?,?,?)",
               (revision, request["op"], token, fingerprint(request, scoped) if token else None,
                result.get("filename") if result else None,
                json.dumps(result) if result and token else None))
