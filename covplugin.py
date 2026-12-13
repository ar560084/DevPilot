"""Tiny pytest plugin: line coverage via sys.settrace (no external dependency)."""
import json
import os
import sys
import threading

_hits: set = set()
_root = os.environ.get("DEVPILOT_ROOT", "")


def _tracer(frame, event, arg):
    fn = frame.f_code.co_filename
    if not fn.startswith(_root) or "/tests/" in fn:
        return None
    if event in ("call", "line"):
        _hits.add((fn[len(_root) + 1:], frame.f_lineno))
    return _tracer


def pytest_configure(config):
    sys.settrace(_tracer)
    threading.settrace(_tracer)


def pytest_unconfigure(config):
    sys.settrace(None)
    out = os.environ.get("DEVPILOT_COV_OUT")
    if out:
        with open(out, "w") as f:
            json.dump(sorted(_hits), f)
