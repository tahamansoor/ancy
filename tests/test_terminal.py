"""Approval in a real terminal, with a stand-in model."""

import os
import pty
import select
import signal
import sys
import tempfile
import time
import unittest
from pathlib import Path

CHILD = """
import sys, time
from ancy import cli
from ancy.llm import ToolCall
from ancy.tools import Toolbox

box = Toolbox(sys.argv[1], cli.approve)
print("READY", flush=True)
time.sleep(0.5)  # the parent types now, before any question
for name in ("first", "second"):
    box.run(ToolCall("1", "write", {"path": name, "content": "x"}))
    print("DONE", flush=True)
"""


class TerminalTest(unittest.TestCase):
    def read_until(self, text: str) -> None:
        seen = self.output.find(text, self.position)
        deadline = time.monotonic() + 10
        while seen < 0:
            self.assertLess(time.monotonic(), deadline, self.output)
            if select.select([self.fd], [], [], 0.1)[0]:
                self.output += os.read(self.fd, 4096).decode(errors="replace")
            seen = self.output.find(text, self.position)
        self.position = seen + len(text)

    def test_answers(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        pid, self.fd = pty.fork()
        if pid == 0:
            os.execv(sys.executable, [sys.executable, "-c", CHILD, folder.name])
        self.addCleanup(os.waitpid, pid, 0)
        self.addCleanup(os.close, self.fd)
        self.addCleanup(os.kill, pid, signal.SIGKILL)
        self.output, self.position = "", 0

        self.read_until("READY")
        os.write(self.fd, b"y\n")  # typed ahead: must not count
        self.read_until("Allow?")
        os.write(self.fd, b"n\n")
        self.read_until("DONE")
        self.assertFalse(Path(folder.name, "first").exists())
        self.read_until("Allow?")
        os.write(self.fd, b"y\n")
        self.read_until("DONE")
        self.assertEqual(Path(folder.name, "second").read_text(), "x")


if __name__ == "__main__":
    unittest.main()
