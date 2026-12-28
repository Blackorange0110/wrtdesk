"""Standalone routers.yaml inventory provider (works without OWRT Hub)."""
from __future__ import annotations

from pathlib import Path

from ..config import _load_structured, is_valid_router_id
from ..i18n import tr
from . import BaseInventoryProvider, RouterRecord


class YamlInventory(BaseInventoryProvider):
    name = "yaml"

    def __init__(self, *, yaml_path: str, default_user: str = "root", default_key: str = ""):
        self.yaml_path = Path(yaml_path)
        self.default_user = default_user
        self.default_key = default_key

    def list_routers(self) -> dict[str, RouterRecord]:
        if not self.yaml_path.exists():
            return {}
        data = _load_structured(self.yaml_path) or {}
        res: dict[str, RouterRecord] = {}
        for item in data.get("routers") or []:
            if not isinstance(item, dict):
                continue
            rid = str(item.get("id") or "").strip()
            if not is_valid_router_id(rid):
                continue
            res[rid] = RouterRecord(
                id=rid,
                name=str(item.get("name") or rid),
                source="yaml",
                host=str(item.get("host") or "127.0.0.1"),
                port=int(item.get("port") or 22),
                user=str(item.get("user") or self.default_user),
                ssh_key=str(item.get("ssh_key") or self.default_key),
                last_seen=int(item.get("last_seen") or 0),
                age_s=int(item.get("age_s") or 0),
                online=bool(item.get("online", True)),
                model=str(item.get("model") or "OpenWrt"),
                release=str(item.get("release") or "—"),
                uptime=int(item.get("uptime") or 0),
                temp=str(item.get("temp") or "—"),
                podkop=dict(item.get("podkop") or {}),
                tailscale=dict(item.get("tailscale") or {}),
                health=dict(item.get("health") or {}),
                sub_provider=str(item.get("sub_provider") or ""),
                sub_ref=str(item.get("sub_ref") or ""),
                client_name=str(item.get("client_name") or ""),
                tags=[str(t) for t in (item.get("tags") or [])],
            )
        return res

    def healthcheck(self) -> tuple[bool, str]:
        if not self.yaml_path.exists():
            return False, tr("routers.yaml не найден: {path}", path=self.yaml_path)
        try:
            items = self.list_routers()
            return True, tr("routers.yaml OK ({count} роутеров)", count=len(items))
        except Exception as e:
            return False, tr("routers.yaml ошибка парсинга: {err}", err=e)
