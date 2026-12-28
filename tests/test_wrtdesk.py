"""Unit and integration tests for WrtDesk."""
from __future__ import annotations

import json
import sqlite3
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from wrtdesk.bot import WrtDeskBot
from wrtdesk.config import AppConfig, DEFAULT_MESSAGES, parse_tz
from wrtdesk.inventory import RouterRecord
from wrtdesk.storage import Storage, hash_token


class FakeTelegram:
    def __init__(self, bot_id: int = 8954804954, username: str = "wrtdesk_test_bot"):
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

    def send_document(self, chat_id: int, file_path: Any, *, caption: str = "", reply_markup: Any = None, thread_id: int | None = None, **_: Any) -> dict[str, Any]:
        self.sent.append({"chat_id": chat_id, "document": str(file_path), "caption": caption, "thread_id": thread_id})
        return {"ok": True}

    def create_forum_topic(self, chat_id: int, name: str) -> int:
        self._next_tid += 1
        self.topics[name] = self._next_tid
        return self._next_tid


class _MiniSubHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args: Any) -> None:
        return

    def do_HEAD(self) -> None:
        if self.path == "/sub/head-blocked":
            self.send_response(405)
            self.end_headers()
            return
        exp = int(time.time()) + 86400 * 5
        self.send_response(200)
        self.send_header("Subscription-Userinfo", f"upload=100; download=200; total=10000; expire={exp}")
        self.end_headers()

    def do_GET(self) -> None:
        if self.path == "/health":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")
            return
        exp = int(time.time()) + 86400 * 7
        self.send_response(200)
        self.send_header("Subscription-Userinfo", f"upload=10; download=20; total=0; expire={exp}")
        self.end_headers()
        self.wfile.write(b"ok")


