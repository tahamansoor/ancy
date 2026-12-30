import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ancy import bridge
from ancy.bridge import ToolError, call_tool


class BridgeTest(unittest.TestCase):
    def assert_code(self, code, *args, **kwargs):
        with self.assertRaises(ToolError) as caught:
            call_tool(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)

    def fake_binary(self, script):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "fake"
        path.write_text(f"#!/bin/sh\n{script}\n")
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
        return mock.patch.dict(os.environ, {"ANCY_TOOLS": str(path)})

    def test_result(self):
        with tempfile.TemporaryDirectory() as root:
            Path(root, "a.txt").write_text("héllo\n", encoding="utf-8")
            self.assertEqual(call_tool("read", {"path": "a.txt"}, root)["content"], "héllo\n")

    def test_tool_errors(self):
        self.assert_code("unknown_tool", "missing", {}, ".")
        self.assert_code("bad_request", "read", {"nope": 1}, ".")

    def test_missing_binary(self):
        with mock.patch.dict(os.environ, {"ANCY_TOOLS": "/nonexistent/ancy-tools"}):
            self.assert_code("tool_crashed", "read", {}, ".")

    def test_broken_binary(self):
        for script in ("exit 3", "echo not-json", "echo '{}'", "exec sleep 5"):
            with self.subTest(script), self.fake_binary(script):
                self.assert_code("tool_crashed", "read", {}, ".", timeout=0.5)


class FindBinaryTest(unittest.TestCase):
    def test_order(self):
        with tempfile.TemporaryDirectory() as folder:
            package = Path(folder, "site", "ancy")
            packaged = package / "bin" / "ancy-tools"
            packaged.parent.mkdir(parents=True)
            packaged.write_text("")
            with mock.patch.object(bridge, "__file__", str(package / "bridge.py")):
                with mock.patch.dict(os.environ, {"ANCY_TOOLS": ""}):
                    self.assertEqual(bridge.find_binary(), str(packaged.resolve()))
                with mock.patch.dict(os.environ, {"ANCY_TOOLS": "/x/tools"}):
                    self.assertEqual(bridge.find_binary(), "/x/tools")


if __name__ == "__main__":
    unittest.main()
