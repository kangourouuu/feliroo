import re
import shutil
import subprocess  # nosec B404
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
REQUIRED_SKILLS = {"write-dispatch-spec", "write-handoff-report", "blind-review"}
FRONTMATTER = re.compile(r"\A---\n(.*?\n)?---\n", re.DOTALL)
KEY_LINE = re.compile(r"^([A-Za-z0-9_-]+):[ \t]*(.*)$")


def parse_frontmatter(text):
    match = FRONTMATTER.match(text)
    if match is None:
        return None
    fields = {}
    for line in (match.group(1) or "").splitlines():
        key = KEY_LINE.match(line)
        if key:
            fields[key.group(1)] = key.group(2).strip().strip("\"'")
    return fields


class SkillDiscoveryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.workspace = Path(cls.tmp.name)
        subprocess.run(["git", "init", "-q", str(cls.workspace)], check=True)  # nosec B603, B607
        shutil.copytree(REPO_ROOT / ".agents" / "skills", cls.workspace / ".agents" / "skills")
        cls.skills_dir = cls.workspace / ".agents" / "skills"
        cls.skill_folders = sorted(p for p in cls.skills_dir.iterdir() if p.is_dir())

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_workspace_is_a_git_repository(self):
        self.assertTrue((self.workspace / ".git").is_dir())

    def test_workspace_has_the_required_skills(self):
        found = {p.name for p in self.skill_folders}
        self.assertLessEqual(REQUIRED_SKILLS, found)

    def test_each_skill_has_skill_file(self):
        for folder in self.skill_folders:
            with self.subTest(skill=folder.name):
                self.assertTrue((folder / "SKILL.md").is_file())

    def test_each_skill_starts_with_frontmatter(self):
        for folder in self.skill_folders:
            with self.subTest(skill=folder.name):
                text = (folder / "SKILL.md").read_text(encoding="utf-8")
                self.assertIsNotNone(parse_frontmatter(text), "missing frontmatter block")

    def test_each_skill_has_non_empty_description(self):
        for folder in self.skill_folders:
            with self.subTest(skill=folder.name):
                fields = parse_frontmatter((folder / "SKILL.md").read_text(encoding="utf-8")) or {}
                self.assertTrue(fields.get("description", "").strip())

    def test_name_when_present_equals_folder_name(self):
        for folder in self.skill_folders:
            with self.subTest(skill=folder.name):
                fields = parse_frontmatter((folder / "SKILL.md").read_text(encoding="utf-8")) or {}
                if "name" in fields:
                    self.assertEqual(fields["name"], folder.name)

    def test_required_skills_have_identical_claude_copy(self):
        for name in sorted(REQUIRED_SKILLS):
            with self.subTest(skill=name):
                claude_copy = REPO_ROOT / ".claude" / "skills" / name / "SKILL.md"
                self.assertTrue(claude_copy.is_file())
                agents_copy = REPO_ROOT / ".agents" / "skills" / name / "SKILL.md"
                self.assertEqual(claude_copy.read_bytes(), agents_copy.read_bytes())

    def test_write_dispatch_spec_carries_reviewer_findings_into_constraints(self):
        rule = (
            "When a previous PR for the same kind of task failed review, copy each failing "
            "reviewer finding into `## Constraints` with its file, its line and the case that failed."
        )
        agents_text = (
            REPO_ROOT / ".agents" / "skills" / "write-dispatch-spec" / "SKILL.md"
        ).read_text(encoding="utf-8")
        claude_text = (
            REPO_ROOT / ".claude" / "skills" / "write-dispatch-spec" / "SKILL.md"
        ).read_text(encoding="utf-8")
        self.assertIn(rule, agents_text)
        self.assertIn(rule, claude_text)
        self.assertEqual(agents_text, claude_text)


if __name__ == "__main__":
    unittest.main()
