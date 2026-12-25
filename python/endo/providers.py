"""Opt-in model transports with one bounded, read-only tool round."""
import asyncio
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from uuid import UUID

from .plate_tools import Grant, error

PROVIDERS = ("codex", "deepseek")
SCOPES = {"sample_list": "sample_count", "project_open": "plate_count", "none": "none"}
TIMEOUT = 75


def credential(provider):
    if os.name != "nt":
        return None
    import win32cred
    import pywintypes
    try:
        item = win32cred.CredRead("EndoResearch/" + provider, win32cred.CRED_TYPE_GENERIC)
        return item["CredentialBlob"].decode("utf-16-le")
    except (pywintypes.error, UnicodeError):
        return None


def executable():
    paths = [p for p in os.get_exec_path() if Path(p).is_absolute() and Path(p) != Path.cwd()]
    return shutil.which("codex.exe" if os.name == "nt" else "codex", path=os.pathsep.join(paths))


class AppServer:
    def __init__(self, process):
        self.process = process
        self.seq = 0
        self.thread = None
        self.turn = None

    async def send(self, obj):
        self.process.stdin.write(json.dumps(obj).encode() + b"\n")
        await self.process.stdin.drain()

    async def receive(self):
        raw = await self.process.stdout.readline()
        if not raw:
            raise ConnectionError
        message = json.loads(raw)
        if "id" in message and "method" in message:
            # Never grant an App Server request for approvals, shell or files.
            raise PermissionError
        return message

    async def rpc(self, method, **params):
        self.seq += 1
        await self.send(dict(id=self.seq, method=method, params=params))
        while True:
            response = await self.receive()
            if response.get("id") == self.seq:
                return response["result"]

    async def ask(self, messages):
        prompt = json.dumps(messages, ensure_ascii=False)
        schema = dict(type="object", required=["tool", "answer"], additionalProperties=False,
                      properties=dict(tool=dict(type="string"), answer=dict(type="string")))
        turn = await self.rpc("turn/start", threadId=self.thread, outputSchema=schema,
                              input=[dict(type="text", text=prompt, text_elements=[])])
        self.turn = turn["turn"]["id"]
        answer = None
        while True:
            event = await self.receive()
            params = event.get("params", {})
            if params.get("threadId") != self.thread:
                continue
            if event.get("method") == "item/completed" and params.get("turnId") == self.turn:
                item = params["item"]
                if item["type"] == "agentMessage":
                    answer = item["text"]
            if event.get("method") == "turn/completed" and params["turn"]["id"] == self.turn:
                self.turn = None
                if params["turn"]["status"] != "completed" or not answer:
                    raise ConnectionError
                return json.loads(answer)


