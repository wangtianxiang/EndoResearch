"""One UTF-8 JSON request per process, with a host-supplied library root."""
import argparse
import json
import sys
from pathlib import Path

from endo.plate_tools import Grant, error
from endo.projects import call_tool, handle


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("library", type=Path)
    parser.add_argument("--project-id")
    parser.add_argument("--allow-write", action="store_true")
    parser.add_argument("--allow-literature", action="store_true")
    modes = parser.add_mutually_exclusive_group()
    for mode in ("mcp", "mcp-config", "diagnose"):
        modes.add_argument("--" + mode, action="store_true")
    options = parser.parse_args()
    if options.mcp or options.mcp_config or options.diagnose:
        import asyncio
        from endo import protocol

        if not options.project_id:
            parser.error("A project ID is required")
        root = options.library.absolute()
        grant = Grant(options.project_id, options.allow_write, options.allow_literature)
        result = call_tool(root, grant, dict(tool="project_open", project_id=grant.project_id))
        if "error" in result:
            parser.error(result["error"])
        if options.mcp_config:
            protocol.configuration(root, grant)
        elif options.diagnose:
            print(json.dumps(dict(revision=result["revision"], writable=grant.writable,
                                  registered=len(protocol.inputs(grant.project_id)))))
        else:
            asyncio.run(protocol.serve(root, grant))
        return
    try:
        raw = sys.stdin.buffer.read(1572865)
        if len(raw) > 1572864:
            raise ValueError
        request = json.loads(raw)
        if options.project_id is not None:
            grant = Grant(options.project_id, options.allow_write, options.allow_literature)
            response = call_tool(options.library.absolute(), grant, request)
        elif options.allow_write or options.allow_literature:
            raise ValueError
        else:
            response = handle(options.library.resolve(), request)
    except (ValueError, IndexError, RecursionError, OSError):
        response = (error("INVALID_REQUEST", "tool", "Invalid request")
                    if options.project_id is not None else {"error": "PROJECT_ERROR"})
    print(json.dumps(response, ensure_ascii=True))


if __name__ == "__main__":
    main()
