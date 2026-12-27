"""Inventory providers (OWRT Hub API, OWRT Hub SQLite ro, routers.yaml, Composite)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..config import AppConfig
from ..license import LicenseStatus


@dataclass
class RouterRecord:
    id: str
    name: str
    source: str  # hub_api | hub_db | yaml
    host: str = "127.0.0.1"
    port: int = 22
    user: str = "root"
    ssh_key: str = ""
    last_seen: int = 0
    age_s: int = 0
    online: bool = True
    model: str = "—"
    release: str = "—"
    uptime: int = 0
    temp: str = "—"
    podkop: dict[str, Any] = field(default_factory=dict)
    tailscale: dict[str, Any] = field(default_factory=dict)
    health: dict[str, Any] = field(default_factory=dict)
    sub_provider: str = ""
    sub_ref: str = ""
    client_name: str = ""
    tags: list[str] = field(default_factory=list)


class BaseInventoryProvider:
    name: str = "base"

    def list_routers(self) -> dict[str, RouterRecord]:
        raise NotImplementedError

    def healthcheck(self) -> tuple[bool, str]:
        raise NotImplementedError


class CompositeInventory:
    """Combines enabled inventory providers and applies license router cap."""

    def __init__(self, providers: list[BaseInventoryProvider], license_status: LicenseStatus):
        self.providers = providers
        self.license_status = license_status
        self.last_truncated: int = 0

    def list_routers(self, *, enforce_limit: bool = True) -> dict[str, RouterRecord]:
        merged: dict[str, RouterRecord] = {}
        for p in self.providers:
            try:
                items = p.list_routers()
            except Exception:
                continue
            for rid, rec in items.items():
                if rid not in merged:
                    merged[rid] = rec
        if enforce_limit and len(merged) > self.license_status.max_routers:
            ordered = sorted(merged.keys())
            self.last_truncated = len(ordered) - self.license_status.max_routers
            return {k: merged[k] for k in ordered[: self.license_status.max_routers]}
        self.last_truncated = 0
        return merged

    def get_router(self, router_id: str) -> RouterRecord | None:
        return self.list_routers().get(router_id)


def build_inventory(cfg: AppConfig, lic: LicenseStatus, *, storage: Any = None) -> CompositeInventory:
    from .agent_inv import AgentInventory
    from .hub_api import HubApiInventory
    from .hub_db import HubDbInventory
    from .yaml_inv import YamlInventory

    inv_cfg = cfg.raw.get("inventory", {})
    mode = str(inv_cfg.get("mode") or "composite").lower()
    ssh_cfg = cfg.raw.get("ssh", {})
    default_user = str(ssh_cfg.get("default_user") or "root")
    default_host = str(ssh_cfg.get("default_host") or "127.0.0.1")
    default_key = str(ssh_cfg.get("default_key") or "")

    providers: list[BaseInventoryProvider] = []

    if mode in ("agent", "composite") and storage is not None and lic.has_feature("agent"):
        ag = inv_cfg.get("agent", {})
        if mode == "agent" or ag.get("enabled", True):
            providers.append(
                AgentInventory(
                    storage=storage,
                    online_ttl_sec=int(ag.get("online_ttl_sec", 300)),
                    default_key=default_key,
                )
            )

    if mode in ("hub_api", "composite") and lic.has_feature("hub"):
        ha = inv_cfg.get("hub_api", {})
        if mode == "hub_api" or ha.get("enabled", False):
            providers.append(
                HubApiInventory(
                    base_url=str(ha.get("base_url") or "http://127.0.0.1:8080"),
                    api_token=cfg.hub_api_token,
                    timeout=float(ha.get("timeout_sec", 15)),
                    default_user=default_user,
                    default_host=default_host,
                    default_key=default_key,
                )
            )

    if mode in ("hub_db", "composite") and lic.has_feature("hub"):
        hd = inv_cfg.get("hub_db", {})
        if mode == "hub_db" or hd.get("enabled", False):
            providers.append(
                HubDbInventory(
                    db_path=str(hd.get("path") or "/var/lib/owrt-remote/hub.db"),
                    online_ttl_sec=int(hd.get("online_ttl_sec", 300)),
                    default_user=default_user,
                    default_host=default_host,
                    default_key=default_key,
                )
            )

    if mode in ("yaml", "composite") and lic.has_feature("yaml"):
        yc = inv_cfg.get("yaml", {})
        if mode == "yaml" or yc.get("enabled", False):
            providers.append(
                YamlInventory(
                    yaml_path=str(yc.get("path") or "routers.yaml"),
                    default_user=default_user,
                    default_key=default_key,
                )
            )

    return CompositeInventory(providers, lic)
