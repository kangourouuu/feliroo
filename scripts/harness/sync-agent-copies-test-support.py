import contextlib
import importlib.util
import io
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "scripts" / "harness" / "sync-agent-copies.py"


def load_sync_module():
    spec = importlib.util.spec_from_file_location("sync_agent_copies", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_tree(root, files):
    for rel_path, content in files.items():
        path = root / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)


def make_dirs(self):
    tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
    return tmp, tmp / "source", tmp / "target"


def run_cli(self, argv, source=None, target=None):
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = load_sync_module().main(argv, source=source, target=target)
    return code, stdout.getvalue(), stderr.getvalue()
