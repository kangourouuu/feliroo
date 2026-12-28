import contextlib
import importlib.util
import io
import json
from pathlib import Path

HARNESS_DIR = Path(__file__).resolve().parent
SCRIPT_PATH = HARNESS_DIR / "pick-review-tier.py"


def load_picker_module():
    spec = importlib.util.spec_from_file_location("pick_review_tier", SCRIPT_PATH)
    if spec is None or spec.loader is None:
        raise FileNotFoundError(f"missing script: {SCRIPT_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_picker(module, argv):
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        exit_code = module.main(argv)
    return exit_code, json.loads(stdout.getvalue()), stderr.getvalue()
