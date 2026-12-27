"""Unit and integration tests for WrtDesk."""
from __future__ import annotations

import json
import sqlite3
import tempfile
import threading
import time
import unittest
from datetime import date
from pathlib import Path
from typing import Any

from tests.mock_panels import start_mock_stand
from wrtdesk.bot import WrtDeskBot
from wrtdesk.config import AppConfig, DEFAULT_MESSAGES, parse_tz
from wrtdesk.license import generate_keypair, issue_license, verify_license
from wrtdesk.storage import Storage, hash_token


class FakeTelegram:
    def __init__(self, bot_id: int = 8954804954, username: str = "owrt_support_test_bot"):
        self.bot_id = bot_id
        self.bot_username = username
        self.sent: list[dict[str, Any]] = []
        self.callbacks: list[dict[str, Any]] = []
        self.topics: dict[str, int] = {}
        self._next_tid = 100

    def get_me(self) -> dict[str, Any]:
        return {"ok": True, "result": {"id": self.bot_id, "username": self.bot_username}}

    def call(self, method: str, payload: dict[str, Any] | None = None, **_: Any) -> dict[str, Any]:
        return {"ok": True, "method": method, "payload": payload}

    def send_msg(self, chat_id: int, text: str, *, reply_markup: Any = None, thread_id: int | None = None) -> dict[str, Any]:
        self.sent.append({"chat_id": chat_id, "text": text, "reply_markup": reply_markup, "thread_id": thread_id})
        return {"ok": True}

    def edit_msg(self, chat_id: int, message_id: int | None, text: str, *, reply_markup: Any = None, thread_id: int | None = None) -> dict[str, Any]:
        self.sent.append({"chat_id": chat_id, "message_id": message_id, "text": text, "reply_markup": reply_markup, "thread_id": thread_id, "edited": True})
        return {"ok": True}

    def answer_cb(self, cb_id: str, text: str = "", *, alert: bool = False) -> dict[str, Any]:
        self.callbacks.append({"cb_id": cb_id, "text": text, "alert": alert})
        return {"ok": True}

    def create_forum_topic(self, chat_id: int, name: str) -> int:
        self._next_tid += 1
        self.topics[name] = self._next_tid
        return self._next_tid


