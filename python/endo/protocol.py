"""Project-scoped stdio transport. Never infer authority from a tool call."""
import json
from pathlib import Path
import sys

from .plate_tools import error
from .projects import call_tool
from .tools import TOOLS


def schemas(project_id):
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
    # Describe successful structuredContent per tool. Business errors use isError.
    envelope = docs["tool-result.schema.json"]["oneOf"][-1]
    plate_result = docs["plate-result.schema.json"]["oneOf"][0]
    data = {
        "reference_search": "reference.search",
        "reference_verify": "reference.verify",
        "reference_parse": "reference.parse",
        "reference_format": "reference.format",
        "document_catalog": "document.catalog",
        "document_preview": "document.preview",
        "document_create": "document.create",
        "document_get": "document.get",
        "document_check": "document.check",
        "document_diff": "document.diff",
        "document_update": "document.update",
        "document_extract": "document.extract",
        "document_export": "document.export",
        "omics_inspect": "omics.inspect",
        "omics_preview": "omics.preview",
        "omics_catalog": "omics.catalog",
        "omics_template": "omics.template",
        "omics_analyze": "omics.analyze",
        "omics_get": "omics.get",
        "omics_export": "omics.export",
        "project_open": "summary", "project_get_context": "summary", "experiment_update": "summary",
        "history_undo": "summary", "plate_design": "summary", "project_changes": "changes",
        "sample_list": "roster", "plate_export": "mix", "mix_calculate": "mix", "mix_export": "mix",
        "qpcr_plan": "qpcr.plan", "qpcr_import": "qpcr.preview", "qpcr_qc": "analysis.check",
        "qpcr_analyze": "analysis.saved", "analysis_list": "analysis.list", "analysis_get": "analysis.report",
        "stats_run": "analysis.statistics", "figure_list": "figure.list", "figure_create": "figure.saved",
        "figure_update": "figure.saved", "figure_preview": "figure.preview", "figure_export": "figure.files",
        "plate_preview": "studio.preview", "plate_apply": "summary", "plate_batch": "summary",
        "plate_template": "studio.saved", "plate_templates": "studio.catalog",
        "raw_index": "index",
    }
    outputs = {}
    for alias in TOOLS:
        if alias in ("plate_get", "plate_move", "plate_lock"):
            outputs[alias] = dict(type="object", **expand(plate_result, "plate-result.schema.json"))
            continue
        prefix, _, key = data[alias].rpartition(".")
        source = (prefix or "tool-result") + ".schema.json"
        body = expand(docs[source]["$defs"][key], source)
        props = dict(envelope["properties"], data=body)
        outputs[alias] = expand(dict(envelope, type="object", properties=props), "tool-result.schema.json")
    return result, outputs


def inputs(project_id):
    return schemas(project_id)[0]


def configuration(root, grant):
    args = [] if getattr(sys, "frozen", False) else ["-m", "endo.cli"]
    args += [str(root), "--project-id", grant.project_id, "--mcp"]
    if grant.literature:
        args.append("--allow-literature")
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

    # Initialize native statistics libraries on the main thread before the
    # stdio reader holds a blocking read. Keep one-shot CLI calls lazy.
    from . import inference  # noqa: F401

    requests, responses = schemas(grant.project_id)
    server = Server("endoresearch")

    @server.list_tools()
    async def tools():
        return [types.Tool(name=k, description=t.name + (" (write)" if t.write else " (read only)"),
                           inputSchema=requests[k], outputSchema=responses[k], annotations=types.ToolAnnotations(
                               readOnlyHint=not t.write, openWorldHint=k in ("reference_search","reference_verify")))
                for k, t in TOOLS.items() if (grant.writable or not t.write)
                and (grant.literature or k not in ("reference_search","reference_verify"))]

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
