"""OWRT Hub local REST API inventory and action proxy (/api/bot/*)."""
from __future__ import annotations

import time
import urllib.parse
from typing import Any

from ..config import is_valid_router_id
from ..http_client import HttpClient
from . import BaseInventoryProvider, RouterRecord


class HubApiInventory(BaseInventoryProvider):
    name = "hub_api"

    def __init__(
        self,
        *,
        base_url: str,
        api_token: str,
        timeout: float = 15.0,
        default_user: str = "root",
        default_host: str = "127.0.0.1",
        default_key: str = "",
    ):
        self.base_url = base_url.rstrip("/")
        self.api_token = api_token
        self.timeout = timeout
        self.default_user = default_user
        self.default_host = default_host
        self.default_key = default_key
        self.http = HttpClient(verify_tls=False)

    def _headers(self) -> dict[str, str]:
        h = {"Accept": "application/json"}
        if self.api_token:
            h["Authorization"] = f"Bearer {self.api_token}"
        return h

    def list_routers(self) -> dict[str, RouterRecord]:
        resp = self.http.request("GET", f"{self.base_url}/api/bot/fleet", headers=self._headers(), timeout=self.timeout)
        if resp.status != 200:
            raise RuntimeError(f"Hub API /api/bot/fleet returned HTTP {resp.status}")
        data = resp.json()
        now = int(time.time())
        result: dict[str, RouterRecord] = {}
        for item in data.get("routers") or []:
            rid = str(item.get("id") or "")
            if not is_valid_router_id(rid):
                continue
            last_seen = int(item.get("last_seen") or 0)
            age_s = int(item.get("age_s") if item.get("age_s") is not None else (now - last_seen if last_seen else 999999))
            result[rid] = RouterRecord(
                id=rid,
                name=str(item.get("custom_name") or item.get("name") or rid),
                source="hub_api",
                host=str(item.get("ssh_host") or self.default_host),
                port=int(item.get("ssh_entry_port") or item.get("ssh_port") or 22),
                user=self.default_user,
                ssh_key=self.default_key,
                last_seen=last_seen,
                age_s=age_s,
                online=bool(item.get("online", age_s < 300)),
                model=str(item.get("model") or "—"),
                release=str(item.get("release") or "—"),
                uptime=int(item.get("uptime") or 0),
                temp=str(item.get("temp") or "—"),
                podkop=dict(item.get("podkop") or {}),
                tailscale=dict(item.get("tailscale") or {}),
                health=dict(item.get("health") or {}),
            )
        return result

    def run_action(self, router_id: str, action: str, params: dict[str, Any] | None = None) -> tuple[bool, str]:
        if not is_valid_router_id(router_id):
            return False, "Некорректный ID роутера"
        url = f"{self.base_url}/api/bot/routers/{urllib.parse.quote(router_id, safe='')}/action"
        resp = self.http.request(
            "POST",
            url,
            headers=self._headers(),
            json_body={"action": action, "params": params or {}},
            timeout=max(self.timeout, 45.0),
        )
        try:
            data = resp.json()
        except Exception:
            return False, f"HTTP {resp.status}: {resp.text[:200]}"
        if resp.status == 200 and data.get("ok"):
            return True, str(data.get("output") or "")
        return False, str(data.get("error") or data.get("output") or f"HTTP {resp.status}")

    def healthcheck(self) -> tuple[bool, str]:
        try:
            items = self.list_routers()
            return True, f"hub_api OK ({len(items)} роутеров)"
        except Exception as e:
            return False, f"hub_api недоступен: {e}"
