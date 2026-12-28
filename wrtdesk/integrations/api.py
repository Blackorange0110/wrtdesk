"""Inbound REST API (/api/v1/*) and Outbound HMAC-SHA256 webhooks for external shop bots / CRM."""
from __future__ import annotations

import hashlib
import hmac
import html
import ipaddress
import json
import logging
import re
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING, Any

from ..config import is_valid_router_id
from ..http_client import HttpClient

if TYPE_CHECKING:
    from ..bot import WrtDeskBot

log = logging.getLogger("wrtdesk.integration")


def sign_webhook_payload(secret: str, timestamp: str, body_bytes: bytes) -> str:
    msg = f"{timestamp}.".encode("utf-8") + body_bytes
    digest = hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


class WebhookDispatcher:
    """Async fire-and-forget HMAC-SHA256 webhook sender to external shop bots / CRM / n8n."""

    def __init__(self, url: str, secret: str = "", *, timeout: float = 6.0):
        self.url = (url or "").strip()
        self.secret = secret or ""
        self.timeout = timeout
        self.http = HttpClient(verify_tls=True)

    @property
    def enabled(self) -> bool:
        return bool(self.url)

    def emit(self, event: str, payload: dict[str, Any], *, sync: bool = False) -> bool:
        if not self.enabled:
            return False
        if sync:
            return self._send(event, payload)
        threading.Thread(target=self._send, args=(event, payload), daemon=True).start()
        return True

    def _send(self, event: str, payload: dict[str, Any]) -> bool:
        ts = str(int(time.time()))
        envelope = {"event": event, "timestamp": int(ts), "data": payload}
        body = json.dumps(envelope, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "X-WrtDesk-Event": event,
            "X-WrtDesk-Timestamp": ts,
        }
        if self.secret:
            headers["X-WrtDesk-Signature"] = sign_webhook_payload(self.secret, ts, body)
        try:
            resp = self.http.request("POST", self.url, headers=headers, raw_body=body, timeout=self.timeout)
            return 200 <= resp.status < 300
        except Exception as e:
            log.warning("Outbound webhook %s failed: %s", event, e)
            return False


