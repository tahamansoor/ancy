"""Runs the real Gemini SDK against a local server standing in for Google."""

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from google import genai
from google.genai import types

from ancy.chat import Chat
from ancy.gemini import Gemini
from ancy.llm import LLMError


def chunk(text=None, finish=None, **part):
    candidate = {"content": {"role": "model", "parts": [{"text": text, **part}] if text else []}}
    if finish:
        candidate["finishReason"] = finish
    return {"candidates": [candidate]}


class GeminiTest(unittest.TestCase):
    def serve(self, *chunks, status=200):
        self.requests = requests = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                requests.append(json.loads(self.rfile.read(int(self.headers["content-length"]))))
                self.send_response(status)
                self.send_header("content-type", "text/event-stream" if status == 200 else "application/json")
                self.end_headers()
                if status == 200:
                    body = "".join(f"data: {json.dumps(c)}\r\n\r\n" for c in chunks)
                else:
                    body = json.dumps({"error": {"code": status, "message": "nope", "status": "X"}})
                self.wfile.write(body.encode())

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_port}"
        return Gemini(genai.Client(api_key="dummy", http_options=types.HttpOptions(base_url=url)))

    def test_streaming_and_history(self):
        chat = Chat(self.serve(
            chunk("pondering", thought=True), chunk("hel"), chunk("lo", "STOP", thoughtSignature="c2ln")
        ))
        heard = []
        self.assertEqual(chat.ask("one", heard.append).stop_reason, "end_turn")
        chat.ask("two", heard.append)
        self.assertEqual(heard[:2], ["hel", "lo"])
        sent = self.requests[1]["contents"]
        self.assertEqual([m["role"] for m in sent], ["user", "model", "user"])
        self.assertEqual(sent[1]["parts"][2]["thoughtSignature"], "c2ln")

    def test_stop_reasons(self):
        for reply, expected in (
            (chunk("a", "MAX_TOKENS"), "max_tokens"),
            (chunk(None, "SAFETY"), "refusal"),
            ({"promptFeedback": {"blockReason": "SAFETY"}}, "refusal"),
        ):
            with self.subTest(expected):
                self.assertEqual(self.serve(reply).reply("s", [{"role": "user", "content": "x"}], lambda _: None).stop_reason, expected)

    def test_failures(self):
        for provider, text in (
            (self.serve(status=429), "limit"),
            (self.serve(status=404), "404"),
            (self.serve(chunk("half")), "cut off"),
            (self.serve(chunk("half", "OTHER")), "OTHER"),
        ):
            with self.subTest(text), self.assertRaisesRegex(LLMError, text):
                provider.reply("s", [{"role": "user", "content": "x"}], lambda _: None)


if __name__ == "__main__":
    unittest.main()
