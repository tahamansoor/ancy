import tempfile
import unittest
from pathlib import Path

from ancy.bridge import ToolError
from ancy.tracker import FileTracker


class TrackerTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name, "f.txt")
        self.file.write_text("one\ntwo\n")
        self.tracker = FileTracker(folder.name)

    def assert_code(self, code, tool, **args):
        with self.assertRaises(ToolError) as caught:
            self.tracker.call(tool, {"path": "f.txt", **args})
        self.assertEqual(caught.exception.code, code)

    def call(self, tool, **args):
        return self.tracker.call(tool, {"path": "f.txt", **args})

    def test_needs_a_read_first(self):
        self.assert_code("not_read", "edit", old_text="one", new_text="1")
        self.assert_code("already_exists", "write", content="x")
        self.assertEqual(self.file.read_text(), "one\ntwo\n")

    def test_edits_in_a_row(self):
        self.call("read")
        self.call("edit", old_text="one", new_text="1")
        self.call("edit", old_text="two", new_text="2")
        self.call("write", content="done\n")
        self.assertEqual(self.file.read_text(), "done\n")

    def test_outside_change_is_refused(self):
        self.call("read")
        self.file.write_text("changed\n")
        self.assert_code("stale_file", "edit", old_text="changed", new_text="x")
        self.assert_code("stale_file", "write", content="x")
        self.assertEqual(self.file.read_text(), "changed\n")

    def test_partial_read_allows_edit_but_not_overwrite(self):
        self.call("read", end_line=1)
        self.assert_code("not_read", "write", content="x")
        self.call("edit", old_text="one", new_text="1")
        self.assert_code("not_read", "write", content="x")
        self.call("read")
        self.call("read", end_line=1)
        self.call("write", content="x")

    def test_deleted_file_can_be_created_again(self):
        self.call("read")
        self.file.unlink()
        self.assert_code("not_found", "read")
        self.call("write", content="new\n")

    def test_caller_cannot_set_the_hash(self):
        self.assert_code("bad_request", "write", content="x", expected_hash="sha256:0")


if __name__ == "__main__":
    unittest.main()