class IntegrationApiServer:
    """Local/proxied REST API for mobile apps and third-party sales bots."""

    def __init__(
        self,
        bot: "WrtDeskBot",
        *,
        host: str = "127.0.0.1",
        port: int = 18090,
        token: str = "",
        allowed_cidrs: list[str] | None = None,
    ):
        self.bot = bot
        self.host = host
        self.port = int(port)
        self.token = token.strip()
        self.allowed_nets = []
        for c in (allowed_cidrs or ["127.0.0.1/8", "::1/128", "100.64.0.0/10"]):
            try:
                self.allowed_nets.append(ipaddress.ip_network(str(c), strict=False))
            except ValueError:
                pass
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def _make_handler(self) -> type[BaseHTTPRequestHandler]:
        bot = self.bot
        expected_token = self.token
        allowed_nets = self.allowed_nets

        class IntegrationHandler(BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args: Any) -> None:
                return

            def _send(self, status: int, data: dict[str, Any]) -> None:
                raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _ip_allowed(self) -> bool:
                if not allowed_nets:
                    return True
                peer = (self.client_address[0] if getattr(self, "client_address", None) else "") or ""
                if peer.startswith("::ffff:"):
                    peer = peer[7:]
                try:
                    ip_obj = ipaddress.ip_address(peer)
                except ValueError:
                    return False
                return any(ip_obj in net for net in allowed_nets)

            def _auth_ok(self) -> bool:
                if not self._ip_allowed():
                    self._send(403, {"ok": False, "error": "client IP not allowed"})
                    return False
                if not expected_token:
                    self._send(503, {"ok": False, "error": "integration_api token is not configured"})
                    return False
                auth = (self.headers.get("Authorization") or "").strip()
                if not auth.startswith("Bearer ") or not hmac.compare_digest(auth[7:].strip(), expected_token):
                    self._send(401, {"ok": False, "error": "unauthorized"})
                    return False
                return True

            def _read_json(self) -> dict[str, Any]:
                length = int(self.headers.get("Content-Length") or 0)
                if length <= 0:
                    return {}
                raw = self.rfile.read(min(length, 262144))
                return json.loads(raw.decode("utf-8"))

            def _send_raw(self, status: int, body: bytes, content_type: str) -> None:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:
                if self.path == "/api/v1/health":
                    self._send(200, {"ok": True, "service": "wrtdesk-integration-api"})
                    return
                if self.path in ("/api/v1/app", "/api/v1/app/"):
                    if not self._ip_allowed():
                        self._send(403, {"ok": False, "error": "client IP not allowed"})
                        return
                    from .webapp import PWA_HTML
                    self._send_raw(200, PWA_HTML.encode("utf-8"), "text/html; charset=utf-8")
                    return
                if self.path == "/api/v1/app/manifest.json":
                    if not self._ip_allowed():
                        self._send(403, {"ok": False, "error": "client IP not allowed"})
                        return
                    from .webapp import MANIFEST_JSON
                    self._send_raw(200, MANIFEST_JSON.encode("utf-8"), "application/manifest+json; charset=utf-8")
                    return
                if self.path == "/api/v1/app/icon.svg":
                    if not self._ip_allowed():
                        self._send(403, {"ok": False, "error": "client IP not allowed"})
                        return
                    from .webapp import APP_ICON_SVG
                    self._send_raw(200, APP_ICON_SVG.encode("utf-8"), "image/svg+xml; charset=utf-8")
                    return
                if not self._auth_ok():
                    return

                if self.path == "/api/v1/fleet":
                    routers = bot.inventory.list_routers()
                    owners_all = bot.storage.list_all_owners()
                    owners_by_rid: dict[str, list[dict[str, Any]]] = {}
                    for r_id, tid, uname in owners_all:
                        owners_by_rid.setdefault(r_id, []).append({"telegram_id": tid, "username": uname})
                    items = []
                    on_cnt, prob_cnt = 0, 0
                    for r in sorted(routers.values(), key=lambda x: (not bot._is_problem_router(x), not x.online, x.age_s, x.id)):
                        is_prob = bot._is_problem_router(r)
                        if r.online:
                            on_cnt += 1
                        if is_prob:
                            prob_cnt += 1
                        items.append(
                            {
                                "id": r.id,
                                "name": r.name,
                                "source": r.source,
                                "online": r.online,
                                "problem": is_prob,
                                "age_s": r.age_s,
                                "model": r.model,
                                "release": r.release,
                                "uptime": r.uptime,
                                "temp": r.temp,
                                "routing": r.routing,
                                "podkop": r.podkop,
                                "tailscale": r.tailscale,
                                "health": r.health,
                                "owners": owners_by_rid.get(r.id, []),
                            }
                        )
                    self._send(
                        200,
                        {
                            "ok": True,
                            "brand": bot.cfg.brand_name,
                            "summary": {
                                "total": len(items),
                                "online": on_cnt,
                                "offline": len(items) - on_cnt,
                                "problems": prob_cnt,
                                "owners": len(owners_all),
                            },
                            "routers": items,
                        },
                    )
                    return

                if self.path == "/api/v1/audit":
                    rows = bot.storage.list_recent_audit(25)
                    self._send(
                        200,
                        {
                            "ok": True,
                            "items": [
                                {"ts": ts, "actor_id": aid, "router_id": rid, "action": act, "ok": ok, "summary": summ}
                                for ts, aid, rid, act, ok, summ in rows
                            ],
                        },
                    )
                    return

                m = re.fullmatch(r"/api/v1/routers/([^/]+)/status", self.path)
                if m:
                    rid = urllib.parse.unquote(m[1])
                    if not is_valid_router_id(rid):
                        self._send(400, {"ok": False, "error": "invalid router_id"})
                        return
                    r = bot.inventory.get_router(rid)
                    if not r:
                        self._send(404, {"ok": False, "error": "router not found"})
                        return
                    self._send(
                        200,
                        {
                            "ok": True,
                            "router": {
                                "id": r.id,
                                "name": r.name,
                                "online": r.online,
                                "age_s": r.age_s,
                                "model": r.model,
                                "release": r.release,
                                "uptime": r.uptime,
                                "temp": r.temp,
                                "routing": r.routing,
                                "podkop": r.podkop,
                                "health": r.health,
                                "owners": bot.storage.get_router_owners(rid),
                            },
                        },
                    )
                    return

                m_bk = re.fullmatch(r"/api/v1/routers/([^/]+)/backups/latest", self.path)
                if m_bk:
                    rid = urllib.parse.unquote(m_bk[1])
                    if not is_valid_router_id(rid):
                        self._send(400, {"ok": False, "error": "invalid router_id"})
                        return
                    fp = bot.diag.get_latest_backup(rid, bot.cfg.data_dir / "backups")
                    if not fp or not fp.exists():
                        self._send(404, {"ok": False, "error": "no backup found for router"})
                        return
                    data = fp.read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/gzip")
                    self.send_header("Content-Disposition", f'attachment; filename="{fp.name}"')
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(data)
                    return

                self._send(404, {"ok": False, "error": "not found"})

            def do_POST(self) -> None:
                # 0. Native WrtDesk Agent heartbeat (separate agent bearer token)
                if self.path == "/api/agent/heartbeat":
                    agent_tok = bot.cfg.agent_token or expected_token
                    if not agent_tok:
                        self._send(503, {"ok": False, "error": "WRTDESK_AGENT_TOKEN is not configured"})
                        return
                    auth = (self.headers.get("Authorization") or "").strip()
                    if not auth.startswith("Bearer ") or not hmac.compare_digest(auth[7:].strip(), agent_tok):
                        self._send(401, {"ok": False, "error": "unauthorized agent"})
                        return
                    try:
                        body = self._read_json()
                    except Exception as e:
                        self._send(400, {"ok": False, "error": f"invalid json: {e}"})
                        return
                    rid = str(body.get("router_id") or "").strip()
                    if not is_valid_router_id(rid):
                        self._send(400, {"ok": False, "error": "invalid router_id"})
                        return
                    st = {
                        "routing": body.get("routing") if isinstance(body.get("routing"), dict) else {},
                        "podkop": body.get("podkop") if isinstance(body.get("podkop"), dict) else {},
                        "tailscale": body.get("tailscale") if isinstance(body.get("tailscale"), dict) else {},
                        "health": body.get("health") if isinstance(body.get("health"), dict) else {},
                    }
                    bot.storage.upsert_managed_router(
                        rid,
                        name=str(body.get("name") or rid),
                        ssh_host=str(body.get("ssh_host") or "127.0.0.1"),
                        ssh_port=int(body.get("ssh_port") or 22),
                        ssh_user=str(body.get("ssh_user") or "root"),
                        model=str(body.get("model") or "OpenWrt"),
                        release=str(body.get("release") or "—"),
                        uptime=int(body.get("uptime") or 0),
                        temp=str(body.get("temp") or "—"),
                        status_json=json.dumps(st, ensure_ascii=False),
                    )
                    self._send(200, {"ok": True, "router_id": rid})
                    return

                if not self._auth_ok():
                    return
                try:
                    body = self._read_json()
                except Exception as e:
                    self._send(400, {"ok": False, "error": f"invalid json: {e}"})
                    return

                # 1. POST /api/v1/bind-link
                if self.path == "/api/v1/bind-link":
                    rid = str(body.get("router_id") or "").strip()
                    if not is_valid_router_id(rid) or rid not in bot.inventory.list_routers():
                        self._send(404, {"ok": False, "error": "router not found"})
                        return
                    if body.get("sub_ref"):
                        bot.storage.set_router_sub(
                            rid,
                            str(body["sub_ref"]),
                            client_name=str(body.get("client_name") or rid),
                            provider=str(body.get("sub_provider") or ""),
                        )
                    link = bot._generate_bind_link(rid)
                    self._send(
                        200,
                        {
                            "ok": True,
                            "router_id": rid,
                            "bind_url": link,
                            "ttl_days": bot.cfg.bind_ttl_sec // 86400,
                        },
                    )
                    return

                # 2. POST /api/v1/owners/bind
                if self.path == "/api/v1/owners/bind":
                    rid = str(body.get("router_id") or "").strip()
                    tg_id = int(body.get("telegram_id") or 0)
                    uname = str(body.get("username") or tg_id)
                    if not is_valid_router_id(rid) or tg_id <= 0:
                        self._send(400, {"ok": False, "error": "router_id and telegram_id are required"})
                        return
                    bot.storage.bind_owner(rid, tg_id, uname)
                    if body.get("sub_ref"):
                        bot.storage.set_router_sub(
                            rid,
                            str(body["sub_ref"]),
                            client_name=str(body.get("client_name") or uname),
                            provider=str(body.get("sub_provider") or ""),
                        )
                    bot.webhooks.emit("owner.bound", {"router_id": rid, "telegram_id": tg_id, "username": uname, "source": "integration_api"})
                    self._send(200, {"ok": True, "router_id": rid, "telegram_id": tg_id})
                    return

                # 3. POST /api/v1/owners/unbind
                if self.path == "/api/v1/owners/unbind":
                    tg_id = int(body.get("telegram_id") or 0)
                    rid = str(body.get("router_id") or "").strip() or None
                    if tg_id <= 0:
                        self._send(400, {"ok": False, "error": "telegram_id is required"})
                        return
                    deleted = bot.storage.unbind_user(tg_id, router_id=rid)
                    bot.webhooks.emit("owner.unbound", {"router_id": rid or "*", "telegram_id": tg_id, "deleted": deleted})
                    self._send(200, {"ok": True, "deleted": deleted})
                    return

                # 4. POST /api/v1/subscriptions/sync (push from ANY custom shop bot)
                if self.path == "/api/v1/subscriptions/sync":
                    rid = str(body.get("router_id") or "").strip()
                    if not is_valid_router_id(rid):
                        self._send(400, {"ok": False, "error": "invalid router_id"})
                        return
                    bot.storage.upsert_external_sub(
                        rid,
                        client_name=str(body.get("client_name") or rid),
                        expire_ts=int(body.get("expire_ts") or 0),
                        upload_bytes=int(body.get("upload_bytes") or 0),
                        download_bytes=int(body.get("download_bytes") or 0),
                        total_bytes=int(body.get("total_bytes") or 0),
                        enabled=bool(body.get("enabled", True)),
                        billing_url=str(body.get("billing_url") or ""),
                    )
                    self._send(200, {"ok": True, "router_id": rid})
                    return

                # 5. POST /api/v1/routers/{router_id}/action (mobile app / admin 1-click actions)
                m_act = re.fullmatch(r"/api/v1/routers/([^/]+)/action", self.path)
                if m_act:
                    rid = urllib.parse.unquote(m_act[1])
                    action = str(body.get("action") or "").strip().lower()
                    if not is_valid_router_id(rid) or rid not in bot.inventory.list_routers():
                        self._send(404, {"ok": False, "error": "router not found"})
                        return
                    if action == "diag":
                        d = bot.diag.run_vpn_check(rid)
                        bot.storage.log_audit(0, rid, "api:diag", bool(d.get("ok")), "ok" if d.get("ok") else str(d.get("raw", ""))[:120])
                        self._send(200, {"ok": bool(d.get("ok")), "action": action, "data": d})
                        return
                    if action == "wifi_info":
                        ok, out = bot.diag.get_wifi_info(rid)
                        self._send(200, {"ok": ok, "action": action, "output": out})
                        return
                    if action == "logs":
                        ok, out = bot.diag.get_router_logs(rid)
                        bot.storage.log_audit(0, rid, "api:logs", ok, "ok" if ok else out[:120])
                        self._send(200, {"ok": ok, "action": action, "output": out})
                        return
                    if action == "auto_repair":
                        ok, out = bot.diag.auto_repair(rid)
                        bot.storage.log_audit(0, rid, "api:auto_repair", ok, out[:200])
                        self._send(200, {"ok": ok, "action": action, "output": out})
                        return
                    if action in ("podkop_restart", "routing_restart"):
                        ok, out = bot.diag.repair_podkop(rid)
                        bot.storage.log_audit(0, rid, "api:routing_restart", ok, out[:200])
                        self._send(200, {"ok": ok, "action": action, "output": out})
                        return
                    if action == "list_update":
                        ok, out = bot.diag.update_lists(rid)
                        bot.storage.log_audit(0, rid, "api:list_update", ok, out[:200])
                        self._send(200, {"ok": ok, "action": action, "output": out})
                        return
                    if action == "proxy_nodes":
                        ok, out = bot.diag.get_proxy_nodes(rid)
                        self._send(200, {"ok": ok, "action": action, "output": out})
                        return
                    if action == "proxy_switch":
                        grp_n = str(body.get("group") or "").strip()
                        nd_n = str(body.get("node") or "").strip()
                        ok, out = bot.diag.switch_proxy_node(rid, grp_n, nd_n)
                        bot.storage.log_audit(0, rid, "api:proxy_switch", ok, f"{grp_n}->{nd_n}"[:200])
                        self._send(200, {"ok": ok, "action": action, "output": out})
                        return
                    if action == "route_check":
                        dom = str(body.get("domain") or "").strip()
                        ok, out = bot.diag.check_domain_route(rid, dom)
                        self._send(200, {"ok": ok, "action": action, "output": out})
                        return
                    if action == "global_check":
                        ok, out = bot.diag.get_global_check(rid)
                        self._send(200, {"ok": ok, "action": action, "output": out})
                        return
                    if action == "dns_restart":
                        ok, out = bot.diag.repair_dns(rid)
                        bot.storage.log_audit(0, rid, "api:dns_restart", ok, out[:200])
                        self._send(200, {"ok": ok, "action": action, "output": out})
                        return
                    if action == "split5g":
                        ok, out = bot.diag.repair_split5g(rid)
                        bot.storage.log_audit(0, rid, "api:split5g", ok, out[:200])
                        self._send(200, {"ok": ok, "action": action, "output": out})
                        return
                    if action == "reboot":
                        ok, out = bot.diag.reboot_router(rid)
                        bot.storage.log_audit(0, rid, "api:reboot", ok, out[:200])
                        self._send(200, {"ok": ok, "action": action, "output": out})
                        return
                    self._send(400, {"ok": False, "error": f"unsupported action: {action}"})
                    return

                # 5b. POST /api/v1/routers/{router_id}/backup
                m_bkp = re.fullmatch(r"/api/v1/routers/([^/]+)/backup", self.path)
                if m_bkp:
                    rid = urllib.parse.unquote(m_bkp[1])
                    if not is_valid_router_id(rid) or rid not in bot.inventory.list_routers():
                        self._send(404, {"ok": False, "error": "router not found"})
                        return
                    ok, fp, summ = bot.diag.backup_router(rid, bot.cfg.data_dir / "backups")
                    bot.storage.log_audit(0, rid, "api:backup", ok, summ[:200])
                    if not ok or not fp:
                        self._send(500, {"ok": False, "error": summ})
                        return
                    self._send(
                        200,
                        {
                            "ok": True,
                            "router_id": rid,
                            "filename": fp.name,
                            "size_bytes": fp.stat().st_size,
                            "summary": summ,
                        },
                    )
                    return

                # 6. POST /api/v1/notify
                if self.path == "/api/v1/notify":
                    rid = str(body.get("router_id") or "").strip()
                    text = str(body.get("text") or "").strip()
                    if not is_valid_router_id(rid) or not text:
                        self._send(400, {"ok": False, "error": "router_id and text are required"})
                        return
                    owners = bot.storage.get_router_owners(rid)
                    sent = 0
                    for oid in owners:
                        if bot.tg.send_msg(oid, html.escape(text), reply_markup=bot.user_menu_kb(rid, uid=oid)).get("ok"):
                            sent += 1
                    self._send(200, {"ok": True, "sent": sent, "total_owners": len(owners)})
                    return

                m_bk = re.fullmatch(r"/api/v1/routers/([^/]+)/backups/latest", self.path)
                if m_bk:
                    rid = urllib.parse.unquote(m_bk[1])
                    if not is_valid_router_id(rid):
                        self._send(400, {"ok": False, "error": "invalid router_id"})
                        return
                    fp = bot.diag.get_latest_backup(rid, bot.cfg.data_dir / "backups")
                    if not fp or not fp.exists():
                        self._send(404, {"ok": False, "error": "no backup found for router"})
                        return
                    data = fp.read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/gzip")
                    self.send_header("Content-Disposition", f'attachment; filename="{fp.name}"')
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(data)
                    return

                self._send(404, {"ok": False, "error": "not found"})

        return IntegrationHandler

    def start(self) -> tuple[str, int]:
        self._server = ThreadingHTTPServer((self.host, self.port), self._make_handler())
        actual_host, actual_port = self._server.server_address[:2]
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        log.info("Integration API listening on http://%s:%d", actual_host, actual_port)
        return str(actual_host), int(actual_port)

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
