#!/usr/bin/env python3
"""Ready-to-use WrtDesk integration example for VPN Shop Bots (Remnashop / Bedolaga / Custom).

Zero external dependencies (Python 3.10+ stdlib).
Shows:
  1. Building a live "My Router (OpenWrt)" inline button for customers
  2. Syncing subscription expiry & renewal link into WrtDesk
  3. Binding customer Telegram ID & sending notifications
  4. Receiving and verifying HMAC-SHA256 outbound webhooks from WrtDesk

Usage (live E2E selftest against any WrtDesk instance):
    WRTDESK_API_URL=http://127.0.0.1:21090 \
    WRTDESK_INTEGRATION_TOKEN=... \
    WRTDESK_WEBHOOK_SECRET=... \
    python3 examples/shop_bot_integration.py --selftest --router-id demo-router
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


def verify_wrtdesk_signature(secret: str, timestamp: str, raw_body: bytes, signature: str) -> bool:
    """Verify X-WrtDesk-Signature (HMAC-SHA256 over '<timestamp>.<raw_body>')."""
    if not secret or not timestamp or not signature:
        return False
    expected = "sha256=" + hmac.new(
        secret.encode("utf-8"),
        f"{timestamp}.".encode("utf-8") + raw_body,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature.strip())


class WrtDeskShopClient:
    """Minimal zero-dependency REST client for integrating a VPN shop bot with WrtDesk."""

    def __init__(self, base_url: str, token: str, timeout: float = 10.0):
        self.base_url = base_url.rstrip("/")
        self.token = token.strip()
        self.timeout = timeout

    def _req(self, method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/json",
            "User-Agent": "WrtDesk-Shop-Integration/1.2",
        }
        if data is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else {}

    def health(self) -> dict[str, Any]:
        return self._req("GET", "/api/v1/health")

    def get_router_status(self, router_id: str) -> dict[str, Any]:
        return self._req("GET", f"/api/v1/routers/{router_id}/status")

    def sync_subscription(
        self,
        router_id: str,
        *,
        client_name: str,
        expire_ts: int,
        billing_url: str,
        upload_bytes: int = 0,
        download_bytes: int = 0,
        total_bytes: int = 0,
        enabled: bool = True,
    ) -> dict[str, Any]:
        return self._req(
            "POST",
            "/api/v1/subscriptions/sync",
            {
                "router_id": router_id,
                "client_name": client_name,
                "expire_ts": int(expire_ts),
                "upload_bytes": int(upload_bytes),
                "download_bytes": int(download_bytes),
                "total_bytes": int(total_bytes),
                "enabled": bool(enabled),
                "billing_url": billing_url,
            },
        )

    def create_bind_link(self, router_id: str, sub_ref: str = "", client_name: str = "") -> str:
        body: dict[str, Any] = {"router_id": router_id}
        if sub_ref:
            body["sub_ref"] = sub_ref
        if client_name:
            body["client_name"] = client_name
        res = self._req("POST", "/api/v1/bind-link", body)
        return str(res.get("bind_url") or "")

    def bind_owner(self, router_id: str, telegram_id: int, username: str = "") -> dict[str, Any]:
        return self._req(
            "POST",
            "/api/v1/owners/bind",
            {"router_id": router_id, "telegram_id": int(telegram_id), "username": username or str(telegram_id)},
        )

    def unbind_owner(self, telegram_id: int, router_id: str | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {"telegram_id": int(telegram_id)}
        if router_id:
            body["router_id"] = router_id
        return self._req("POST", "/api/v1/owners/unbind", body)

    def build_router_tab_button(
        self,
        router_id: str,
        *,
        client_name: str,
        expire_ts: int,
        shop_renew_url: str,
        sub_ref: str = "",
    ) -> dict[str, str]:
        """Return a ready Telegram InlineKeyboardButton dict for the shop's 'My Router' tab."""
        self.sync_subscription(
            router_id,
            client_name=client_name,
            expire_ts=expire_ts,
            billing_url=shop_renew_url,
        )
        st = self.get_router_status(router_id).get("router", {})
        online = bool(st.get("online"))
        bind_url = self.create_bind_link(router_id, sub_ref=sub_ref, client_name=client_name)
        return {
            "text": f"{'🟢' if online else '🔴'} Управление моим роутером ({st.get('name') or router_id})",
            "url": bind_url,
        }


