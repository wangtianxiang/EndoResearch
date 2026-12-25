"""Use the official client against a real child process, with the GUI closed."""
import asyncio
from pathlib import Path
import subprocess
import sys
import tempfile

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def exercise(command, folder, key, revision):
    for write in (False, True):
        args = [*command[1:], str(folder), "--project-id", key, "--mcp"]
        if write:
            args.append("--allow-write")
        params = StdioServerParameters(command=command[0], args=args, cwd=str(Path(__file__).resolve().parents[1] / "python"))
        async with stdio_client(params) as (read, send), ClientSession(read, send) as client:
            info = await client.initialize()
            assert info.serverInfo.name == "endoresearch"
            registered = (await client.list_tools()).tools
            assert all(t.outputSchema and t.outputSchema.get("type") == "object" for t in registered)
            names = [t.name for t in registered]
            assert len(set(names)) == len(names) and "qpcr_qc" in names and "plate_get" in names
            assert ("plate_move" in names) == write
            assert ("document_create" in names) == write
            assert "reference_parse" in names and "reference_format" in names
            assert "reference_search" not in names and "reference_verify" not in names
            doc = await client.call_tool("document_catalog", dict(project_id=key, expected_revision=revision))
            assert not doc.isError and doc.structuredContent["data"]["sources"][0]["run_id"] == key
            assert ("omics_analyze" in names) == write
            catalog = await client.call_tool("omics_catalog", dict(project_id=key, expected_revision=revision))
            assert not catalog.isError and catalog.structuredContent["data"] == {"templates": [], "runs": []}
            target = dict(project_id=key, object_id="plate01")
            result = await client.call_tool("plate_get", target)
            assert not result.isError and result.structuredContent["revision"] == revision
            wells = result.structuredContent["wells"]
            move = dict(target, expected_revision=revision, request_id="stdio-swap",
                        args={"mode": "swap", "from": "A1", "to": "B2"})
            changed = await client.call_tool("plate_move", move)
            if not write:
                assert changed.isError and changed.structuredContent["error"] == "PERMISSION_DENIED"
                continue
            assert changed.structuredContent["wells"][0] == wells[5]
            assert (await client.call_tool("plate_move", move)).structuredContent == changed.structuredContent
            stale = await client.call_tool("plate_move", dict(move, request_id="stale"))
            assert stale.isError and stale.structuredContent["error"] == "STALE_REVISION"
            denied = await client.call_tool("project_open", {"project_id": "../outside"})
            assert denied.isError and denied.structuredContent["error"] == "PERMISSION_DENIED"
            assert (await client.call_tool("unknown", target)).isError


if __name__ == "__main__":
    import json

    engine = sys.argv[1]
    with tempfile.TemporaryDirectory(prefix="Endo 中文 ") as name:
        def cli(request):
            return json.loads(subprocess.check_output([engine, name], input=json.dumps(request).encode()))
        key = cli(dict(op="create", title="Test"))["id"]
        asyncio.run(exercise([engine], Path(name), key, 1))
        assert cli(dict(op="open", id=key))["revision"] == 2
