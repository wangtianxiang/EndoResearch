"""One UTF-8 JSON request per process, with a host-supplied library root."""
import json
import sys
from pathlib import Path

from endo.projects import handle


def main():
    try:
        request = json.loads(sys.stdin.buffer.read(131072))
        response = handle(Path(sys.argv[1]).resolve(), request)
    except (ValueError, IndexError, RecursionError, OSError):
        response = {"error": "PROJECT_ERROR"}
    print(json.dumps(response, ensure_ascii=True))


if __name__ == "__main__":
    main()
