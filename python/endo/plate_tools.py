"""Host-scoped plate commands. No transport or model dependencies."""
import json
import re
from dataclasses import dataclass

# Public name -> service name, whether a write grant is required.
TOOLS = {"plate_get": ("plate.get", False), "plate_move": ("plate.move", True)}


@dataclass(frozen=True)
class Grant:
    project_id: str
    writable: bool = False


def error(code, field, message, **extra):
    return dict(error=code, field=field, message=message,
                retryable=code == "STALE_REVISION", **extra)


def translate(grant, payload):
    if not isinstance(payload, dict) or not isinstance(payload.get("tool"), str):
        raise ValueError
    if payload["tool"] not in TOOLS:
        return error("UNKNOWN_TOOL", "tool", "Unknown plate tool")
    name, write = TOOLS[payload["tool"]]
    if payload.get("project_id") != grant.project_id or (write and grant.writable is not True):
        return error("PERMISSION_DENIED", "project_id", "Project or operation not authorized")
    fields = {"project_id", "object_id", "tool"}
    if write:
        fields.update(("args", "expected_revision", "request_id"))
    if set(payload) != fields:
        raise ValueError
    request = dict(id=grant.project_id, op="open", object_id=payload["object_id"])
    if name == "plate.move":
        if type(payload["expected_revision"]) is not int or payload["expected_revision"] < 1:
            raise ValueError
        args = payload["args"]
        if (not isinstance(args, dict) or set(args) - {"target_plate"} != {"mode", "from", "to"}
                or args["mode"] != "swap"):
            raise ValueError
        request.update(op="plate.swap", revision=payload["expected_revision"],
                       request_id=payload["request_id"], args=args)
    return request


def offset(layout, plate):
    if not isinstance(plate, str) or not re.fullmatch(r"plate(?:0[1-9]|[1-9][0-9]{1,3})", plate):
        raise ValueError
    start = (int(plate[5:]) - 1) * layout["rows"] * layout["cols"]
    if start >= len(layout["wells"]):
        raise ValueError
    return start


def position(layout, plate, coord):
    if not isinstance(coord, str) or not re.fullmatch(r"[A-H][1-9][0-9]?", coord):
        raise ValueError
    row, col = ord(coord[0]) - ord("A"), int(coord[1:]) - 1
    if row >= layout["rows"] or col >= layout["cols"]:
        raise ValueError
    return offset(layout, plate) + row * layout["cols"] + col


def view(project, request):
    layout = project["layout"]
    if not layout:
        raise ValueError
    start = offset(layout, request["object_id"])
    size = layout["rows"] * layout["cols"]
    return dict(object_id=request["object_id"], revision=project["revision"],
                rows=layout["rows"], cols=layout["cols"], warnings=[], artifact_refs=[],
                wells=layout["wells"][start:start + size],
                locked=[i - start for i in layout["locked"] if start <= i < start + size])


def register_swap(db, request, scoped):
    """Check replay under the same write lock as the upcoming project revision."""
    token = request["request_id"]
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", token):
        raise ValueError
    if scoped:
        params = [request["revision"], request["object_id"], request["args"]]
    else:
        params = [request["revision"], request["source"], request["target"]]
    signature = json.dumps(params, sort_keys=True, separators=(",", ":"))
    db.execute("""CREATE TABLE IF NOT EXISTS plate_moves(
        revision INTEGER PRIMARY KEY, request_id TEXT UNIQUE NOT NULL,
        parameters TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
    row = db.execute("SELECT parameters, revision FROM plate_moves WHERE request_id=?",
                     (token,)).fetchone()
    if row:
        if row[0] != signature:
            return error("REQUEST_ID_REUSED", "request_id", "Request parameters differ")
        return row[1]
    # The caller inserts the event only after validating the expected revision.
    return signature
