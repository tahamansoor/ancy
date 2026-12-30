import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ancy.project import ProjectError, open_project


class ProjectTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name).resolve()
        self.home = self.tmp / "home"
        self.root = self.tmp / "work" / "my app!"
        (self.root / "sub").mkdir(parents=True)
        self.home.mkdir()
        env = mock.patch.dict(os.environ, {"HOME": str(self.home), "ANCY_HOME": ""})
        env.start()
        self.addCleanup(env.stop)

    def test_same_project_same_folder(self):
        (self.root / ".git").mkdir()
        (self.tmp / "link").symlink_to(self.root)
        first = open_project(self.root)
        meta = (first / "meta.json").read_text()
        for start in (self.root, self.root / "sub", self.tmp / "link"):
            self.assertEqual(open_project(start), first)
        self.assertEqual((first / "meta.json").read_text(), meta)
        self.assertEqual(json.loads(meta)["path"], str(self.root))
        self.assertEqual(first.parent, self.home / ".ancy" / "projects")
        self.assertTrue(first.name.startswith("my-app-"))
        self.assertEqual(first.stat().st_mode & 0o777, 0o700)
        self.assertEqual([p.name for p in first.iterdir()], ["meta.json"])
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), [".git", "sub"])

    def test_different_projects_differ(self):
        other = self.tmp / "other" / "my app!"
        other.mkdir(parents=True)
        self.assertNotEqual(open_project(self.root), open_project(other))

    def test_a_repository_at_home_is_ignored(self):
        (self.home / ".git").mkdir()
        (self.home / "a").mkdir()
        (self.home / "b").mkdir()
        self.assertNotEqual(open_project(self.home / "a"), open_project(self.home / "b"))

    def test_damaged_and_foreign_meta(self):
        meta = open_project(self.root) / "meta.json"
        meta.write_text("{")
        open_project(self.root)
        self.assertEqual(json.loads(meta.read_text())["path"], str(self.root))
        meta.write_text(json.dumps({"path": "/elsewhere"}))
        with self.assertRaises(ProjectError):
            open_project(self.root)


if __name__ == "__main__":
    unittest.main()
