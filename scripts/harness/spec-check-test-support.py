import contextlib
import importlib.util
import io
import tempfile
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve().parent / "spec-check.py"


VALID_SPEC = (
    "# Task Spec\n\n**Status:** READY\n\n"
    "## Target\nValidate spec and report files.\n\n"
    "## Change\nAdd spec-check.py and unit tests.\n\n"
    "## Allowed files\n- scripts/harness/spec-check.py\n\n"
    "## Constraints\nStandard library only.\n\n"
    "## Evidence\nUnit tests pass.\n\n"
    "## Business rule\nno\n"
)

VALID_REPORT = (
    "# Report\n\n## Handoff\n\n**Dispatch:** ctx_1\n\n**Status:** DONE\n\n"
    "### Changed files\n- scripts/harness/spec-check.py\n\n"
    "### Open items\nNone.\n\n### Evidence\nUnit tests pass.\n"
)


_LOADED_MODULE = None


def load_spec_check():
    global _LOADED_MODULE
    if _LOADED_MODULE is None:
        spec = importlib.util.spec_from_file_location("spec_check", SCRIPT_PATH)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _LOADED_MODULE = module
    return _LOADED_MODULE


def write_temp_file(self, content):
    temp_dir = tempfile.TemporaryDirectory()
    self.addCleanup(temp_dir.cleanup)
    path = Path(temp_dir.name) / "doc.md"
    path.write_text(content, encoding="utf-8")
    return path


def run_check(self, argv):
    module = load_spec_check()
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        try:
            code = module.main(argv)
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else 1
    return code, stdout.getvalue(), stderr.getvalue()


def check_content(self, content, kind):
    return self.run_check([str(self.write_temp_file(content)), "--kind", kind])
