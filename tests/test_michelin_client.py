"""MichelinClient 對一個假的 /mcp 伺服器（本機 http.server），不打 ouyang.app。"""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from eew_linebot.michelin.client import McpError, MichelinClient


class FakeMcp(BaseHTTPRequestHandler):
    requests: list = []
    status = 200
    reply: dict = {}

    def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).requests.append((dict(self.headers), body))
        data = json.dumps(type(self).reply).encode()
        self.send_response(type(self).status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


@pytest.fixture
def server():
    FakeMcp.requests = []
    FakeMcp.status = 200
    FakeMcp.reply = {"jsonrpc": "2.0", "id": 1, "result": {"content": [{"type": "text", "text": "{}"}], "isError": False}}
    httpd = HTTPServer(("127.0.0.1", 0), FakeMcp)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_port}/mcp"
    httpd.shutdown()


def test_calls_the_tool_with_the_key(server):
    client = MichelinClient("oym_secret", url=server)
    result = client.availability({"party": 2, "limit": 1})
    assert result.text == "{}" and not result.is_error
    headers, body = FakeMcp.requests[0]
    assert headers["Authorization"] == "Bearer oym_secret"
    assert headers["Content-Type"] == "application/json"
    assert body["method"] == "tools/call"
    assert body["params"] == {"name": "michelin_availability", "arguments": {"party": 2, "limit": 1}}


def test_same_question_uses_the_cache(server):
    client = MichelinClient("k", url=server)
    client.availability({"party": 2, "limit": 1})
    client.availability({"limit": 1, "party": 2})
    assert len(FakeMcp.requests) == 1
    client.availability({"party": 4, "limit": 1})
    assert len(FakeMcp.requests) == 2


def test_tool_errors_come_back_as_text(server):
    FakeMcp.reply["result"] = {"content": [{"type": "text", "text": "查太多次了：每分鐘最多 30 次"}], "isError": True}
    client = MichelinClient("k", url=server)
    result = client.availability({"party": 2, "limit": 1})
    assert result.is_error and result.text.startswith("查太多次")
    # 被擋的不記住，下次再問會重查
    client.availability({"party": 2, "limit": 1})
    assert len(FakeMcp.requests) == 2


def test_bad_key(server):
    FakeMcp.status = 401
    FakeMcp.reply = {"error": "invalid_token"}
    with pytest.raises(McpError, match="金鑰"):
        MichelinClient("wrong", url=server).availability({"party": 2, "limit": 1})


def test_json_rpc_error(server):
    FakeMcp.reply = {"jsonrpc": "2.0", "id": 1, "error": {"code": -32602, "message": "Unknown tool"}}
    with pytest.raises(McpError, match="Unknown tool"):
        MichelinClient("k", url=server).availability({"party": 2, "limit": 1})


def test_unreachable():
    with pytest.raises(McpError, match="連不上"):
        MichelinClient("k", url="http://127.0.0.1:9/mcp", timeout=2).availability({"party": 2, "limit": 1})
