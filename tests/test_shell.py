import json
import signal
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from ancy.bridge import call_tool, find_binary


def running(pid: int) -> bool:
    try:
        return ") Z " not in Path(f"/proc/{pid}/stat").read_text()
    except FileNotFoundError:
        return False


class ShellTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = folder.name

    def test_bridge_waits_longer_than_the_command_limit(self):
        for limit in ({"timeout_ms": 5000}, {"timeout_ms": None}, {}):
            with self.subTest(limit):
                result = call_tool("shell", {"command": "sleep 1", **limit}, self.root, timeout=0.1)
                self.assertEqual((result["exit_code"], result["timed_out"]), (0, False))

    def test_ctrl_c_kills_the_command(self):
        request = {"protocol": 1, "tool": "shell", "root": self.root,
                   "args": {"command": "sleep 30 & echo $! > pid; wait"}}
        proc = subprocess.Popen([find_binary(), "call"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(proc.kill)
        proc.stdin.write(json.dumps(request).encode())
        proc.stdin.close()
        pid_file = Path(self.root, "pid")
        deadline = time.monotonic() + 5
        while not (pid_file.exists() and pid_file.read_text().strip()):
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.01)

        proc.send_signal(signal.SIGINT)
        response = json.loads(proc.stdout.read())
        proc.wait(5)
        proc.stdout.close()
        self.assertEqual(response["error"]["code"], "io_error")
        pid = int(pid_file.read_text())
        deadline = time.monotonic() + 2
        while running(pid) and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertFalse(running(pid))


if __name__ == "__main__":
    unittest.main()
