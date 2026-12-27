"""Subscription providers (Subscription-Userinfo HTTP, 3x-ui, Remnawave)."""
from __future__ import annotations

from dataclasses import dataclass

from ..config import AppConfig
from ..license import LicenseStatus


@dataclass
class SubInfo:
    ok: bool
    provider: str
    client_name: str = ""
    upload_bytes: int = 0
    download_bytes: int = 0
    total_bytes: int = 0
    expire_ts: int = 0  # Unix seconds; 0 = unlimited
    enabled: bool = True
    last_sub_request: str = ""
    error: str = ""


class BaseSubProvider:
    name: str = "base"

    def fetch(self, sub_ref: str, client_name: str = "") -> SubInfo:
        raise NotImplementedError

    def healthcheck(self) -> tuple[bool, str]:
        raise NotImplementedError


class SubscriptionManager:
    def __init__(self, providers: dict[str, BaseSubProvider], default_provider: str):
        self.providers = providers
        self.default_provider = default_provider

    def fetch(self, sub_ref: str, *, provider: str = "", client_name: str = "") -> SubInfo:
        pname = (provider or self.default_provider or "http_header").lower()
        prov = self.providers.get(pname)
        if not prov:
            return SubInfo(ok=False, provider=pname, client_name=client_name, error=f"Провайдер '{pname}' не включён или недоступен на текущем тарифе")
        return prov.fetch(sub_ref, client_name=client_name)


def build_subscriptions(cfg: AppConfig, lic: LicenseStatus) -> SubscriptionManager:
    from .http_header import HttpHeaderSubProvider
    from .panel_3xui import Panel3xuiProvider
    from .panel_remnawave import PanelRemnawaveProvider

    sub_cfg = cfg.raw.get("subscriptions", {})
    default_provider = str(sub_cfg.get("default_provider") or "http_header").lower()
    providers: dict[str, BaseSubProvider] = {}

    hh = sub_cfg.get("http_header", {})
    if hh.get("enabled", True) and lic.has_feature("http_header"):
        providers["http_header"] = HttpHeaderSubProvider(
            url_template=str(hh.get("url_template") or ""),
            user_agent=str(hh.get("user_agent") or "v2rayN/7.0"),
            timeout=float(hh.get("timeout_sec", 6)),
        )

    p3 = sub_cfg.get("panel_3xui", {})
    if p3.get("enabled", False) and lic.has_feature("3xui") and p3.get("base_url"):
        providers["3xui"] = Panel3xuiProvider(
            base_url=str(p3.get("base_url")),
            web_base_path=str(p3.get("web_base_path") or ""),
            username=cfg.env.get("PANEL_3XUI_USERNAME", ""),
            password=cfg.env.get("PANEL_3XUI_PASSWORD", ""),
            api_variant=str(p3.get("api_variant") or "v3"),
            timeout=float(p3.get("timeout_sec", 8)),
            verify_tls=bool(p3.get("verify_tls", True)),
        )

    rw = sub_cfg.get("remnawave", {})
    if rw.get("enabled", False) and lic.has_feature("remnawave") and rw.get("base_url"):
        providers["remnawave"] = PanelRemnawaveProvider(
            base_url=str(rw.get("base_url")),
            api_token=cfg.env.get("REMNAWAVE_API_TOKEN", ""),
            timeout=float(rw.get("timeout_sec", 8)),
            verify_tls=bool(rw.get("verify_tls", True)),
        )

    return SubscriptionManager(providers, default_provider)
