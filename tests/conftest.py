"""Expose failed test names in Actions annotations without parameters or payloads."""
import os
import re


def pytest_exception_interact(node, call, report):
    if os.environ.get("GITHUB_ACTIONS") != "true" or not report.failed:
        return
    name = re.sub(r"[^A-Za-z0-9_./:]", "_", node.nodeid.split("[")[0])[:160]
    reason = re.sub(r"[^A-Za-z0-9_]", "_", call.excinfo.typename)
    terminal = node.config.pluginmanager.get_plugin("terminalreporter")
    if terminal:
        line = call.excinfo.traceback[-1].lineno + 1 if call.excinfo.traceback else 0
        terminal.write_line(f"\n::error::pytest {name} line {line} ({reason})")
