"""Standalone routers.yaml inventory provider (works without OWRT Hub)."""
from __future__ import annotations

from pathlib import Path

import yaml

from ..config import is_valid_router_id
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
        data = yaml.safe_load(self.yaml_path.read_text(encoding="utf-8")) or {}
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
                online=True,
                model=str(item.get("model") or "OpenWrt"),
                sub_provider=str(item.get("sub_provider") or ""),
                sub_ref=str(item.get("sub_ref") or ""),
                client_name=str(item.get("client_name") or ""),
                tags=[str(t) for t in (item.get("tags") or [])],
            )
        return res

    def healthcheck(self) -> tuple[bool, str]:
        if not self.yaml_path.exists():
            return False, f"routers.yaml не найден: {self.yaml_path}"
        try:
            items = self.list_routers()
            return True, f"routers.yaml OK ({len(items)} роутеров)"
        except Exception as e:
            return False, f"routers.yaml ошибка парсинга: {e}"
