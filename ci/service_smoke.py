"""Call the bundled service without importing any of its modules."""
import asyncio
import base64
from datetime import timedelta
import json
import subprocess
import sys


async def check_stats(engine, library, key, run, expected):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(command=engine, args=[library, "--project-id", key, "--mcp"])
    async with stdio_client(params) as (reader, writer), ClientSession(
            reader, writer, read_timeout_seconds=timedelta(seconds=30)) as client:
        await client.initialize()
        result = await client.call_tool("stats_run", dict(project_id=key, expected_revision=5,
                                                          method="welch", **run))
        if result.isError or result.structuredContent["data"] != expected:
            raise RuntimeError("Bundled MCP and CLI statistics differ")


def smoke(engine, library, key):
    def call(tool, **fields):
        payload = dict(project_id=key, tool=tool, expected_revision=5, **fields)
        command = [engine, library, "--project-id", key]
        if "request_id" in fields:
            command.append("--allow-write")
        result = subprocess.run(command, input=json.dumps(payload).encode(), capture_output=True, check=True)
        return json.loads(result.stdout)["data"]

    printed = call("plate_export", plate=1, request_id="print")
    if not printed["rows"]:
        raise RuntimeError("Plate report missing rows")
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
    asyncio.run(asyncio.wait_for(check_stats(engine, library, key, run, stats), timeout=90))
    if stats["comparisons"][0]["effect"] != -1:
        raise RuntimeError("Expression statistics failed")
    spec = dict(kind="bar", order=["0", "1"], title="表达量", ylabel="Expression",
                error="sem", color="#008877", width=800, height=480, font=11)
    version = call("figure_create", **run, spec=spec, request_id="chart")
    exported = call("figure_export", **run, **version, request_id="export-chart")
    if len(exported["files"]) != 4:
        raise RuntimeError("Figure export failed")
    matrix = b"Feature,A1,A2,B1,B2\nGroup,A,A,B,B\nX,9,11,19,21\nY,3,6,2,5"
    saved = call("omics_analyze", request_id="matrix", file=dict(format="csv", content=base64.b64encode(matrix).decode()),
                 rules=dict(layout="features", header=1, group=2, id=1, first=2),
                 comparison=dict(kind="expression", control="A", case="B", qc="", blank="", scale="linear", fdr=.05, fold=2))
    out = call("omics_export", run_id=saved["run_id"], request_id="matrix-files")
    for suffix in ("analyze.py", "replay.py", "volcano.png", "heatmap.svg", "pca.pdf"):
        if not any(f.endswith("/" + suffix) for f in out["files"]):
            raise RuntimeError("Incomplete matrix export")
    selection = dict(style="paper", language="zh", method="none",
                     sources=[dict(kind="omics", run_id=saved["run_id"])])
    draft = call("document_preview", selection=selection)
    doc = call("document_create", selection=selection, digest=draft["digest"], request_id="paper")
    records = call("reference_parse", encoding="bibtex", bibliography="@article{demo, title={Fixture}}")["records"]
    if records[0]["title"] != "Fixture":
        raise RuntimeError("Bibliography import failed")
    entry = dict(status="unverified", locator="", record=records[0])
    doc = call("document_update", **doc, changes=dict(library=[entry]), request_id="cite")
    output = call("document_export", **doc, request_id="publish")
    for suffix in ("references.ris", "references.bib", "references.xml", "references.json", "report.docx", "report.pdf", "report.md", "report.html", "slides.pptx", "evidence.json"):
        if not any(path.endswith("/" + suffix) for path in output["files"]):
            raise RuntimeError("Incomplete report package")


if __name__ == "__main__":
    smoke(*sys.argv[1:])