@asynccontextmanager
async def codex(key):
    binary = executable()
    if not binary:
        raise FileNotFoundError
    with tempfile.TemporaryDirectory() as directory:
        env = {k: os.environ[k] for k in ("SYSTEMROOT", "PATH", "TEMP", "TMP", "WINDIR") if k in os.environ}
        env.update(CODEX_HOME=directory, HOME=directory, USERPROFILE=directory, ENDO_OPENAI_KEY=key)
        process = await asyncio.create_subprocess_exec(
            binary, "app-server", "--listen", "stdio://",
            "-c", 'model_provider="endo"',
            "-c", 'model_providers.endo={name="OpenAI",base_url="https://api.openai.com/v1",'
                  'env_key="ENDO_OPENAI_KEY",wire_api="responses"}',
            "-c", 'web_search="disabled"', "-c", "analytics.enabled=false",
            "--disable", "shell_tool", "--disable", "unified_exec", "--disable", "apps",
            env=env, cwd=directory, limit=2**22, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        server = AppServer(process)
        try:
            await server.rpc("initialize", clientInfo=dict(name="endoresearch", version="0.1.0"))
            await server.send(dict(method="initialized"))
            yield server
        finally:
            # Windows can signal process exit before completing pipe callbacks.
            # Finish both streams while their owning event loop is still alive.
            async def finish():
                process.stdin.close()
                try:
                    await process.stdin.wait_closed()
                except (BrokenPipeError, ConnectionResetError):
                    pass
                while await process.stdout.read(65536):
                    pass
                await process.wait()

            try:
                if server.turn and process.returncode is None:
                    await asyncio.wait_for(server.send(dict(id=-1, method="turn/interrupt",
                        params=dict(threadId=server.thread, turnId=server.turn))), 1)
                await asyncio.wait_for(finish(), 2)
            except (OSError, TimeoutError):
                if process.returncode is None:
                    try:
                        process.kill()
                    except ProcessLookupError:
                        pass
                await asyncio.wait_for(process.wait(), 5)


async def deepseek(key, messages):
    import httpx
    async with httpx.AsyncClient(trust_env=False, timeout=40) as client:
        response = await client.post("https://api.deepseek.com/chat/completions",
            headers={"Authorization": "Bearer " + key},
            json=dict(model="deepseek-v4-flash", messages=messages, max_tokens=1500,
                      response_format={"type": "json_object"}, thinking={"type": "disabled"}))
        response.raise_for_status()
        return json.loads(response.json()["choices"][0]["message"]["content"])


async def exchange(ask, question, scope, read):
    allowed = SCOPES[scope]
    messages = [dict(role="system", content=(
        'Return JSON with exactly two strings: "answer" and "tool". Respond in the user language. '
        f'Tool may be "none" or "{allowed}". Use the latter once only when needed. '
        'Do not use shell, files, network or any other tools. Do not invent measurements.')),
        dict(role="user", content=question)]
    used = "none"
    for _ in range(2):
        value = await ask(messages)
        if (not isinstance(value, dict) or value.keys() != {"tool", "answer"}
                or not isinstance(value["answer"], str) or len(value["answer"]) > 10000):
            raise ValueError
        if value["tool"] == "none" and value["answer"].strip():
            return dict(reply=value["answer"], object=used)
        if used != "none" or value["tool"] != allowed or allowed == "none":
            raise PermissionError
        used = allowed
        count = read()
        messages.extend([dict(role="assistant", content=json.dumps(value)),
                         dict(role="user", content=json.dumps({allowed: count}))])
    raise ValueError


async def complete(root, request, key):
    from .projects import call_tool
    scope = request["scope_model"]

    def read():
        identifier = request["id"]
        result = call_tool(root, Grant(identifier), dict(tool=scope, project_id=identifier))
        if result.get("revision") != request["revision"]:
            raise ValueError
        return len(result["data"]["samples"]) if scope == "sample_list" else result["data"]["plate_count"]

    if request["provider"] == "deepseek":
        return await exchange(lambda messages: deepseek(key, messages), request["prompt"], scope, read)
    async with codex(key) as server:
        info = await server.rpc("thread/start", ephemeral=True, sandbox="read-only", approvalPolicy="never",
                                model="gpt-5.4", modelProvider="endo", baseInstructions="Respond only with JSON.")
        server.thread = info["thread"]["id"]
        return await exchange(server.ask, request["prompt"], scope, read)


async def monitor(root, request, key, marker):
    task = asyncio.create_task(complete(root, request, key))
    try:
        async with asyncio.timeout(TIMEOUT):
            while not task.done():
                if marker.exists():
                    return error("CANCELLED", "provider", "已取消。")
                await asyncio.sleep(.1)
            return await task
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


def dispatch(root, request):
    from .projects import call_tool, safe, valid_id
    key = request["id"]
    token = request["message_id"]
    if not valid_id(key) or not isinstance(token, str) or str(UUID(token)) != token:
        raise ValueError
    marker = safe(safe(safe(root) / key) / (".cancel-" + token))
    if request["op"] == "assistant.cancel":
        marker.touch()
        return dict(cancelled=True)
    provider = request["provider"]
    if (provider not in PROVIDERS or request["consent"] is not True or request["scope_model"] not in SCOPES
            or not isinstance(request["prompt"], str) or not 1 <= len(request["prompt"].strip()) <= 10000):
        return error("PERMISSION_DENIED", "consent", "请确认发送范围。")
    state = call_tool(root, Grant(key), dict(tool="project_open", project_id=key))
    if state.get("revision") != request["revision"]:
        return error("STALE_REVISION", "revision", "项目已更新，请重新确认。")
    try:
        secret = credential(provider)
        if not secret:
            return error("NO_KEY", "provider", "未配置 Windows 凭据，请使用离线模拟或先配置密钥。")
        return asyncio.run(monitor(root, request, secret, marker))
    except FileNotFoundError:
        return error("NO_CODEX", "provider", "请安装 Codex CLI 并将 codex.exe 加入 PATH。")
    except TimeoutError:
        return error("TIMEOUT", "provider", "模型请求超时。")
    except Exception:
        return error("PROVIDER_ERROR", "provider", "模型未返回有效结果，请检查网络、密钥和模型权限。")
    finally:
        marker.unlink(missing_ok=True)
