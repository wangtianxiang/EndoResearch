import asyncio
from uuid import uuid4

import pytest

from python.endo import providers
from python.endo.projects import handle


@pytest.mark.parametrize("name", ["codex", "deepseek"])
def test_consent_and_missing_credentials(tmp_path, monkeypatch, name):
    project = handle(tmp_path, dict(op="create", title="Synthetic"))
    req = dict(op="assistant.model", provider=name, id=project["id"], revision=1,
               message_id=str(uuid4()), scope_model="none", consent=False, prompt="Question")
    monkeypatch.setattr(providers, "credential", lambda name: None)
    assert handle(tmp_path, req)["error"] == "PERMISSION_DENIED"
    assert handle(tmp_path, dict(req, consent=True))["error"] == "NO_KEY"
    assert handle(tmp_path, dict(req, consent=True, revision=2))["error"] == "STALE_REVISION"


def test_bounded_tool_round_trip_and_rejection():
    async def fake(messages):
        if len(messages) == 2:
            return dict(tool="sample_count", answer="")
        assert messages[-1]["content"] == '{"sample_count": 24}'
        return dict(tool="none", answer="24")

    result = asyncio.run(providers.exchange(fake, "Count", "sample_list", lambda: 24))
    assert result == dict(object="sample_count", reply="24")
    with pytest.raises(PermissionError):
        asyncio.run(providers.exchange(fake, "Count", "none", lambda: pytest.fail("unauthorized read")))


def test_cancel_and_timeout(tmp_path, monkeypatch):
    async def delayed(*args):
        await asyncio.sleep(10)
    monkeypatch.setattr(providers, "complete", delayed)
    marker = tmp_path / "cancel"
    marker.touch()
    assert asyncio.run(providers.monitor(tmp_path, {}, "", marker))["error"] == "CANCELLED"
    monkeypatch.setattr(providers, "TIMEOUT", .01)
    with pytest.raises(TimeoutError):
        asyncio.run(providers.monitor(tmp_path, {}, "", tmp_path / "idle"))


def test_deepseek_adapter(monkeypatch):
    import httpx

    async def post(self, url, headers, json):
        assert url == "https://api.deepseek.com/chat/completions"
        assert headers["Authorization"] == "Bearer synthetic"
        return httpx.Response(200, request=httpx.Request("POST", url),
                              json={"choices": [{"message": {"content": '{"tool":"none","answer":"ok"}'}}]})
    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    assert asyncio.run(providers.deepseek("synthetic", []))["answer"] == "ok"


def test_codex_turn_framing():
    import json

    class Stream:
        def write(self, raw):
            assert json.loads(raw)["method"] == "turn/start"

        async def drain(self):
            pass

    async def run():
        reader = asyncio.StreamReader()
        for item in [dict(id=1, result=dict(turn=dict(id="t"))),
                     dict(method="item/completed", params=dict(threadId="s", turnId="t",
                          item=dict(type="agentMessage", text='{"tool":"none","answer":"ok"}'))),
                     dict(method="turn/completed", params=dict(threadId="s", turn=dict(id="t", status="completed")))]:
            reader.feed_data(json.dumps(item).encode() + b"\n")
        server = providers.AppServer(type("Child", (), dict(stdin=Stream(), stdout=reader)))
        server.thread = "s"
        assert (await server.ask([]))["answer"] == "ok"
    asyncio.run(run())


def test_isolated_official_app_server(monkeypatch):
    import os
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "node_modules" / ".pnpm"
    binary = "codex.exe" if os.name == "nt" else "codex"
    candidates = list(root.glob("@openai+codex@0.180.0-*/node_modules/@openai/codex/vendor/*/bin/" + binary))
    if os.environ.get("CI"):
        assert candidates, "Missing pinned App Server binary"
    if not candidates:
        pytest.skip("Install the pinned workspace dev dependencies to exercise App Server")
    monkeypatch.setattr(providers, "executable", lambda: str(candidates[0]))

    async def handshake():
        async with providers.codex("") as client:
            assert client.process.returncode is None
        assert client.process.returncode == 0

    asyncio.run(asyncio.wait_for(handshake(), 25))


def test_codex_local_responses_round_trip(monkeypatch, tmp_path):
    """Real App Server and synthetic loopback Responses API, no account or network service."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import json
    import os
    from pathlib import Path
    from threading import Thread

    root = Path(__file__).resolve().parents[1] / "node_modules" / ".pnpm"
    binary = "codex.exe" if os.name == "nt" else "codex"
    paths = list(root.glob("@openai+codex@0.180.0-*/node_modules/@openai/codex/vendor/*/bin/" + binary))
    if not paths:
        pytest.skip("Requires the pinned workspace CLI")
    monkeypatch.setattr(providers, "executable", lambda: str(paths[0]))
    requests = []

    class Responses(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            requests.append(body)
            answer = {"tool": "sample_count", "answer": ""} if len(requests) == 1 else {"tool": "none", "answer": "24"}
            item = {"id": f"msg_{len(requests)}", "type": "message", "role": "assistant",
                    "content": [{"type": "output_text", "text": json.dumps(answer)}]}
            response = {"id": f"resp_{len(requests)}", "status": "completed", "output": [item]}
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for event in [{"type": "response.created", "response": dict(response, status="in_progress", output=[])},
                          {"type": "response.output_item.added", "output_index": 0, "item": dict(item, content=[])},
                          {"type": "response.output_item.done", "output_index": 0, "item": item},
                          {"type": "response.completed", "response": response}]:
                self.wfile.write(("data: " + json.dumps(event) + "\n\n").encode())

    http = ThreadingHTTPServer(("127.0.0.1", 0), Responses)
    worker = Thread(target=http.serve_forever, daemon=True)
    worker.start()
    original = asyncio.create_subprocess_exec

    async def local(*args, **kwargs):
        url = f"http://127.0.0.1:{http.server_port}/v1"
        return await original(*(s.replace("https://api.openai.com/v1", url) for s in args), **kwargs)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", local)
    project = handle(tmp_path, dict(op="create", title="Synthetic", draft="do not send"))
    request = dict(provider="codex", scope_model="sample_list", prompt="Count samples",
                   id=project["id"], revision=1)
    try:
        result = asyncio.run(asyncio.wait_for(providers.complete(tmp_path, request, "synthetic"), 25))
        assert result == dict(reply="24", object="sample_count")
        assert len(requests) == 2 and b"24" in requests[1] and b"do not send" not in requests[1]
    finally:
        http.shutdown()
        http.server_close()


def test_deepseek_count_round_trip(monkeypatch, tmp_path):
    import httpx
    calls = []

    async def post(self, url, headers, json):
        calls.append(str(json["messages"]))
        text = ('{"tool":"plate_count","answer":""}' if len(calls) == 1
                else '{"tool":"none","answer":"2"}')
        return httpx.Response(200, request=httpx.Request("POST", url),
                              json={"choices": [{"message": {"content": text}}]})

    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    project = handle(tmp_path, dict(op="create", title="Synthetic", draft="private question"))
    request = dict(provider="deepseek", scope_model="project_open", prompt="Count plates",
                   id=project["id"], revision=1)
    result = asyncio.run(providers.complete(tmp_path, request, "synthetic"))
    assert result == dict(reply="2", object="plate_count")
    assert len(calls) == 2 and '"plate_count": 2' in calls[-1]
    assert "private question" not in str(calls) and project["id"] not in str(calls)
