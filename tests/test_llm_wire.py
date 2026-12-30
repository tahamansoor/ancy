"""Runs the real SDK against a local server standing in for Claude."""

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import anthropic

from ancy.llm import Claude, LLMError, ToolCall, ToolResult
from ancy.tools import DEFINITIONS

MESSAGE = {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-6",
           "content": [], "stop_reason": None, "stop_sequence": None,
           "usage": {"input_tokens": 1, "output_tokens": 1}}
EVENTS = [
    {"type": "message_start", "message": MESSAGE},
    {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
    {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "hello"}},
    {"type": "content_block_stop", "index": 0},
    {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None},
     "usage": {"output_tokens": 2}},
    {"type": "message_stop"},
]


class WireTest(unittest.TestCase):
    def ask(self, events, drop=False, tools=(), messages=({"role": "user", "content": "x"},)):
        self.requests = requests = []

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_POST(self):
                requests.append(json.loads(self.rfile.read(int(self.headers["content-length"]))))
                body = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode()
                self.send_response(200)
                self.send_header("content-type", "text/event-stream")
                # Promising more than is sent makes closing look like a dropped line.
                self.send_header("content-length", str(len(body) + (100 if drop else 0)))
                self.send_header("connection", "close")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        client = anthropic.Anthropic(
            api_key="dummy", base_url=f"http://127.0.0.1:{server.server_port}", max_retries=0
        )
        self.heard = []
        return Claude(client).reply("s", list(messages), list(tools), self.heard.append)

    def test_stream(self):
        reply = self.ask(EVENTS)
        self.assertEqual((self.heard, reply.stop_reason, reply.content[0].text), (["hello"], "end_turn", "hello"))

    def test_tool_call_and_result(self):
        block = {"type": "tool_use", "id": "t1", "name": "read", "input": {}}
        events = [
            EVENTS[0],
            {"type": "content_block_start", "index": 0, "content_block": block},
            {"type": "content_block_delta", "index": 0,
             "delta": {"type": "input_json_delta", "partial_json": '{"path": "a.txt"}'}},
            {"type": "content_block_stop", "index": 0},
            {"type": "message_delta", "delta": {"stop_reason": "tool_use", "stop_sequence": None},
             "usage": {"output_tokens": 2}},
            {"type": "message_stop"},
        ]
        reply = self.ask(events, tools=DEFINITIONS)
        self.assertEqual(reply.tool_calls, [ToolCall("t1", "read", {"path": "a.txt"})])
        self.assertEqual([t["name"] for t in self.requests[0]["tools"]], ["read", "search", "write", "edit", "shell"])

        self.ask(EVENTS, tools=DEFINITIONS, messages=[
            {"role": "user", "content": "x"},
            {"role": "assistant", "content": reply.content},
            {"role": "tool", "content": [ToolResult("t1", "read", "data")]},
        ])
        sent = self.requests[0]["messages"]
        self.assertEqual(sent[1]["content"][0]["id"], "t1")
        self.assertEqual(sent[2]["content"][0]["tool_use_id"], "t1")

    def test_dropped_connection(self):
        with self.assertRaises(LLMError):
            self.ask(EVENTS[:3], drop=True)

    def test_stream_that_just_ends(self):
        with self.assertRaises(LLMError):
            self.ask(EVENTS[:3])


if __name__ == "__main__":
    unittest.main()
