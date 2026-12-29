"""Exercise the packaged HTTP and WebSocket stack without touching user data."""
import gc
import json
import os
import socket
import tempfile
import threading
import time
from urllib.request import build_opener, ProxyHandler, HTTPCookieProcessor, Request

import uvicorn
from websockets.sync.client import connect


def check(bind_port, probe=None):
    with tempfile.TemporaryDirectory() as directory:
        os.environ["LAN_CHAT_DATA_DIR"] = directory
        from lan_chat.server import create_app
        from lan_chat import storage
        if str(storage.DATA_DIR) != directory:
            raise RuntimeError("Test data directory not isolated")
        with socket.socket() as busy:
            busy.bind(("127.0.0.1", 0))
            busy.listen()
            port = busy.getsockname()[1]
            try:
                unexpected = bind_port(port, False, "127.0.0.1")
            except OSError:
                pass
            else:
                unexpected.close()
                raise AssertionError("Fixed port silently changed")
            with bind_port(port, True, "127.0.0.1") as listener:
                actual = listener.getsockname()[1]
                assert actual != port
                host = f"127.0.0.1:{actual}"
                server = uvicorn.Server(uvicorn.Config(create_app(), port=actual, log_config=None, proxy_headers=False))
                thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
                thread.start()
                try:
                    deadline = time.monotonic() + 15
                    while not server.started:
                        if not thread.is_alive() or time.monotonic() > deadline:
                            raise RuntimeError("Server startup failed")
                        time.sleep(.05)
                    (probe or exercise)(host)
                finally:
                    server.should_exit = True
                    thread.join(10)
                    gc.collect()


def exercise(host):
    client = build_opener(ProxyHandler({}), HTTPCookieProcessor())
    def fetch(path, data=None):
        request = Request("http://" + host + path, data, {"Content-Type": "application/json"})
        with client.open(request, timeout=5) as response:
            return response.read(), response.headers

    assert b"app.js" in fetch("/")[0]
    assert b"admin.js" in fetch("/admin")[0]
    assert json.loads(fetch("/api/me")[0]) is None
    body, headers = fetch("/api/me", b'{"nickname":"probe"}')
    assert json.loads(body)["name"] == "probe"
    assert json.loads(fetch("/api/me")[0])["name"] == "probe"
    assert json.loads(fetch("/api/history")[0]) == []
    assert json.loads(fetch("/api/online")[0]) == []
    cookie = headers["Set-Cookie"].split(";")[0]
    with connect("ws://" + host + "/ws", additional_headers={"Cookie": cookie}, proxy=None, open_timeout=5) as ws:
        assert json.loads(ws.recv(5))["type"] == "presence"
        ws.send('{"type":"message","text":"ping"}')
        assert json.loads(ws.recv(5))["message"]["text"] == "ping"
        assert json.loads(fetch("/api/history")[0])[0]["text"] == "ping"
