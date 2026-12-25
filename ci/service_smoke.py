"""Call the bundled service without importing any of its modules."""
import base64
import json
import subprocess
import sys


def smoke(engine, library, key):
    def call(tool, **fields):
        payload = dict(project_id=key, tool=tool, expected_revision=5, **fields)
        command = [engine, library, "--project-id", key]
        if "request_id" in fields:
            command.append("--allow-write")
        result = subprocess.run(command, input=json.dumps(payload).encode(), capture_output=True, check=True)
        return json.loads(result.stdout)["data"]

    lines = ["sample,group,gene,ct"]
    for i, value in enumerate([24, 26, 23, 25]):
        name = f"S{i},{i//2}"
        lines.extend([f"{name},R,15", f"{name},T,{value}"])
    data = dict(file=dict(format="csv", content=base64.b64encode("\n".join(lines).encode()).decode()), mapping={})
    qc = call("qpcr_qc", **data)
    options = dict(reference="R", target="T", control="0", reviewed=True, calibrated=False,
                   sha256=qc["sha256"], reason="Synthetic check", exclude=[])
    run = call("qpcr_analyze", **data, options=options, request_id="review")
    stats = call("stats_run", **run, method="welch")
    if stats["comparisons"][0]["effect"] != -1:
        raise RuntimeError("Expression statistics failed")


if __name__ == "__main__":
    smoke(*sys.argv[1:])
