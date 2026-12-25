"""Project-scoped stdio transport. Never infer authority from a tool call."""
import json
from pathlib import Path
import sys

from .plate_tools import error
from .projects import call_tool
from .tools import TOOLS


def inputs(project_id):
    """Inline only bundled schemas. No network or request-controlled references."""
    folder = Path(sys._MEIPASS) if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[2]
    docs = {f.name: json.loads(f.read_text(encoding="utf8")) for f in (folder / "contracts").glob("*.schema.json")}

    def expand(value, name):
        if isinstance(value, list):
            return [expand(v, name) for v in value]
        if not isinstance(value, dict):
            return value
        if "$ref" in value:
            file, _, path = value["$ref"].partition("#")
            name = file or name
            item = docs[name]
            for key in path.split("/")[1:]:
                item = item[key]
            return expand(item, name)
        return {k: expand(v, name) for k, v in value.items() if k not in ("$schema", "$defs")}

    project = {k: expand(v, "project.schema.json")
               for k, v in docs["project.schema.json"]["properties"].items() if k != "payload"}
    plate = expand(docs["plate-tool.schema.json"]["properties"], "plate-tool.schema.json")
    fields = dict(project, **plate, well=plate["args"]["properties"]["from"])
    result = {}
    for alias, tool in TOOLS.items():
        props = {"project_id": dict(type="string", const=project_id)}
        props.update({key: fields[key] for key in tool.fields})
        if tool.write or tool.versioned:
            props["expected_revision"] = fields["revision"]
        if tool.write:
            props["request_id"] = fields["request_id"]
        result[alias] = dict(type="object", required=list(props), properties=props, additionalProperties=False)
    return result


def configuration(root, grant):
    args = [] if getattr(sys, "frozen", False) else ["-m", "endo.cli"]
    args += [str(root), "--project-id", grant.project_id, "--mcp"]
    if grant.writable:
        args.append("--allow-write")
    print("[mcp_servers.endoresearch]")
    print("command =", json.dumps(sys.executable))
    print("args =", json.dumps(args))
    if not getattr(sys, "frozen", False):
        print("cwd =", json.dumps(str(Path(__file__).resolve().parents[1])))


async def serve(root, grant):
    import anyio
    from mcp import types
    from mcp.server.lowlevel import Server
    from mcp.server.stdio import stdio_server

    schemas = inputs(grant.project_id)
    server = Server("endoresearch")

    @server.list_tools()
    async def tools():
        return [types.Tool(name=k, description=t.name + (" (write)" if t.write else " (read only)"),
                           inputSchema=schemas[k], annotations=types.ToolAnnotations(
                               readOnlyHint=not t.write, openWorldHint=False))
                for k, t in TOOLS.items() if grant.writable or not t.write]

    @server.call_tool(validate_input=False)
    async def invoke(name, arguments):
        try:
            if "tool" in arguments or len(json.dumps(arguments, ensure_ascii=False).encode()) > 1572864:
                raise ValueError
            payload = dict(arguments, tool=name)
            result = await anyio.to_thread.run_sync(call_tool, root, grant, payload)
        except Exception:
            result = error("INVALID_REQUEST", "tool", "Invalid tool request")
        failed = "error" in result
        label = result["error"] if failed else f"{name} · revision {result['revision']}"
        return types.CallToolResult(content=[types.TextContent(type="text", text=label)],
                                    structuredContent=result, isError=failed)

    # Reuse the process streams so the frozen bootloader can flush them at exit.
    sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    async with stdio_server(anyio.wrap_file(sys.stdin), anyio.wrap_file(sys.stdout)) as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())
