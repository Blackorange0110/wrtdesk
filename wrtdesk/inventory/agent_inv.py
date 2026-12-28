"""Native WrtDesk Agent inventory provider (reads managed_routers from bot.db, zero OWRT Hub dependency)."""
from __future__ import annotations

import json
import time

from ..config import is_valid_router_id
from ..i18n import tr
from ..storage import Storage
from . import BaseInventoryProvider, RouterRecord


class AgentInventory(BaseInventoryProvider):
    name = "agent"

    def __init__(self, *, storage: Storage, online_ttl_sec: int = 300, default_key: str = ""):
        self.storage = storage
        self.online_ttl_sec = online_ttl_sec
        self.default_key = default_key

    def list_routers(self) -> dict[str, RouterRecord]:
        now = int(time.time())
        res: dict[str, RouterRecord] = {}
        for row in self.storage.list_managed_routers():
            rid = str(row["id"])
            if not is_valid_router_id(rid):
                continue
            try:
                st = json.loads(row["status_json"] or "{}")
            except Exception:
                st = {}
            seen = int(row["last_seen"] or 0)
            age_s = max(0, now - seen) if seen else 999999
            res[rid] = RouterRecord(
                id=rid,
                name=str(row["name"] or rid),
                source="agent",
                host=str(row["ssh_host"] or "127.0.0.1"),
                port=int(row["ssh_port"] or 22),
                user=str(row["ssh_user"] or "root"),
                ssh_key=self.default_key,
                last_seen=seen,
                age_s=age_s,
                online=age_s < self.online_ttl_sec,
                model=str(row["model"] or "OpenWrt"),
                release=str(row["release"] or "—"),
                uptime=int(row["uptime"] or 0),
                temp=str(row["temp"] or "—"),
                routing=dict(st.get("routing") or ({"engine": "podkop", "up": bool((st.get("podkop") or {}).get("singbox_up"))} if st.get("podkop") else {})),
                podkop=dict(st.get("podkop") or {}),
                tailscale=dict(st.get("tailscale") or {}),
                health=dict(st.get("health") or {}),
            )
        return res

    def healthcheck(self) -> tuple[bool, str]:
        items = self.list_routers()
        return True, tr("agent OK ({count} роутеров)", count=len(items))
