"""Read-only SQLite provider for OWRT Hub hub.db (?mode=ro)."""
from __future__ import annotations

from contextlib import closing
import json
import os
import sqlite3
import time

from ..config import is_valid_router_id
from . import BaseInventoryProvider, RouterRecord


class HubDbInventory(BaseInventoryProvider):
    name = "hub_db"

    def __init__(
        self,
        *,
        db_path: str,
        online_ttl_sec: int = 300,
        default_user: str = "root",
        default_host: str = "127.0.0.1",
        default_key: str = "",
    ):
        self.db_path = db_path
        self.online_ttl_sec = online_ttl_sec
        self.default_user = default_user
        self.default_host = default_host
        self.default_key = default_key

    def list_routers(self) -> dict[str, RouterRecord]:
        if not os.path.exists(self.db_path):
            return {}
        res: dict[str, RouterRecord] = {}
        with closing(sqlite3.connect(f"file:{self.db_path}?mode=ro", uri=True, timeout=5.0)) as con:
            cols = {r[1] for r in con.execute("PRAGMA table_info(routers)").fetchall()}
            select_custom = "custom_name" if "custom_name" in cols else "'' AS custom_name"
            select_host = "ssh_host" if "ssh_host" in cols else "'127.0.0.1' AS ssh_host"
            rows = con.execute(
                f"SELECT id, name, {select_custom}, {select_host}, ssh_entry_port, last_seen, status_json "
                f"FROM routers WHERE deleted_at = 0 OR deleted_at IS NULL"
            ).fetchall()
        now = time.time()
        for rid, name, custom_name, ssh_host, port, seen, sj in rows:
            if not is_valid_router_id(str(rid or "")):
                continue
            try:
                st = json.loads(sj or "{}")
            except Exception:
                st = {}
            age = int(now - seen) if seen else 999999
            res[rid] = RouterRecord(
                id=rid,
                name=str(custom_name or name or rid),
                source="hub_db",
                host=str(ssh_host or self.default_host),
                port=int(port or 22),
                user=self.default_user,
                ssh_key=self.default_key,
                last_seen=int(seen or 0),
                age_s=age,
                online=age < self.online_ttl_sec,
                model=str(st.get("model", "—")),
                release=str(st.get("release", "—")),
                uptime=int(st.get("uptime", 0) or 0),
                temp=str(st.get("temperature", "—")),
                podkop=dict(st.get("podkop") or {}),
                tailscale=dict(st.get("tailscale") or {}),
                health=dict(st.get("health") or {}),
            )
        return res

    def healthcheck(self) -> tuple[bool, str]:
        if not os.path.exists(self.db_path):
            return False, f"hub_db не найден: {self.db_path}"
        try:
            items = self.list_routers()
            return True, f"hub_db OK ({len(items)} роутеров)"
        except Exception as e:
            return False, f"hub_db ошибка чтения: {e}"
