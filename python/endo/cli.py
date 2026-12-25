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
    options = parser.parse_args()
    try:
        raw = sys.stdin.buffer.read(1572865)
        if len(raw) > 1572864:
            raise ValueError
        request = json.loads(raw)
        if options.project_id is not None:
            grant = Grant(options.project_id, options.allow_write)
            response = call_tool(options.library.absolute(), grant, request)
        elif options.allow_write:
            raise ValueError
        else:
            response = handle(options.library.resolve(), request)
    except (ValueError, IndexError, RecursionError, OSError):
        response = (error("INVALID_REQUEST", "tool", "Invalid request")
                    if options.project_id is not None else {"error": "PROJECT_ERROR"})
    print(json.dumps(response, ensure_ascii=True))


if __name__ == "__main__":
    main()
