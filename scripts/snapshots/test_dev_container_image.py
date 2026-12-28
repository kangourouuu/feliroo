import re
import unittest
from pathlib import Path

DIR = Path(__file__).resolve().parent
REPO_ROOT = DIR.parents[1]
CONTAINERFILE = DIR / "dev-container.Containerfile"


class DevContainerImageTests(unittest.TestCase):
    def test_containerfile_pins_python_3_14(self):
        text = CONTAINERFILE.read_text(encoding="utf-8")
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        self.assertEqual("FROM python:3.14-slim", lines[0])
        needles = ["--require-hashes", "requirements-snapshots.txt", "snapshot-fetch"]
        needles += ["--no-create-home", "nologin", "ENTRYPOINT", "dev-container-run.py"]
        for needle in needles:
            self.assertIn(needle, text)
        for pkg in (r"\bgh\b", r"\bgit\b"):
            self.assertRegex(text, pkg)

    def test_containerfile_copy_sources_exist_in_repository(self):
        text = CONTAINERFILE.read_text(encoding="utf-8")
        sources = []
        for raw in text.splitlines():
            line = raw.strip()
            if line.upper().startswith("COPY "):
                tokens = [t for t in re.split(r"\s+", line)[1:] if not t.startswith("--")]
                self.assertGreaterEqual(len(tokens), 2, line)
                sources.extend(tokens[:-1])
        self.assertIn("requirements-snapshots.txt", sources)
        self.assertIn("scripts/snapshots/dev-container-run.py", sources)
        for src in sources:
            self.assertTrue((REPO_ROOT / src).is_file(), f"missing COPY source: {src}")
