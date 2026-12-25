from uuid import uuid4

from python.endo.projects import handle


def test_local_assistant_grant_status_and_history(tmp_path):
    project = handle(tmp_path, dict(op="create", title="Synthetic"))
    key = project["id"]
    token = str(uuid4())
    move = dict(project_id=key, tool="plate_move", request_id=token, expected_revision=1,
                object_id="plate01", args={"mode": "swap", "from": "A1", "to": "B2"})
    base = dict(op="assistant.tool", id=key, payload=move)
    assert handle(tmp_path, base)["error"] == "PERMISSION_DENIED"
    approved = dict(base, approved=True)
    assert handle(tmp_path, dict(approved, payload=dict(move, tool="history_undo")))["error"] == "PERMISSION_DENIED"
    assert handle(tmp_path, dict(approved, payload=dict(move, project_id="other")))["error"] == "PERMISSION_DENIED"
    status = dict(op="assistant.status", id=key, message_id=token)
    assert not handle(tmp_path, status)["committed"]
    result = handle(tmp_path, approved)
    assert result["revision"] == 2 and handle(tmp_path, approved) == result
    assert handle(tmp_path, status)["committed"]
    message = dict(prompt="inspect", reply="ok", thread=str(uuid4()), object="plate01", revision=2, provider="sim")
    note = dict(op="assistant.note", id=key, message_id=str(uuid4()), message=message)
    assert handle(tmp_path, note) == handle(tmp_path, note)
    assert len(handle(tmp_path, dict(op="assistant.history", id=key))["messages"]) == 1
    other = handle(tmp_path, dict(op="create", title="Other"))
    assert handle(tmp_path, dict(op="assistant.history", id=other["id"]))["messages"] == []