class WrtDeskTestSuite(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.srv = start_mock_stand("127.0.0.1", 0)
        cls.port = cls.srv.server_address[1]
        cls.base_url = f"http://127.0.0.1:{cls.port}"
        cls.thread = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.srv.shutdown()
        cls.srv.server_close()

    def test_license_ed25519_and_perpetual_fallback(self) -> None:
        priv, pub = generate_keypair()
        key = issue_license(
            priv,
            tier="pro",
            customer="Acme Net",
            bot_id=8954804954,
            updates_until="2026-06-01",
        )
        ok_st = verify_license(key, expected_bot_id=8954804954, public_key_b64=pub, today=date(2026, 5, 1))
        self.assertTrue(ok_st.valid)
        self.assertEqual(ok_st.tier, "pro")
        self.assertEqual(ok_st.max_routers, 100)
        self.assertFalse(ok_st.updates_expired)
        self.assertTrue(ok_st.has_feature("remnawave"))

        # Perpetual fallback after updates_until
        exp_st = verify_license(key, expected_bot_id=8954804954, public_key_b64=pub, today=date(2026, 12, 27))
        self.assertTrue(exp_st.valid)
        self.assertTrue(exp_st.updates_expired)
        self.assertEqual(exp_st.tier, "pro")

        # Wrong bot_id -> fallback to demo
        wrong_bot = verify_license(key, expected_bot_id=111111, public_key_b64=pub)
        self.assertFalse(wrong_bot.valid)
        self.assertEqual(wrong_bot.tier, "demo")
        self.assertEqual(wrong_bot.max_routers, 5)

        # Tampered payload -> rejected
        tampered = key[:-3] + "AAA"
        self.assertFalse(verify_license(tampered, public_key_b64=pub).valid)

    def test_storage_bind_token_hashed_and_single_use(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            st = Storage(Path(td) / "bot.db")
            st.create_bind_token("secret_tok_123", "rb03-pilot")
            # Raw token must NOT exist in DB
            con = sqlite3.connect(str(Path(td) / "bot.db"))
            try:
                row = con.execute("SELECT token_hash FROM bind_tokens").fetchone()
            finally:
                con.close()
            self.assertEqual(row[0], hash_token("secret_tok_123"))
            self.assertNotEqual(row[0], "secret_tok_123")

            status, rid = st.consume_bind_token("secret_tok_123", ttl_sec=86400)
            self.assertEqual((status, rid), ("ok", "rb03-pilot"))
            status2, _ = st.consume_bind_token("secret_tok_123", ttl_sec=86400)
            self.assertEqual(status2, "used")

    def test_end_to_end_bot_hub_api_yaml_and_all_sub_providers(self) -> None:
        priv, pub = generate_keypair()
        lic_key = issue_license(priv, tier="pro", customer="TestLab", bot_id=8954804954, updates_until="2027-12-31")

        with tempfile.TemporaryDirectory() as td:
            tdir = Path(td)
            # Create standalone routers.yaml + mock hub.db
            routers_yaml = tdir / "routers.yaml"
            routers_yaml.write_text(
                f"""
routers:
  - id: "yaml-office-1"
    name: "Office Router"
    host: "100.64.0.99"
    port: 22
    sub_provider: "http_header"
    sub_ref: "{self.base_url}/sub/head-blocked"
    client_name: "Office"
""",
                encoding="utf-8",
            )

            hub_db = tdir / "hub.db"
            con = sqlite3.connect(str(hub_db))
            try:
                con.execute(
                    "CREATE TABLE routers (id TEXT PRIMARY KEY, name TEXT, custom_name TEXT, ssh_host TEXT, ssh_entry_port INTEGER, last_seen INTEGER, deleted_at INTEGER, status_json TEXT)"
                )
                con.execute(
                    "INSERT INTO routers VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    ("hubdb-node-1", "HubDB Node", "", "127.0.0.1", 19200, int(time.time()), 0, json.dumps({"model": "MT3000", "podkop": {"singbox_up": True}})),
                )
                con.commit()
            finally:
                con.close()

            cfg = AppConfig(
                raw={
                    "brand": {"name": "WrtDesk", "support_handle": "@help", "billing_url": "https://t.me/pay_test"},
                    "telegram": {"admin_ids": [777], "admin_group_id": -100999, "bind_ttl_days": 7, "broadcast_delay_ms": 0},
                    "inventory": {
                        "mode": "composite",
                        "hub_api": {"enabled": True, "base_url": self.base_url},
                        "hub_db": {"enabled": True, "path": str(hub_db)},
                        "yaml": {"enabled": True, "path": str(routers_yaml)},
                    },
                    "ssh": {"use_hub_api_actions": True},
                    "subscriptions": {
                        "default_provider": "http_header",
                        "http_header": {"enabled": True, "url_template": f"{self.base_url}/sub/{{sub_ref}}"},
                        "panel_3xui": {"enabled": True, "base_url": self.base_url, "api_variant": "v3"},
                        "remnawave": {"enabled": True, "base_url": self.base_url},
                    },
                    "servers": [{"label": "MockNode", "url": f"{self.base_url}/health"}],
                },
                env={
                    "BOT_TOKEN": "fake",
                    "LICENSE_KEY": lic_key,
                    "WRTDESK_LICENSE_PUBKEY": pub,
                    "OWRT_HUB_API_TOKEN": "test-hub-token",
                    "PANEL_3XUI_USERNAME": "admin",
                    "PANEL_3XUI_PASSWORD": "secret",
                    "REMNAWAVE_API_TOKEN": "test-remna-token",
                },
                messages=dict(DEFAULT_MESSAGES),
                data_dir=tdir / "data",
                config_path=tdir / "config.yaml",
                tz=parse_tz("UTC+3"),
            )

            import os
            old_pub = os.environ.get("WRTDESK_LICENSE_PUBKEY")
            os.environ["WRTDESK_LICENSE_PUBKEY"] = pub
            try:
                tg = FakeTelegram()
                bot = WrtDeskBot(cfg, tg_client=tg)
                bot.init_identity()

                # 1. Composite inventory sees hub_api + hub_db + yaml
                routers = bot.inventory.list_routers()
                self.assertIn("rb03-pilot", routers)
                self.assertIn("cudy-tr3000", routers)
                self.assertIn("hubdb-node-1", routers)
                self.assertIn("yaml-office-1", routers)

                # 2. Subscriptions: http_header (HEAD + GET Range fallback), 3x-ui (email + subId), Remnawave
                s_head = bot.subs.fetch("demo1", provider="http_header", client_name="Demo")
                self.assertTrue(s_head.ok)
                self.assertGreater(s_head.expire_ts, 0)

                s_get_fb = bot.subs.fetch(f"{self.base_url}/sub/head-blocked", provider="http_header", client_name="Fallback")
                self.assertTrue(s_get_fb.ok)
                self.assertEqual(s_get_fb.total_bytes, 0)

                s_3xui = bot.subs.fetch("alice@example.com", provider="3xui")
                self.assertTrue(s_3xui.ok)
                self.assertEqual(s_3xui.client_name, "alice@example.com")

                s_3xui_sub = bot.subs.fetch("subId:sub123", provider="3xui")
                self.assertTrue(s_3xui_sub.ok)

                s_rw = bot.subs.fetch("ivan_rw", provider="remnawave")
                self.assertTrue(s_rw.ok)
                self.assertEqual(s_rw.last_sub_request, "sing-box/1.11")

                # 3. Admin /bind -> Client /start bind_... -> Client /check (via Hub API) -> Admin /broadcast
                bot.handle_message({"chat": {"id": 777, "type": "private"}, "from": {"id": 777, "username": "adm"}, "text": "/bind rb03-pilot"})
                bind_msg = tg.sent[-1]["text"]
                self.assertIn("https://t.me/owrt_support_test_bot?start=bind_", bind_msg)
                tok = bind_msg.split("start=bind_")[1].split("<")[0]

                bot.handle_message({"chat": {"id": 5001, "type": "private"}, "from": {"id": 5001, "username": "client1"}, "text": f"/start bind_{tok}"})
                self.assertEqual(bot.storage.get_user_routers(5001), ["rb03-pilot"])

                # Bind 3x-ui sub via /setsub and verify /expiring
                bot.handle_message({"chat": {"id": 777, "type": "private"}, "from": {"id": 777}, "text": "/setsub rb03-pilot 3xui alice@example.com Алиса"})
                rep = bot.check_expiring_subs(notify_clients=False)
                self.assertIn("rb03-pilot", rep)
                self.assertIn("Алиса", rep)

                # Client check via Hub API action proxy
                bot.handle_callback({"id": "cb1", "from": {"id": 5001, "username": "client1"}, "message": {"chat": {"id": 5001}}, "data": "u:check:rb03-pilot"})
                self.assertIn("работает", tg.sent[-1]["text"])

                # Broadcast preview + confirm
                bot.handle_message({"chat": {"id": 777, "type": "private"}, "from": {"id": 777}, "text": "/broadcast Плановые работы в 03:00"})
                cb_send = tg.sent[-1]["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
                bot.handle_callback({"id": "cb2", "from": {"id": 777}, "message": {"chat": {"id": 777}}, "data": cb_send})
                self.assertTrue(any(m["chat_id"] == 5001 and "Плановые работы" in m["text"] for m in tg.sent))

                # Monitor offline alert for cudy-tr3000 (offline 30 min)
                bot.monitor_once()
                self.assertTrue(any(m["chat_id"] == -100999 and "cudy-tr3000" in m["text"] and "оффлайн" in m["text"] for m in tg.sent))
            finally:
                if old_pub is None:
                    os.environ.pop("WRTDESK_LICENSE_PUBKEY", None)
                else:
                    os.environ["WRTDESK_LICENSE_PUBKEY"] = old_pub

    def test_integration_api_webhooks_and_billing_module_toggle(self) -> None:
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        from wrtdesk.http_client import HttpClient
        from wrtdesk.integrations.api import sign_webhook_payload

        received_hooks: list[tuple[str, str, bytes]] = []

        class HookReceiver(BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args: Any) -> None:
                return

            def do_POST(self) -> None:
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n)
                received_hooks.append((self.headers.get("X-WrtDesk-Event", ""), self.headers.get("X-WrtDesk-Signature", ""), body))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"ok")

        hook_srv = ThreadingHTTPServer(("127.0.0.1", 0), HookReceiver)
        hook_port = hook_srv.server_address[1]
        threading.Thread(target=hook_srv.serve_forever, daemon=True).start()

        try:
            with tempfile.TemporaryDirectory() as td:
                tdir = Path(td)
                cfg = AppConfig(
                    raw={
                        "brand": {"name": "WrtDesk"},
                        "modules": {"wifi_split5g": True, "dns_repair": True, "billing": False, "integration_api": True},
                        "telegram": {"admin_ids": [777]},
                        "inventory": {"mode": "hub_api", "hub_api": {"enabled": True, "base_url": self.base_url}},
                        "integration": {"bind_host": "127.0.0.1", "bind_port": 0, "outbound_webhook_url": f"http://127.0.0.1:{hook_port}/hook"},
                    },
                    env={
                        "BOT_TOKEN": "fake",
                        "OWRT_HUB_API_TOKEN": "test-hub-token",
                        "WRTDESK_INTEGRATION_TOKEN": "shop-secret-tok",
                        "WRTDESK_WEBHOOK_SECRET": "wh-secret-key",
                    },
                    messages=dict(DEFAULT_MESSAGES),
                    data_dir=tdir / "data",
                    config_path=tdir / "config.yaml",
                    tz=parse_tz("UTC+3"),
                )
                tg = FakeTelegram()
                bot = WrtDeskBot(cfg, tg_client=tg)
                bot.init_identity()

                # 1. Billing hidden when modules.billing: false
                kb_texts = [b["text"] for row in bot.user_menu_kb("rb03-pilot")["inline_keyboard"] for b in row]
                self.assertFalse(any("подписк" in t.lower() for t in kb_texts))

                # 2. Start Integration API and test shop-bot flow
                assert bot.integration_api is not None
                _, api_port = bot.integration_api.start()
                try:
                    hc = HttpClient()
                    hdrs = {"Authorization": "Bearer shop-secret-tok"}
                    api_base = f"http://127.0.0.1:{api_port}"

                    # Unauthorized rejected
                    r_unauth = hc.request("GET", f"{api_base}/api/v1/routers/rb03-pilot/status")
                    self.assertEqual(r_unauth.status, 401)

                    # Router status for shop bot cabinet
                    r_st = hc.request("GET", f"{api_base}/api/v1/routers/rb03-pilot/status", headers=hdrs)
                    self.assertEqual(r_st.status, 200)
                    self.assertTrue(r_st.json()["router"]["online"])

                    # Generate bind link
                    r_bl = hc.request("POST", f"{api_base}/api/v1/bind-link", headers=hdrs, json_body={"router_id": "rb03-pilot"})
                    self.assertEqual(r_bl.status, 200)
                    self.assertIn("start=bind_", r_bl.json()["bind_url"])

                    # Direct owner bind + outbound HMAC webhook
                    r_ob = hc.request("POST", f"{api_base}/api/v1/owners/bind", headers=hdrs, json_body={"router_id": "rb03-pilot", "telegram_id": 9001, "username": "shop_buyer"})
                    self.assertEqual(r_ob.status, 200)
                    self.assertEqual(bot.storage.get_user_routers(9001), ["rb03-pilot"])

                    # Push external subscription & notify
                    r_sync = hc.request(
                        "POST",
                        f"{api_base}/api/v1/subscriptions/sync",
                        headers=hdrs,
                        json_body={"router_id": "rb03-pilot", "client_name": "Покупатель", "expire_ts": int(time.time()) + 86400 * 10, "billing_url": "https://t.me/shop?start=pay_rb03"},
                    )
                    self.assertEqual(r_sync.status, 200)
                    self.assertEqual(bot._billing_url_for("rb03-pilot"), "https://t.me/shop?start=pay_rb03")

                    r_not = hc.request("POST", f"{api_base}/api/v1/notify", headers=hdrs, json_body={"router_id": "rb03-pilot", "text": "Оплата получена!"})
                    self.assertEqual(r_not.status, 200)
                    self.assertEqual(r_not.json()["sent"], 1)

                    # Wait briefly for async outbound webhook
                    for _ in range(20):
                        if received_hooks:
                            break
                        time.sleep(0.05)
                    self.assertTrue(received_hooks)
                    ev, sig, raw_body = received_hooks[0]
                    self.assertEqual(ev, "owner.bound")
                    self.assertTrue(sig.startswith("sha256="))
                finally:
                    bot.integration_api.stop()
        finally:
            hook_srv.shutdown()
            hook_srv.server_close()


if __name__ == "__main__":
    unittest.main()