def start_webhook_receiver(host: str, port: int, secret: str) -> tuple[ThreadingHTTPServer, list[dict[str, Any]]]:
    """Start a lightweight HTTP server that verifies incoming WrtDesk HMAC-SHA256 webhooks."""
    events: list[dict[str, Any]] = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def do_POST(self) -> None:
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n)
            ev = self.headers.get("X-WrtDesk-Event", "")
            ts = self.headers.get("X-WrtDesk-Timestamp", "")
            sig = self.headers.get("X-WrtDesk-Signature", "")
            sig_ok = verify_wrtdesk_signature(secret, ts, raw, sig) if secret else True
            if not sig_ok:
                self.send_response(401)
                self.end_headers()
                self.wfile.write(b'{"ok":false,"error":"bad signature"}')
                return
            payload = json.loads(raw.decode("utf-8")) if raw else {}
            events.append({"event": ev, "timestamp": ts, "verified": sig_ok, "payload": payload})
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"ok":true}')

    srv = ThreadingHTTPServer((host, port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, events


def run_selftest(base_url: str, token: str, webhook_secret: str, router_id: str, webhook_port: int) -> int:
    srv, events = start_webhook_receiver("127.0.0.1", webhook_port, webhook_secret)
    try:
        cli = WrtDeskShopClient(base_url, token)
        print("[1/5] Health:", cli.health())

        btn = cli.build_router_tab_button(
            router_id,
            client_name="Test Buyer",
            expire_ts=int(time.time()) + 86400 * 30,
            shop_renew_url=f"https://t.me/demo_shop_bot?start=renew_{router_id}",
            sub_ref="demo-sub-001",
        )
        print("[2/5] Shop 'My Router' button:", json.dumps(btn, ensure_ascii=False))
        assert btn["url"].startswith("https://t.me/") or "start=bind_" in btn["url"]

        b_res = cli.bind_owner(router_id, 990001, "demo_buyer")
        print("[3/5] Bind owner:", b_res)
        assert b_res.get("ok") is True

        # Wait up to 3s for async outbound webhook 'owner.bound'
        for _ in range(30):
            if any(e["event"] == "owner.bound" for e in events):
                break
            time.sleep(0.1)
        print("[4/5] Verified HMAC webhooks received:", len(events), [e["event"] for e in events])
        assert any(e["event"] == "owner.bound" and e["verified"] for e in events), "Expected verified owner.bound webhook"

        u_res = cli.unbind_owner(990001, router_id)
        print("[5/5] Unbind cleanup:", u_res)
        assert u_res.get("ok") is True
        print("SELFTEST_PASS")
        return 0
    finally:
        srv.shutdown()
        srv.server_close()


def main() -> int:
    ap = argparse.ArgumentParser(description="WrtDesk Shop-Bot Integration Example & E2E Selftest")
    ap.add_argument("--selftest", action="store_true", help="Run full E2E integration selftest")
    ap.add_argument("--url", default=os.environ.get("WRTDESK_API_URL", "http://127.0.0.1:21090"))
    ap.add_argument("--token", default=os.environ.get("WRTDESK_INTEGRATION_TOKEN", ""))
    ap.add_argument("--webhook-secret", default=os.environ.get("WRTDESK_WEBHOOK_SECRET", ""))
    ap.add_argument("--webhook-port", type=int, default=18999)
    ap.add_argument("--router-id", default="demo-router")
    args = ap.parse_args()
    if args.selftest:
        return run_selftest(args.url, args.token, args.webhook_secret, args.router_id, args.webhook_port)
    print("Pass --selftest to run a live E2E check against WrtDesk.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
