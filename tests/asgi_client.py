"""Minimal ASGI-klient för API-tester utan httpx/TestClient-beroende (#785).

CI installerar bara smartbox/requirements.txt + pytest; starlette.TestClient
kräver httpx, som inte ska dras in i produktionsbilden för testernas skull.
Den här klienten anropar ASGI-appen direkt och räcker för JSON-API-tester.
"""
import asyncio
import json as json_mod
from urllib.parse import urlsplit


class Response:
    def __init__(self, status, headers, body):
        self.status_code = status
        self.headers = headers
        self.content = body
        self.text = body.decode("utf-8", "replace")
        self.cookies = {}
        for name, value in headers:
            if name.lower() == "set-cookie":
                pair = value.split(";", 1)[0]
                if "=" in pair:
                    k, v = pair.split("=", 1)
                    self.cookies[k.strip()] = v.strip()

    def json(self):
        return json_mod.loads(self.text)


class ASGIClient:
    def __init__(self, app):
        self.app = app

    def request(self, method, path, headers=None, json=None, data=None):
        parts = urlsplit(path)
        if data is not None:
            from urllib.parse import urlencode
            body = urlencode(data).encode()
            ctype = b"application/x-www-form-urlencoded"
        else:
            body = b"" if json is None else json_mod.dumps(json).encode()
            ctype = b"application/json"
        hdrs = [(b"host", b"testserver")]
        if body:
            hdrs.append((b"content-type", ctype))
            hdrs.append((b"content-length", str(len(body)).encode()))
        for k, v in (headers or {}).items():
            hdrs.append((k.lower().encode(), str(v).encode()))
        scope = {
            "type": "http", "http_version": "1.1", "method": method.upper(),
            "scheme": "http", "path": parts.path, "raw_path": parts.path.encode(),
            "query_string": parts.query.encode(), "root_path": "",
            "headers": hdrs, "client": ("testclient", 50000),
            "server": ("testserver", 80),
        }
        sent = {"done": False}

        async def receive():
            if not sent["done"]:
                sent["done"] = True
                return {"type": "http.request", "body": body, "more_body": False}
            return {"type": "http.disconnect"}

        messages = []

        async def send(message):
            messages.append(message)

        asyncio.run(self.app(scope, receive, send))
        status = 500
        resp_headers = []
        resp_body = b""
        for m in messages:
            if m["type"] == "http.response.start":
                status = m["status"]
                resp_headers = [(k.decode(), v.decode()) for k, v in m.get("headers", [])]
            elif m["type"] == "http.response.body":
                resp_body += m.get("body", b"")
        return Response(status, resp_headers, resp_body)

    def get(self, path, headers=None):
        return self.request("GET", path, headers=headers)

    def post(self, path, headers=None, json=None, data=None):
        return self.request("POST", path, headers=headers, json=json, data=data)

    def delete(self, path, headers=None):
        return self.request("DELETE", path, headers=headers)
