"""Exercise the public transports against a single synthetic project."""
import asyncio
from contextlib import closing, contextmanager
from datetime import timedelta
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from uuid import uuid4

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from python.endo.projects import handle
from python.endo.tools import TOOLS


@contextmanager
def checkpoint(capsys, label):
    """Report the failing transport step without logging payloads or local paths."""
    try:
        yield
    except Exception as exc:
        with capsys.disabled():
            print(f"\n::error::Transport check failed at {label} ({type(exc).__name__})", flush=True)
        raise


def test_concurrent_processes_replay_and_reopen(tmp_path, capsys):
    root = tmp_path / "共享 项目"
    created = handle(root, dict(op="create", title="Synthetic", draft="private-draft-sentinel"))
    key = created["id"]
    other = handle(root, dict(op="create", title="Second"))
    db = root / key / "project.sqlite"
    cwd = Path(__file__).resolve().parents[1] / "python"
    command = [sys.executable, "-m", "endo.cli", str(root), "--project-id", key, "--allow-write"]
    params = StdioServerParameters(command=command[0], args=[*command[1:], "--mcp"], cwd=str(cwd))
    target = dict(project_id=key, object_id="plate01")

    def cli(name, args):
        process = subprocess.run(command, cwd=cwd, input=json.dumps(dict(args, tool=name)).encode(),
                                 capture_output=True, timeout=30, check=True)
        assert not process.stderr
        return json.loads(process.stdout)

    async def run():
        async with stdio_client(params) as (reader, writer), ClientSession(
                reader, writer, read_timeout_seconds=timedelta(seconds=30)) as client:
            with checkpoint(capsys, "MCP initialization"):
                await client.initialize()
                await client.list_tools()

            async def mcp(name, args):
                with checkpoint(capsys, "MCP write session " + name):
                    reply = await client.call_tool(name, args)
                data = reply.structuredContent
                assert reply.isError == ("error" in data)
                assert "private-draft-sentinel" not in json.dumps(data)
                return data

            denied = dict(target, project_id=other["id"])
            assert (await mcp("plate_get", denied))["error"] == "PERMISSION_DENIED"
            assert (await asyncio.to_thread(cli, "plate_get", denied))["error"] == "PERMISSION_DENIED"
            for revision in (1, 2):
                move = dict(target, expected_revision=revision,
                            args={"mode": "swap", "from": "A1", "to": "B2", "target_plate": "plate02"})
                a, b = [dict(move, request_id=str(uuid4())) for _ in range(2)]
                # Queue both clients behind an independent writer. Either one can win.
                with closing(sqlite3.connect(db)) as lock:
                    lock.execute("BEGIN IMMEDIATE")
                    first = asyncio.create_task(asyncio.to_thread(cli, "plate_move", a))
                    second = asyncio.create_task(mcp("plate_move", b))
                    await asyncio.sleep(.15)
                    lock.rollback()
                left, right = await asyncio.gather(first, second)
                assert sorted(x.get("error", "ok") for x in (left, right)) == ["STALE_REVISION", "ok"]
                if "error" in right:
                    assert await mcp("plate_move", a) == left
                else:
                    assert await asyncio.to_thread(cli, "plate_move", b) == right
                plate = await mcp("plate_get", target)
                assert plate["revision"] == revision + 1
                assert plate == await asyncio.to_thread(cli, "plate_get", target)
                assert plate == handle(root, dict(op="assistant.tool", id=key,
                                                  payload=dict(target, tool="plate_get")))
                expected = created["layout"]["wells"][17 if revision == 1 else 0]
                assert plate["wells"][0] == expected
            context = dict(project_id=key)
            assert await mcp("sample_list", context) == await asyncio.to_thread(cli, "sample_list", context)
            events = await mcp("project_changes", dict(context, after=0))
            assert [e["revision"] for e in events["data"]["events"] if e["op"] == "plate.swap"] == [2, 3]

    with checkpoint(capsys, "writer competition"):
        asyncio.run(asyncio.wait_for(run(), timeout=120))
    reopened = handle(root, dict(op="open", id=key))
    assert reopened["revision"] == 3 and reopened["layout"] == created["layout"]
    assert reopened["draft"] == created["draft"]
    assert handle(root, dict(op="open", id=other["id"])) == other
    with closing(sqlite3.connect(db)) as check:
        assert check.execute("SELECT count(*) FROM plate_moves").fetchone() == (2,)
        assert check.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    db.rename(db.with_suffix(".closed"))


