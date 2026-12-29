import runpy
import unittest
from pathlib import Path

SUPPORT = runpy.run_path(str(Path(__file__).resolve().parent / "sync-agent-copies-test-support.py"))
WINDOWS_SUPPORT = runpy.run_path(
    str(Path(__file__).resolve().parent / "fixtures" / "windows-test-support.py")
)
REPO_ROOT = SUPPORT["REPO_ROOT"]
write_tree = SUPPORT["write_tree"]

SKILLS_DIR = REPO_ROOT / ".agents" / "skills"


EXPECTED_SKILLS = {
    "write-dispatch-spec",
    "write-handoff-report",
    "blind-review",
    "orchestrate-pr",
    "merge-approved-pr",
    "fix-review-findings",
}
REQUIRED_GITIGNORE_LINES = [
    ".coverage",
    ".agent-runs/",
    ".claude/settings.local.json",
    "CLAUDE.local.md",
]
REQUIRED_SPEC_SECTIONS = [
    "**Status:** READY",
    "## Target",
    "## Change",
    "## Allowed files",
    "## Constraints",
    "## Evidence",
    "## Business rule",
]


def parse_frontmatter(text):
    lines = text.splitlines()
    if len(lines) < 3 or lines[0].strip() != "---":
        return None
    fields = {}
    for line in lines[1:]:
        if line.strip() == "---":
            return fields
        if ":" not in line:
            return None
        key, value = line.split(":", 1)
        fields[key.strip()] = value.strip()
    return None


class SyncAgentCopiesTest(unittest.TestCase):
    make_dirs = SUPPORT["make_dirs"]
    run_cli = SUPPORT["run_cli"]

    def test_sync_copies_skill_folder_and_stays_inside_target(self):
        tmp, source, target = self.make_dirs()
        files = {
            "write-dispatch-spec/SKILL.md": "skill body\n",
            "write-dispatch-spec/spec-template.md": "template\n",
            "write-dispatch-spec/nested/extra.txt": "extra\n",
        }
        write_tree(source, files)
        self.assertEqual(self.run_cli([], source, target), (0, "", ""))
        self.assertEqual({p.name for p in tmp.iterdir()}, {"source", "target"})
        self.assertTrue(all((target / p).read_text() == body for p, body in files.items()))

    def test_sync_removes_stale_entries_and_replaces_conflicting_types(self):
        _, source, target = self.make_dirs()
        write_tree(
            source,
            {"keep-skill/SKILL.md": "new\n", "alpha/SKILL.md": "alpha\n", "plain.txt": "plain\n"},
        )
        write_tree(
            target,
            {
                "keep-skill/SKILL.md": "old\n",
                "keep-skill/obsolete.md": "stale\n",
                "removed-skill/SKILL.md": "removed\n",
                "alpha": "file\n",
                "plain.txt/child.txt": "child\n",
            },
        )
        (target / "empty-stale-dir").mkdir(parents=True)
        self.assertEqual(self.run_cli([], source, target)[0], 0)
        self.assertEqual((target / "keep-skill/SKILL.md").read_text(), "new\n")
        self.assertEqual((target / "alpha/SKILL.md").read_text(), "alpha\n")
        self.assertEqual((target / "plain.txt").read_text(), "plain\n")
        self.assertTrue(
            all(
                not (target / gone).exists()
                for gone in ("keep-skill/obsolete.md", "removed-skill", "empty-stale-dir")
            )
        )

    def test_check_exits_one_on_drift_without_writing_and_zero_after_sync(self):
        _, source, target = self.make_dirs()
        write_tree(source, {"alpha/SKILL.md": "expected\n"})
        code, stdout, _ = self.run_cli(["--check"], source, target)
        self.assertTrue(
            code == 1 and "alpha/SKILL.md" in stdout.splitlines() and not target.exists()
        )
        self.assertEqual(self.run_cli([], source, target), (0, "", ""))
        self.assertEqual(self.run_cli(["--check"], source, target), (0, "", ""))
        write_tree(target, {"alpha/SKILL.md": "drifted\n", "stale.md": "extra\n"})
        (target / "stale-dir").mkdir()
        code, stdout, _ = self.run_cli(["--check"], source, target)
        self.assertEqual(code, 1)
        self.assertTrue({"alpha/SKILL.md", "stale.md", "stale-dir"}.issubset(stdout.splitlines()))
        self.assertEqual((target / "alpha/SKILL.md").read_text(), "drifted\n")
        self.assertTrue((target / "stale.md").exists() and (target / "stale-dir").is_dir())

    def test_missing_or_symlinked_source_exits_one(self):
        tmp, source, target = self.make_dirs()
        code, _, err = self.run_cli([], source, target)
        self.assertTrue(code == 1 and err.strip() and not target.exists())
        outside = tmp / "outside.md"
        outside.write_text("secret\n")
        (source / "alpha").mkdir(parents=True)
        WINDOWS_SUPPORT["symlink_or_skip"](source / "alpha/SKILL.md", outside)
        self.assertEqual(self.run_cli([], source, target)[0], 1)
        self.assertEqual(self.run_cli(["--check"], source, target)[0], 1)
        self.assertFalse(target.exists())
        real_dir, linked = tmp / "real-source", tmp / "linked-source"
        write_tree(real_dir, {"alpha/SKILL.md": "ok\n"})
        WINDOWS_SUPPORT["symlink_or_skip"](linked, real_dir)
        self.assertEqual(self.run_cli([], linked, target)[0], 1)

    def test_real_repo_skills_template_and_gitignore(self):
        code, stdout, stderr = self.run_cli(["--check"])
        self.assertEqual((code, stdout), (0, ""), f"Unexpected drift:\n{stdout}{stderr}")
        skill_folders = [entry for entry in sorted(SKILLS_DIR.iterdir()) if entry.is_dir()]
        self.assertTrue(EXPECTED_SKILLS.issubset({folder.name for folder in skill_folders}))
        for folder in skill_folders:
            skill_file = folder / "SKILL.md"
            self.assertTrue(skill_file.is_file(), f"Missing SKILL.md in {folder.name}")
            frontmatter = parse_frontmatter(skill_file.read_text())
            self.assertIsNotNone(frontmatter)
            self.assertEqual(frontmatter.get("name"), folder.name)
            self.assertTrue(
                frontmatter.get("description") and "\n" not in frontmatter["description"]
            )
        template = (SKILLS_DIR / "write-dispatch-spec/spec-template.md").read_text()
        self.assertTrue(all(item in template for item in REQUIRED_SPEC_SECTIONS))
        self.assertIn(".agent-runs/report.md", template)
        self.assertIn("**Status:**", (SKILLS_DIR / "write-dispatch-spec/SKILL.md").read_text())
        gitignore_lines = (REPO_ROOT / ".gitignore").read_text().splitlines()
        self.assertTrue(all(entry in gitignore_lines for entry in REQUIRED_GITIGNORE_LINES))


if __name__ == "__main__":
    unittest.main()
