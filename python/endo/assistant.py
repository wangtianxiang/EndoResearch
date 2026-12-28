"""Local conversation storage and restricted host tool gateway."""
import json
from uuid import UUID

from . import audit, tools
from .plate_tools import Grant, error

READ = {"plate_preview", "plate_templates", "project_open", "plate_get", "sample_list", "analysis_list", "figure_list"}
WRITE = {"plate_apply", "plate_move", "plate_lock", "figure_update"}


def invoke(root, request):
    from .projects import call_tool

    payload = request["payload"]
    alias = payload["tool"]
    approved = request.get("approved") is True
    if alias not in READ and not (alias in WRITE and approved):
        return error("PERMISSION_DENIED", "tool", "Tool not approved")
    return call_tool(root, Grant(request["id"], approved and tools.TOOLS[alias].write), payload)


def dispatch(db, request, revision):
    op = request["op"]
    if op == "assistant.history":
        if not audit.exists(db, "messages"):
            return {"messages": []}
        rows = db.execute("SELECT body FROM messages ORDER BY rowid")
        return {"messages": [json.loads(row[0]) for row in rows]}
    key = request["message_id"]
    if not isinstance(key, str) or str(UUID(key)) != key:
        raise ValueError
    if op == "assistant.status":
        if audit.exists(db, "project_events"):
            row = db.execute("SELECT revision,op FROM project_events WHERE request_id=?", (key,)).fetchone()
            if row:
                return dict(committed=True, revision=row[0], operation=row[1])
        return dict(committed=False)
    message = request["message"]
    fields = {"thread", "prompt", "reply", "object", "revision", "provider"}
    if (not isinstance(message, dict) or message.keys() != fields
            or type(message["revision"]) is not int or not 1 <= message["revision"] <= revision
            or any(not isinstance(message[k], str) or len(message[k]) > 10000 for k in fields - {"revision"})
            or str(UUID(message["thread"])) != message["thread"]):
        raise ValueError
    db.execute("CREATE TABLE IF NOT EXISTS messages(id TEXT PRIMARY KEY, body TEXT)")
    raw = json.dumps(dict(message, message_id=key), sort_keys=True)
    db.execute("INSERT OR IGNORE INTO messages VALUES(?,?)", (key, raw))
    if db.execute("SELECT body FROM messages WHERE id=?", (key,)).fetchone()[0] != raw:
        return error("REQUEST_ID_REUSED", "message_id", "Message already exists")
    return dict(message_id=key)