def test_read_only_snapshot_matches_host_and_assistant(tmp_path, capsys):
    from base64 import b64encode
    from shutil import copytree

    from test_analysis import CSV, OPTIONS

    root = tmp_path / "original"
    key = handle(root, dict(op="create", title="Synthetic"))["id"]
    source = dict(file=dict(format="csv", content=b64encode(CSV.encode()).decode()), mapping={})

    def local(op, **args):
        return handle(root, dict(op=op, id=key, revision=1, **args))

    check = local("qpcr.qc", **source)
    run = local("qpcr.analyze", **source, request_id="review", options=dict(OPTIONS, sha256=check["sha256"]))
    spec = dict(kind="scatter", error="sem", title="Test", ylabel="Example", color="#008888",
                order=["V", "L"], width=720, height=480, font=11)
    figure = local("figure.create", **run, spec=spec, request_id="create")
    proposal = dict(tool="figure_update", project_id=key, expected_revision=1, **run, **figure,
                    request_id=str(uuid4()), spec=dict(spec, color="#2666c9"))
    change = dict(op="assistant.tool", id=key, payload=proposal)
    assert handle(root, change)["error"] == "PERMISSION_DENIED"
    assert handle(root, dict(change, approved=True))["data"]["version"] == 2
    duplicate = copytree(root, tmp_path / "copy")
    args = ["-m", "endo.cli", str(duplicate), "--project-id", key]
    cwd = str(Path(__file__).resolve().parents[1] / "python")
    params = StdioServerParameters(command=sys.executable, args=[*args, "--mcp"], cwd=cwd)

    async def read_back():
        async with stdio_client(params) as (reader, writer), ClientSession(
                reader, writer, read_timeout_seconds=timedelta(seconds=30)) as client:
            with checkpoint(capsys, "MCP initialization"):
                await client.initialize()
                await client.list_tools()
            for name, fields in [("qpcr_qc", source), ("analysis_get", run), ("stats_run", dict(run, method="welch")),
                                 ("analysis_list", {}), ("figure_list", run)]:
                inputs = dict(project_id=key, expected_revision=1, **fields)
                payload = dict(tool=name, **inputs)
                with checkpoint(capsys, "read-only MCP " + name):
                    result = await client.call_tool(name, inputs)
                    assert not result.isError
                with checkpoint(capsys, "CLI and host parity " + name):
                    out = await asyncio.to_thread(subprocess.check_output, [sys.executable, *args], cwd=cwd,
                                                  input=json.dumps(payload).encode(), timeout=30)
                    assert result.structuredContent == json.loads(out)
                    data = result.structuredContent["data"]
                    assert data == local(TOOLS[name].op, **fields)
                    if name in ("analysis_list", "figure_list"):
                        assert handle(root, dict(op="assistant.tool", id=key, payload=payload))["data"] == data
                    if name == "figure_list":
                        assert [v["spec"]["color"] for v in data["figures"]] == ["#2666c9", "#008888"]
            denied = await client.call_tool("figure_update", {k: v for k, v in proposal.items() if k != "tool"})
            assert denied.isError and denied.structuredContent["error"] == "PERMISSION_DENIED"

    with checkpoint(capsys, "snapshot readback"):
        asyncio.run(asyncio.wait_for(read_back(), timeout=120))
