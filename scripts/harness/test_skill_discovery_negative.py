import os
import shutil
import subprocess  # nosec B404
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
BLOCK_SCALARS = frozenset({">", ">-", ">+", "|", "|-", "|+"})


def unquote_yaml_scalar(value):
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1].strip()
    return value.strip()


def parse_frontmatter(text):
    lines = text.splitlines()
    if len(lines) < 3 or lines[0] != "---":
        raise ValueError("SKILL.md must start with a '---' YAML frontmatter block")
    fields = {}
    block_key = None
    for line in lines[1:]:
        if line == "---":
            if not fields:
                raise ValueError("YAML frontmatter contains no keys")
            return {
                key: " ".join(value).strip() if isinstance(value, list) else value
                for key, value in fields.items()
            }
        if block_key is not None:
            if line.startswith((" ", "\t")):
                fields[block_key].append(line.strip())
                continue
            if line == "":
                continue
            block_key = None
        if line.startswith((" ", "\t")) or ":" not in line:
            raise ValueError(f"Invalid YAML frontmatter line: {line!r}")
        key, raw_value = line.split(":", 1)
        key = key.strip()
        if not key or any(ch.isspace() for ch in key):
            raise ValueError(f"Invalid YAML frontmatter key: {key!r}")
        if key in fields:
            raise ValueError(f"Duplicate YAML frontmatter key: {key!r}")
        value = raw_value.strip()
        if value in BLOCK_SCALARS:
            fields[key] = []
            block_key = key
        else:
            fields[key] = unquote_yaml_scalar(value)
    raise ValueError("YAML frontmatter is missing a closing '---' line")


def discover_workspace_skills(workspace):
    skills_dir = workspace / ".agents" / "skills"
    if not skills_dir.is_dir():
        raise ValueError(f"Missing skills directory: {skills_dir}")
    discovered = {}
    for folder in sorted(skills_dir.iterdir()):
        if not folder.is_dir():
            continue
        skill_file = folder / "SKILL.md"
        if not skill_file.is_file():
            raise ValueError(f"Missing SKILL.md in skill folder: {folder.name}")
        frontmatter = parse_frontmatter(skill_file.read_text(encoding="utf-8"))
        description = frontmatter.get("description", "")
        if not description:
            raise ValueError(f"Missing or empty description in {folder.name}/SKILL.md")
        if "name" in frontmatter and frontmatter["name"] != folder.name:
            raise ValueError(
                f"Frontmatter name {frontmatter['name']!r} does not match folder {folder.name!r}"
            )
        discovered[folder.name] = {
            "name": frontmatter.get("name", folder.name),
            "description": description,
            "path": skill_file,
        }
    return discovered


class SkillDiscoveryNegativeTest(unittest.TestCase):
    def make_git_workspace(self):
        workspace = Path(self.enterContext(tempfile.TemporaryDirectory()))
        env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        subprocess.run(  # nosec B603, B607
            ["git", "init"],
            cwd=workspace,
            env=env,
            check=True,
            capture_output=True,
            text=True,
        )
        self.assertTrue((workspace / ".git").is_dir())
        return workspace

    def write_skill(self, workspace, folder_name, content):
        skill_dir = workspace / ".agents" / "skills" / folder_name
        skill_dir.mkdir(parents=True, exist_ok=True)
        skill_file = skill_dir / "SKILL.md"
        skill_file.write_text(content, encoding="utf-8")
        return skill_file

    def test_repository_skills_pass_strict_discovery_in_temporary_git_workspace(self):
        workspace = self.make_git_workspace()
        shutil.copytree(REPO_ROOT / ".agents" / "skills", workspace / ".agents" / "skills")
        expected_folders = {
            entry.name for entry in (workspace / ".agents" / "skills").iterdir() if entry.is_dir()
        }
        self.assertTrue(expected_folders)
        discovered = discover_workspace_skills(workspace)
        self.assertEqual(set(discovered), expected_folders)
        for folder_name in expected_folders:
            self.assertEqual(discovered[folder_name]["name"], folder_name)
            self.assertTrue(discovered[folder_name]["description"])

    def test_omitted_name_defaults_to_folder_name_and_block_description_parses(self):
        workspace = self.make_git_workspace()
        self.write_skill(
            workspace,
            "omitted-name",
            '---\ndescription: "Valid skill without explicit name."\n---\n\n# Body\n',
        )
        self.write_skill(
            workspace,
            "multiline-skill",
            "---\ndescription: >-\n  First line.\n\n  Second line.\nname: multiline-skill\n---\n",
        )
        (workspace / ".agents" / "skills" / "README.txt").write_text("ignored\n", encoding="utf-8")
        discovered = discover_workspace_skills(workspace)
        self.assertEqual(set(discovered), {"omitted-name", "multiline-skill"})
        self.assertEqual(discovered["omitted-name"]["name"], "omitted-name")
        self.assertEqual(
            discovered["omitted-name"]["description"],
            "Valid skill without explicit name.",
        )
        self.assertEqual(discovered["multiline-skill"]["name"], "multiline-skill")
        self.assertEqual(discovered["multiline-skill"]["description"], "First line. Second line.")

    def test_missing_skills_dir_and_missing_skill_file_fail(self):
        empty_workspace = self.make_git_workspace()
        with self.assertRaises(ValueError):
            discover_workspace_skills(empty_workspace)
        workspace = self.make_git_workspace()
        (workspace / ".agents" / "skills" / "broken-skill").mkdir(parents=True)
        with self.assertRaises(ValueError):
            discover_workspace_skills(workspace)

    def test_invalid_frontmatter_and_mismatched_name_fail(self):
        cases = {
            "missing-frontmatter": "# No frontmatter\n",
            "unclosed-frontmatter": "---\nname: probe\ndescription: Unclosed\n",
            "empty-frontmatter": "---\n---\n# Body\n",
            "malformed-line": "---\nnot-a-key\ndescription: Valid\n---\n",
            "invalid-key": "---\nbad key: value\ndescription: Valid\n---\n",
            "duplicate-key": "---\ndescription: First\ndescription: Second\n---\n",
            "missing-description": "---\nname: probe\n---\n",
            "empty-description": "---\nname: probe\ndescription:\n---\n",
            "quoted-empty-description": '---\nname: probe\ndescription: ""\n---\n',
            "empty-block-description": "---\nname: probe\ndescription: >-\n---\n",
            "mismatched-name": "---\nname: other-name\ndescription: Valid\n---\n",
            "empty-name": "---\nname:\ndescription: Valid\n---\n",
        }
        for label, content in cases.items():
            with self.subTest(case=label):
                workspace = self.make_git_workspace()
                self.write_skill(workspace, "probe", content)
                with self.assertRaises(ValueError):
                    discover_workspace_skills(workspace)


if __name__ == "__main__":
    unittest.main()
