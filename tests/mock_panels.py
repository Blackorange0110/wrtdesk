"""Runnable mock HTTP stand emulating OWRT Hub /api/bot/*, 3x-ui, Remnawave and Subscription-Userinfo."""
from __future__ import annotations

import argparse
import json
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


def make_handler(
    *,
    hub_token: str = "test-hub-token",
    remna_token: str = "test-remna-token",
    xui_user: str = "admin",
    xui_pass: str = "secret",
) -> type[BaseHTTPRequestHandler]:
    now = int(time.time())
    exp_soon = now + 2 * 86400 + 3600   # ~2 дня (попадёт в /expiring)
    exp_far = now + 45 * 86400          # 45 дней
    state: dict[str, Any] = {
        "actions_called": [],
        "xui_cookie": "3x-ui=mock-session-123",
    }

    class MockStandHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _send_json(self, status: int, data: Any, headers: dict[str, str] | None = None) -> None:
            raw = json.dumps(data).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(raw)

        def do_HEAD(self) -> None:
            if self.path.startswith("/sub/head-blocked"):
                self.send_response(405)
                self.end_headers()
                return
            if self.path.startswith("/sub/"):
                self.send_response(200)
                self.send_header(
                    "Subscription-Userinfo",
                    f"upload=1073741824; download=2147483648; total=107374182400; expire={exp_soon}",
                )
                self.end_headers()
                return
            self.send_response(200)
            self.end_headers()

        def do_GET(self) -> None:
            # 1. Subscription-Userinfo GET fallback
            if self.path.startswith("/sub/head-blocked"):
                self.send_response(206)
                self.send_header(
                    "Subscription-Userinfo",
                    f"upload=536870912; download=536870912; total=0; expire={exp_far}",
                )
                self.end_headers()
                self.wfile.write(b"v")
                return

            # 2. OWRT Hub /api/bot/fleet
            if self.path == "/api/bot/fleet":
                if self.headers.get("Authorization") != f"Bearer {hub_token}":
                    self._send_json(401, {"ok": False, "error": "unauthorized"})
                    return
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "routers": [
                            {
                                "id": "rb03-pilot",
                                "name": "RB03 Pilot",
                                "ssh_host": "127.0.0.1",
                                "ssh_entry_port": 19101,
                                "last_seen": int(time.time()) - 15,
                                "online": True,
                                "model": "Xiaomi AX3200 (RB03)",
                                "release": "25.12.6",
                                "uptime": 86400 * 3 + 3600,
                                "temp": "48°C",
                                "podkop": {"singbox_up": True, "direct_bug": False},
                                "tailscale": {"running": True},
                                "health": {"overlay_pct": 18, "ecc_failures": 0},
                            },
                            {
                                "id": "cudy-tr3000",
                                "name": "Cudy TR3000",
                                "ssh_host": "127.0.0.1",
                                "ssh_entry_port": 19102,
                                "last_seen": int(time.time()) - 1800,
                                "online": False,
                                "model": "Cudy TR3000",
                                "release": "24.10.0",
                                "uptime": 0,
                                "temp": "—",
                                "podkop": {"singbox_up": False},
                                "tailscale": {},
                                "health": {"overlay_pct": 22},
                            },
                        ],
                    },
                )
                return

            # 3. 3x-ui v3 endpoints
            unq_path = urllib.parse.unquote(self.path)
            if unq_path.startswith("/panel/api/clients/"):
                if state["xui_cookie"] not in (self.headers.get("Cookie") or ""):
                    self._send_json(401, {"success": False, "msg": "unauthorized"})
                    return
                if unq_path.endswith("/alice@example.com"):
                    self._send_json(
                        200,
                        {
                            "success": True,
                            "obj": {
                                "email": "alice@example.com",
                                "up": 1024 ** 3,
                                "down": 3 * (1024 ** 3),
                                "total": 50 * (1024 ** 3),
                                "expiryTime": exp_soon * 1000,
                                "enable": True,
                            },
                        },
                    )
                    return
                if "/get/subId/sub123" in self.path:
                    self._send_json(
                        200,
                        {
                            "success": True,
                            "obj": {
                                "email": "bob@example.com",
                                "up": 0,
                                "down": 2 * (1024 ** 3),
                                "total": 0,
                                "expiryTime": exp_far * 1000,
                                "enable": True,
                            },
                        },
                    )
                    return
                self._send_json(200, {"success": True, "obj": None})
                return

            # 4. 3x-ui legacy v2 inbounds
            if self.path == "/panel/api/inbounds/list":
                if state["xui_cookie"] not in (self.headers.get("Cookie") or ""):
                    self._send_json(401, {"success": False})
                    return
                self._send_json(
                    200,
                    {
                        "success": True,
                        "obj": [
                            {
                                "id": 1,
                                "clientStats": [
                                    {
                                        "email": "legacy-user",
                                        "up": 100,
                                        "down": 200,
                                        "total": 0,
                                        "expiryTime": exp_far * 1000,
                                        "enable": True,
                                    }
                                ],
                            }
                        ],
                    },
                )
                return

            # 5. Remnawave v3 REST API
            if self.path.startswith("/api/users"):
                if self.headers.get("Authorization") != f"Bearer {remna_token}":
                    self._send_json(401, {"message": "Unauthorized"})
                    return
                if self.path.startswith("/api/users?"):
                    self._send_json(200, {"response": {"users": []}})
                    return
                if self.path.endswith("/by-username/ivan_rw") or self.path.endswith("/by-short-uuid/rwshort1"):
                    iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(exp_soon))
                    self._send_json(
                        200,
                        {
                            "response": {
                                "username": "ivan_rw",
                                "status": "ACTIVE",
                                "usedTrafficBytes": 4 * (1024 ** 3),
                                "trafficLimitBytes": 100 * (1024 ** 3),
                                "expireAt": iso,
                                "subLastUserAgent": "sing-box/1.11",
                            }
                        },
                    )
                    return
                self._send_json(404, {"message": "Not found"})
                return

            self._send_json(404, {"error": "not found"})

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length).decode("utf-8", errors="replace") if length else ""

            if self.path == "/login":
                form = urllib.parse.parse_qs(body)
                u = (form.get("username") or [""])[0]
                p = (form.get("password") or [""])[0]
                if u == xui_user and p == xui_pass:
                    self._send_json(200, {"success": True}, headers={"Set-Cookie": f"{state['xui_cookie']}; Path=/"})
                else:
                    self._send_json(200, {"success": False})
                return

            if self.path.startswith("/api/bot/routers/") and self.path.endswith("/action"):
                if self.headers.get("Authorization") != f"Bearer {hub_token}":
                    self._send_json(401, {"ok": False, "error": "unauthorized"})
                    return
                rid = self.path.split("/")[4]
                req = json.loads(body or "{}")
                act = req.get("action")
                state["actions_called"].append((rid, act))
                if act == "diag":
                    out = "SB={\"running\":true}\nTS=100.64.0.36/32\nWHITS=2\nSERR=\nEP0=200/0.21s\nEP1=200/0.35s\nEP2=200/0.40s"
                    self._send_json(200, {"ok": True, "output": out})
                elif act == "wifi_info":
                    self._send_json(200, {"ok": True, "output": "S0=HomeWiFi\nS1=HomeWiFi_5G"})
                else:
                    self._send_json(200, {"ok": True, "output": f"mock {act} done on {rid}"})
                return

            self._send_json(404, {"ok": False, "error": "not found"})

    MockStandHandler.stand_state = state  # type: ignore[attr-defined]
    return MockStandHandler


def start_mock_stand(host: str = "127.0.0.1", port: int = 0) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer((host, port), make_handler())
    return srv


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Run WrtDesk mock panels stand (Hub API + 3x-ui + Remnawave + Sub)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=18080)
    args = ap.parse_args()
    server = start_mock_stand(args.host, args.port)
    print(f"Mock stand listening on http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