class WrtDeskTestSuite(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), _MiniSubHandler)
        cls.port = cls.srv.server_address[1]
        cls.base_url = f"http://127.0.0.1:{cls.port}"
        cls.thread = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.srv.shutdown()
        cls.srv.server_close()

    def test_storage_bind_token_hashed_and_single_use(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            st = Storage(Path(td) / "bot.db")
            st.create_bind_token("secret_tok_123", "rb03-pilot")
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

    def test_mesh_satellite_without_podkop_not_problem(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdir = Path(td)
            cfg = AppConfig(
                raw={
                    "brand": {"name": "WrtDesk"},
                    "modules": {"routing_podkop": True},
                    "telegram": {"admin_ids": [777]},
                    "inventory": {"mode": "agent"},
                },
                env={"BOT_TOKEN": "fake"},
                messages=dict(DEFAULT_MESSAGES),
                data_dir=tdir / "data",
                config_path=tdir / "config.yaml",
                tz=parse_tz("UTC+3"),
            )
            bot = WrtDeskBot(cfg, tg_client=FakeTelegram())
            mesh_sat = RouterRecord(id="feelgood-2-mesh-2", name="feelgood-2-mesh-2", source="agent", online=True, podkop={"singbox_up": False})
            normal_down = RouterRecord(id="cudy-tr3000", name="cudy-tr3000", source="agent", online=True, podkop={"singbox_up": False})
            mesh_off = RouterRecord(id="feelgood-2-mesh-2", name="feelgood-2-mesh-2", source="agent", online=False, podkop={"singbox_up": False})

            self.assertFalse(bot._is_problem_router(mesh_sat))
            self.assertTrue(bot._is_problem_router(normal_down))
            self.assertTrue(bot._is_problem_router(mesh_off))

    def test_add_router_flow_and_pubkey_security(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdir = Path(td)
            ak_file = tdir / "authorized_keys"
            cfg = AppConfig(
                raw={
                    "brand": {"name": "WrtDesk"},
                    "telegram": {"admin_ids": [777]},
                    "inventory": {"mode": "agent"},
                    "integration": {"bind_port": 21090},
                    "agent_provisioning": {
                        "server_host": "203.0.113.10",
                        "server_user": "root",
                        "server_ssh_port": 22,
                        "port_range_start": 20101,
                        "port_range_end": 20110,
                        "authorized_keys_path": str(ak_file),
                    },
                },
                env={"BOT_TOKEN": "fake", "WRTDESK_AGENT_TOKEN": "tok-agent-1"},
                messages=dict(DEFAULT_MESSAGES),
                data_dir=tdir / "data",
                config_path=tdir / "config.yaml",
                tz=parse_tz("UTC+3"),
            )
            tg = FakeTelegram()
            bot = WrtDeskBot(cfg, tg_client=tg)
            # Occupy 20101
            bot.storage.upsert_managed_router("existing-r1", ssh_port=20101)

            # Start /addrouter office-ax3000 -> should allocate 20102
            bot.handle_message({"chat": {"id": 777, "type": "private"}, "from": {"id": 777}, "text": "/addrouter office-ax3000"})
            self.assertIn("TUNNEL_PORT=20102", tg.sent[-1]["text"])
            self.assertIn("SERVER_HOST=203.0.113.10", tg.sent[-1]["text"])

            # Injection attempt must be rejected
            bot.handle_message({"chat": {"id": 777, "type": "private"}, "from": {"id": 777}, "text": "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAITestKey1234567890; rm -rf /"})
            self.assertIn("Неверный формат", tg.sent[-1]["text"])
            self.assertFalse(ak_file.exists())

            # Valid TUNNEL_PUBKEY line succeeds
            valid_key = "TUNNEL_PUBKEY:ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAITestKey12345678901234567890 root@openwrt"
            bot.handle_message({"chat": {"id": 777, "type": "private"}, "from": {"id": 777}, "text": valid_key})
            self.assertIn("установлен", tg.sent[-1]["text"])
            lines = ak_file.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 1)
            self.assertTrue(lines[0].startswith('restrict,port-forwarding,permitlisten="127.0.0.1:20102",permitopen="127.0.0.1:21090",command="/bin/false" ssh-ed25519 '))
            self.assertTrue(lines[0].endswith(" wrtdesk-agent-office-ax3000"))

            # Re-installing same router replaces entry without duplicate
            ok2, _ = bot._install_agent_pubkey("office-ax3000", 20102, "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAINewKey98765432109876543210")
            self.assertTrue(ok2)
            lines2 = ak_file.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines2), 1)
            self.assertIn("AAAAINewKey", lines2[0])

    def test_backup_rotation_and_rest_api(self) -> None:
        import io
        import tarfile
        from wrtdesk.http_client import HttpClient

        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tf:
            info = tarfile.TarInfo("etc/config/network")
            data = b"config interface 'lan'\n"
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
        valid_gz = buf.getvalue()

        with tempfile.TemporaryDirectory() as td:
            tdir = Path(td)
            cfg = AppConfig(
                raw={
                    "brand": {"name": "WrtDesk"},
                    "modules": {"integration_api": True},
                    "telegram": {"admin_ids": [777]},
                    "inventory": {"mode": "agent"},
                    "integration": {"bind_host": "127.0.0.1", "bind_port": 0},
                },
                env={"BOT_TOKEN": "fake", "WRTDESK_INTEGRATION_TOKEN": "bk-tok"},
                messages=dict(DEFAULT_MESSAGES),
                data_dir=tdir / "data",
                config_path=tdir / "config.yaml",
                tz=parse_tz("UTC+3"),
            )
            tg = FakeTelegram()
            bot = WrtDeskBot(cfg, tg_client=tg)
            bot.storage.upsert_managed_router("nx62-test", ssh_port=20117)

            # Invalid gzip must be rejected
            bot.diag._ssh_exec_bytes = lambda r, s, timeout=35: (True, b"not-a-valid-gzip-archive-at-all-1234567890", "")  # type: ignore[method-assign]
            ok_bad, fp_bad, _ = bot.diag.backup_router("nx62-test", cfg.data_dir / "backups", keep=5)
            self.assertFalse(ok_bad)
            self.assertIsNone(fp_bad)

            # Valid tar.gz + rotation keeps only 5 archives
            bot.diag._ssh_exec_bytes = lambda r, s, timeout=35: (True, valid_gz, "")  # type: ignore[method-assign]
            bk_dir = cfg.data_dir / "backups" / "nx62-test"
            bk_dir.mkdir(parents=True, exist_ok=True)
            for i in range(6):
                p = bk_dir / f"nx62-test-20261227-00000{i}.tar.gz"
                p.write_bytes(valid_gz)
            ok_good, fp_good, summ = bot.diag.backup_router("nx62-test", cfg.data_dir / "backups", keep=5)
            self.assertTrue(ok_good)
            self.assertIsNotNone(fp_good)
            self.assertIn("1 файлов", summ)
            self.assertEqual(len(list(bk_dir.glob("*.tar.gz"))), 5)

            # Telegram button sends document
            bot.handle_callback({"id": "cb_bk", "from": {"id": 777}, "message": {"chat": {"id": 777}, "message_id": 10}, "data": "fix:backup:nx62-test"})
            self.assertTrue(any("document" in m and m["document"].endswith(".tar.gz") for m in tg.sent))

            # REST API POST /backup and GET /backups/latest
            assert bot.integration_api is not None
            _, api_port = bot.integration_api.start()
            try:
                hc = HttpClient()
                hdrs = {"Authorization": "Bearer bk-tok"}
                r1 = hc.request("POST", f"http://127.0.0.1:{api_port}/api/v1/routers/nx62-test/backup", headers=hdrs)
                self.assertEqual(r1.status, 200)
                self.assertTrue(r1.json()["ok"])
                r2 = hc.request("GET", f"http://127.0.0.1:{api_port}/api/v1/routers/nx62-test/backups/latest", headers=hdrs)
                self.assertEqual(r2.status, 200)
                self.assertEqual(r2.body, valid_gz)
            finally:
                bot.integration_api.stop()

    def test_rebind_router_atomic_and_conflict_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdir = Path(td)
            cfg = AppConfig(
                raw={"brand": {"name": "WrtDesk"}, "telegram": {"admin_ids": [777]}, "inventory": {"mode": "agent"}},
                env={"BOT_TOKEN": "fake"},
                messages=dict(DEFAULT_MESSAGES),
                data_dir=tdir / "data",
                config_path=tdir / "config.yaml",
                tz=parse_tz("UTC+3"),
            )
            tg = FakeTelegram()
            bot = WrtDeskBot(cfg, tg_client=tg)
            bot.storage.upsert_managed_router("old-r", ssh_port=20101)
            bot.storage.upsert_managed_router("new-r", ssh_port=20102)
            bot.storage.upsert_managed_router("busy-r", ssh_port=20103)

            bot.storage.bind_owner("old-r", 5001, "alice")
            bot.storage.set_router_sub("old-r", "http_header", "sub_alice", "Alice")
            bot.storage.bind_owner("busy-r", 5002, "bob")

            # Conflict on busy-r must roll back completely
            res_conf = bot.storage.rebind_router("old-r", "busy-r")
            self.assertFalse(res_conf["ok"])
            self.assertEqual(bot.storage.get_user_routers(5001), ["old-r"])
            self.assertEqual(bot.storage.get_user_routers(5002), ["busy-r"])

            # Interactive /rebind old-r new-r -> confirm with notify
            bot.handle_message({"chat": {"id": 777, "type": "private"}, "from": {"id": 777}, "text": "/rebind old-r new-r"})
            cb_notify = tg.sent[-1]["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
            self.assertTrue(cb_notify.startswith("rb:notify:"))
            bot.handle_callback({"id": "cb_rb", "from": {"id": 777}, "message": {"chat": {"id": 777}, "message_id": 11}, "data": cb_notify})

            self.assertEqual(bot.storage.get_user_routers(5001), ["new-r"])
            self.assertEqual(bot.storage.get_router_owners("old-r"), [])
            self.assertIsNotNone(bot.storage.get_router_sub("new-r"))
            self.assertIsNone(bot.storage.get_router_sub("old-r"))
            self.assertTrue(any(m["chat_id"] == 5001 and "new-r" in m["text"] for m in tg.sent))

    def test_end_to_end_agent_yaml_and_http_header_subs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdir = Path(td)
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

            cfg = AppConfig(
                raw={
                    "brand": {"name": "WrtDesk", "support_handle": "@help", "billing_url": "https://t.me/pay_test"},
                    "modules": {"wifi_split5g": True, "dns_repair": True, "routing_podkop": True, "billing": True},
                    "telegram": {"admin_ids": [777], "admin_group_id": -100999, "bind_ttl_days": 7, "broadcast_delay_ms": 0},
                    "inventory": {
                        "mode": "composite",
                        "agent": {"enabled": True},
                        "yaml": {"enabled": True, "path": str(routers_yaml)},
                    },
                    "subscriptions": {
                        "default_provider": "http_header",
                        "http_header": {"enabled": True, "url_template": f"{self.base_url}/sub/{{sub_ref}}"},
                    },
                    "servers": [{"label": "MockNode", "url": f"{self.base_url}/health"}],
                },
                env={"BOT_TOKEN": "fake"},
                messages=dict(DEFAULT_MESSAGES),
                data_dir=tdir / "data",
                config_path=tdir / "config.yaml",
                tz=parse_tz("UTC+3"),
            )

            tg = FakeTelegram()
            bot = WrtDeskBot(cfg, tg_client=tg)
            bot.init_identity()

            bot.storage.upsert_managed_router(
                "rb03-pilot",
                name="RB03 Pilot",
                ssh_host="127.0.0.1",
                ssh_port=19101,
                model="Xiaomi AX3200 (RB03)",
                release="OpenWrt 25.12.6",
                uptime=3600,
                temp="48°C",
                status_json=json.dumps({"podkop": {"singbox_up": True}}),
            )
            bot.storage.upsert_managed_router("cudy-tr3000", name="Cudy TR3000", ssh_host="127.0.0.1", ssh_port=19102)
            con = sqlite3.connect(str(cfg.db_path))
            try:
                con.execute("UPDATE managed_routers SET last_seen=? WHERE router_id='cudy-tr3000'", (int(time.time()) - 1800,))
                con.commit()
            finally:
                con.close()

            routers = bot.inventory.list_routers()
            self.assertIn("rb03-pilot", routers)
            self.assertIn("cudy-tr3000", routers)
            self.assertIn("yaml-office-1", routers)

            s_head = bot.subs.fetch("demo1", provider="http_header", client_name="Demo")
            self.assertTrue(s_head.ok)
            self.assertGreater(s_head.expire_ts, 0)

            s_get_fb = bot.subs.fetch(f"{self.base_url}/sub/head-blocked", provider="http_header", client_name="Fallback")
            self.assertTrue(s_get_fb.ok)
            self.assertEqual(s_get_fb.total_bytes, 0)

            bot.handle_message({"chat": {"id": 777, "type": "private"}, "from": {"id": 777, "username": "adm"}, "text": "/bind rb03-pilot"})
            bind_msg = tg.sent[-1]["text"]
            self.assertIn("https://t.me/wrtdesk_test_bot?start=bind_", bind_msg)
            tok = bind_msg.split("start=bind_")[1].split("<")[0]

            bot.handle_message({"chat": {"id": 5001, "type": "private"}, "from": {"id": 5001, "username": "client1"}, "text": f"/start bind_{tok}"})
            self.assertEqual(bot.storage.get_user_routers(5001), ["rb03-pilot"])

            bot.handle_message({"chat": {"id": 777, "type": "private"}, "from": {"id": 777}, "text": "/setsub rb03-pilot http_header demo1 Алиса"})
            rep = bot.check_expiring_subs(notify_clients=False)
            self.assertIn("rb03-pilot", rep)
            self.assertIn("Алиса", rep)

            bot.handle_message({"chat": {"id": 777, "type": "private"}, "from": {"id": 777}, "text": "/broadcast Плановые работы в 03:00"})
            cb_send = tg.sent[-1]["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
            bot.handle_callback({"id": "cb2", "from": {"id": 777}, "message": {"chat": {"id": 777}}, "data": cb_send})
            self.assertTrue(any(m["chat_id"] == 5001 and "Плановые работы" in m["text"] for m in tg.sent))

            bot.monitor_once()
            self.assertTrue(any(m["chat_id"] == -100999 and "cudy-tr3000" in m["text"] and "оффлайн" in m["text"] for m in tg.sent))

    def test_integration_api_webhooks_and_billing_module_toggle(self) -> None:
        from wrtdesk.http_client import HttpClient
        from wrtdesk.integrations.api import sign_webhook_payload

        received_hooks: list[tuple[str, str, str, bytes]] = []

        class HookReceiver(BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args: Any) -> None:
                return

            def do_POST(self) -> None:
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n)
                received_hooks.append(
                    (
                        self.headers.get("X-WrtDesk-Event", ""),
                        self.headers.get("X-WrtDesk-Signature", ""),
                        self.headers.get("X-WrtDesk-Timestamp", ""),
                        body,
                    )
                )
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
                        "inventory": {"mode": "agent", "agent": {"enabled": True}},
                        "integration": {"bind_host": "127.0.0.1", "bind_port": 0, "outbound_webhook_url": f"http://127.0.0.1:{hook_port}/hook"},
                    },
                    env={
                        "BOT_TOKEN": "fake",
                        "WRTDESK_AGENT_TOKEN": "agent-tok-1",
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

                kb_texts = [b["text"] for row in bot.user_menu_kb("rb03-pilot")["inline_keyboard"] for b in row]
                self.assertFalse(any("подписк" in t.lower() for t in kb_texts))

                assert bot.integration_api is not None
                _, api_port = bot.integration_api.start()
                try:
                    hc = HttpClient()
                    hdrs = {"Authorization": "Bearer shop-secret-tok"}
                    api_base = f"http://127.0.0.1:{api_port}"

                    r_hb = hc.request(
                        "POST",
                        f"{api_base}/api/agent/heartbeat",
                        headers={"Authorization": "Bearer agent-tok-1"},
                        json_body={
                            "router_id": "native-cudy",
                            "name": "Cudy Native",
                            "ssh_host": "127.0.0.1",
                            "ssh_port": 19135,
                            "model": "Cudy TR3000",
                            "release": "OpenWrt 25.12.6",
                            "uptime": 7200,
                            "temp": "45°C",
                            "podkop": {"singbox_up": True},
                            "health": {"overlay_pct": 18},
                        },
                    )
                    self.assertEqual(r_hb.status, 200)
                    self.assertIn("native-cudy", bot.inventory.list_routers())

                    r_unauth = hc.request("GET", f"{api_base}/api/v1/routers/rb03-pilot/status")
                    self.assertEqual(r_unauth.status, 401)

                    r_pwa = hc.request("GET", f"{api_base}/api/v1/app")
                    self.assertEqual(r_pwa.status, 200)
                    self.assertIn("apple-mobile-web-app-capable", r_pwa.text)
                    r_man = hc.request("GET", f"{api_base}/api/v1/app/manifest.json")
                    self.assertEqual(r_man.status, 200)
                    r_ico = hc.request("GET", f"{api_base}/api/v1/app/icon.svg")
                    self.assertEqual(r_ico.status, 200)

                    r_st = hc.request("GET", f"{api_base}/api/v1/routers/native-cudy/status", headers=hdrs)
                    self.assertEqual(r_st.status, 200)
                    self.assertTrue(r_st.json()["router"]["online"])

                    r_bl = hc.request("POST", f"{api_base}/api/v1/bind-link", headers=hdrs, json_body={"router_id": "native-cudy"})
                    self.assertEqual(r_bl.status, 200)
                    self.assertIn("start=bind_", r_bl.json()["bind_url"])

                    r_ob = hc.request("POST", f"{api_base}/api/v1/owners/bind", headers=hdrs, json_body={"router_id": "native-cudy", "telegram_id": 9001, "username": "shop_buyer"})
                    self.assertEqual(r_ob.status, 200)
                    self.assertEqual(bot.storage.get_user_routers(9001), ["native-cudy"])

                    r_sync = hc.request(
                        "POST",
                        f"{api_base}/api/v1/subscriptions/sync",
                        headers=hdrs,
                        json_body={"router_id": "native-cudy", "client_name": "Покупатель", "expire_ts": int(time.time()) + 86400 * 10, "billing_url": "https://t.me/shop?start=pay_cudy"},
                    )
                    self.assertEqual(r_sync.status, 200)
                    self.assertEqual(bot._billing_url_for("native-cudy"), "https://t.me/shop?start=pay_cudy")

                    r_not = hc.request("POST", f"{api_base}/api/v1/notify", headers=hdrs, json_body={"router_id": "native-cudy", "text": "Оплата получена!"})
                    self.assertEqual(r_not.status, 200)
                    self.assertEqual(r_not.json()["sent"], 1)

                    for _ in range(20):
                        if received_hooks:
                            break
                        time.sleep(0.05)
                    self.assertTrue(received_hooks)
                    ev, sig, ts_hdr, raw_body = received_hooks[0]
                    self.assertEqual(ev, "owner.bound")
                    self.assertEqual(sig, sign_webhook_payload("wh-secret-key", ts_hdr, raw_body))
                finally:
                    bot.integration_api.stop()
        finally:
            hook_srv.shutdown()
            hook_srv.server_close()

    def test_web_remote_ssh_tickets_and_luci_proxy_security(self) -> None:
        import http.client
        from wrtdesk.http_client import HttpClient
        from wrtdesk.integrations.web_remote import rewrite_luci_location, rewrite_luci_text

        # Unit check URL rewriting for LuCI HTML/JS/CSS and Location header
        ext = "/wd-secret/api/v1/luci/my-r1"
        sample_html = (
            '<link href="/luci-static/bootstrap/cascade.css">'
            '<script>L = new LuCI({"media":"\\/luci-static\\/bootstrap","resource":"\\/luci-static\\/resources","scriptname":"\\/cgi-bin\\/luci","ubuspath":"\\/ubus\\/"});</script>'
            '<form action="/cgi-bin/luci/admin"></form>'
        )
        rw = rewrite_luci_text(sample_html, ext)
        ext_esc = ext.replace("/", r"\/")
        self.assertIn(f'href="{ext}/luci-static/bootstrap/cascade.css"', rw)
        self.assertIn(f'"resource":"{ext_esc}\\/luci-static\\/resources"', rw)
        self.assertIn(f'"scriptname":"{ext_esc}\\/cgi-bin\\/luci"', rw)
        self.assertIn(f'"ubuspath":"{ext_esc}\\/ubus\\/"', rw)
        self.assertIn(f'action="{ext}/cgi-bin/luci/admin"', rw)
        self.assertEqual(rewrite_luci_location("/cgi-bin/luci/admin", ext), f"{ext}/cgi-bin/luci/admin")
        self.assertEqual(rewrite_luci_location("http://127.0.0.1/cgi-bin/luci", ext), f"{ext}/cgi-bin/luci")

        with tempfile.TemporaryDirectory() as td:
            tdir = Path(td)
            cfg = AppConfig(
                raw={
                    "brand": {"name": "TestBrand"},
                    "modules": {"integration_api": True},
                    "telegram": {"admin_ids": [777]},
                    "inventory": {"mode": "agent", "agent": {"enabled": True}},
                    "integration": {"bind_host": "127.0.0.1", "bind_port": 0, "allowed_cidrs": ["127.0.0.1/8"]},
                },
                env={"BOT_TOKEN": "fake", "WRTDESK_INTEGRATION_TOKEN": "adm-tok-999"},
                messages=dict(DEFAULT_MESSAGES),
                data_dir=tdir / "data",
                config_path=tdir / "config.yaml",
                tz=parse_tz("UTC+3"),
            )
            bot = WrtDeskBot(cfg, tg_client=FakeTelegram())
            bot.init_identity()
            bot.storage.upsert_managed_router("my-r1", name="Router One", ssh_host="127.0.0.1", ssh_port=20101)
            _, api_port = bot.integration_api.start()
            try:
                hc = HttpClient(verify_tls=False)
                base = f"http://127.0.0.1:{api_port}"
                hdrs = {"Authorization": "Bearer adm-tok-999"}

                # 1. SSH terminal HTML page renders
                r_page = hc.request("GET", f"{base}/api/v1/ssh/my-r1")
                self.assertEqual(r_page.status, 200)
                self.assertIn("Router One", r_page.text)

                # 2. SSH ticket requires Bearer auth and is strictly single-use
                r_unauth = hc.request("POST", f"{base}/api/v1/routers/my-r1/ssh-ticket", json_body={})
                self.assertEqual(r_unauth.status, 401)
                r_tk = hc.request("POST", f"{base}/api/v1/routers/my-r1/ssh-ticket", headers=hdrs, json_body={})
                self.assertEqual(r_tk.status, 200)
                ticket = r_tk.json()["ticket"]
                self.assertTrue(bot.integration_api.remote.consume_ssh_ticket(ticket, "my-r1"))
                self.assertFalse(bot.integration_api.remote.consume_ssh_ticket(ticket, "my-r1"))  # single-use
                ticket2 = bot.integration_api.remote.issue_ssh_ticket("my-r1")
                self.assertFalse(bot.integration_api.remote.consume_ssh_ticket(ticket2, "other-router"))
                self.assertFalse(bot.integration_api.remote.consume_ssh_ticket(ticket2, "my-r1"))  # burned on mismatch

                # 3. LuCI proxy rejects unauthenticated access (no cookie)
                r_luci_noauth = hc.request("GET", f"{base}/api/v1/luci/my-r1/")
                self.assertEqual(r_luci_noauth.status, 401)

                # 4. LuCI session issuance -> one-time entry exchange -> HttpOnly cookie + 302
                r_ls = hc.request("POST", f"{base}/api/v1/routers/my-r1/luci-session", headers=hdrs, json_body={})
                self.assertEqual(r_ls.status, 200)
                entry_url = r_ls.json()["entry_url"]

                conn = http.client.HTTPConnection("127.0.0.1", api_port, timeout=5)
                try:
                    conn.request("GET", f"/api/v1/{entry_url}", headers={"X-WrtDesk-Prefix": "/wd-secret", "X-Forwarded-Proto": "https"})
                    resp = conn.getresponse()
                    resp.read()
                    self.assertEqual(resp.status, 302)
                    self.assertEqual(resp.getheader("Location"), "/wd-secret/api/v1/luci/my-r1/")
                    sc = resp.getheader("Set-Cookie") or ""
                    self.assertIn("wrtdesk_luci=", sc)
                    self.assertIn("HttpOnly", sc)
                    self.assertIn("Secure", sc)
                    self.assertIn("Path=/wd-secret/api/v1/luci/my-r1/", sc)
                finally:
                    conn.close()

                # Entry URL is single-use: second hit returns 401
                r_again = hc.request("GET", f"{base}/api/v1/{entry_url}")
                self.assertEqual(r_again.status, 401)
            finally:
                bot.integration_api.stop()


if __name__ == "__main__":
    unittest.main()
