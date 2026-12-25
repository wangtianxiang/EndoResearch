import asyncio
import json
from pathlib import Path
import subprocess
import sys
import tomllib

from jsonschema import Draft202012Validator

from ci.mcp_smoke import exercise
from python.endo.projects import handle
from python.endo.protocol import inputs
from python.endo.tools import TOOLS


def test_official_client_and_reopen(tmp_path):
    folder = tmp_path / "中文 路径"
    created = handle(folder, dict(op="create", title="Synthetic"))
    key = created["id"]
    cmd = [sys.executable, "-m", "endo.cli"]
    asyncio.run(exercise(cmd, folder, key, 1))
    opened = handle(folder, dict(op="open", id=key))
    assert opened["revision"] == 2
    assert opened["layout"]["wells"][0] == created["layout"]["wells"][5]
    path = folder / key / "project.sqlite"
    path.rename(path.with_suffix(".closed"))


def test_config_and_diagnostics(tmp_path):
    key = handle(tmp_path, dict(op="create", title="Synthetic"))["id"]
    schemas = inputs(key)
    assert schemas.keys() == TOOLS.keys()
    for schema in schemas.values():
        Draft202012Validator.check_schema(schema)
        assert "$ref" not in json.dumps(schema)
    cwd = Path(__file__).resolve().parents[1] / "python"
    cmd = [sys.executable, "-m", "endo.cli", str(tmp_path), "--project-id", key]
    config = tomllib.loads(subprocess.check_output([*cmd, "--mcp-config"], cwd=cwd).decode())
    args = config["mcp_servers"]["endoresearch"]["args"]
    assert "--mcp" in args and "--allow-write" not in args
    assert json.loads(subprocess.check_output([*cmd, "--diagnose"], cwd=cwd)) == dict(
        revision=1, writable=False, registered=len(TOOLS))
