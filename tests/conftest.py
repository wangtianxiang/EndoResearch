"""Expose CI failure locations without test parameters or request payloads."""
import os
import re
import sys
from threading import Timer, get_ident
import traceback

import pytest


def label(node):
    return re.sub(r"[^A-Za-z0-9_./:]", "_", node.nodeid.split("[")[0])[:160]


@pytest.hookimpl(wrapper=True)
def pytest_runtest_protocol(item, nextitem):
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return (yield)

    def report_slow_test():
        frame = sys._current_frames().get(main)
        frames = traceback.extract_stack(frame)[-6:] if frame else []
        locations = " ".join(f"{os.path.basename(f.filename)}:{f.lineno}" for f in frames)
        writer = item.config.get_terminal_writer()
        writer.line(f"\n::warning::pytest {label(item)} still running after 90s at {locations}")
        writer.flush()

    main = get_ident()
    timer = Timer(90, report_slow_test)
    timer.daemon = True
    timer.start()
    try:
        return (yield)
    finally:
        timer.cancel()


def pytest_exception_interact(node, call, report):
    if os.environ.get("GITHUB_ACTIONS") != "true" or not report.failed:
        return
    reason = re.sub(r"[^A-Za-z0-9_]", "_", call.excinfo.typename)
    terminal = node.config.pluginmanager.get_plugin("terminalreporter")
    if terminal:
        line = call.excinfo.traceback[-1].lineno + 1 if call.excinfo.traceback else 0
        terminal.write_line(f"\n::error::pytest {label(node)} line {line} ({reason})")
