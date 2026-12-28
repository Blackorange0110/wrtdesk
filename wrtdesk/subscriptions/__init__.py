"""Subscription provider (Subscription-Userinfo HTTP header + external sync API)."""
from __future__ import annotations

from dataclasses import dataclass

from ..config import AppConfig
from ..i18n import tr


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
            return SubInfo(ok=False, provider=pname, client_name=client_name, error=tr("Провайдер '{name}' не включён", name=pname))
        return prov.fetch(sub_ref, client_name=client_name)


def build_subscriptions(cfg: AppConfig) -> SubscriptionManager:
    from .http_header import HttpHeaderSubProvider

    sub_cfg = cfg.raw.get("subscriptions", {})
    default_provider = str(sub_cfg.get("default_provider") or "http_header").lower()
    providers: dict[str, BaseSubProvider] = {}

    hh = sub_cfg.get("http_header", {})
    if hh.get("enabled", True):
        providers["http_header"] = HttpHeaderSubProvider(
            url_template=str(hh.get("url_template") or ""),
            user_agent=str(hh.get("user_agent") or "v2rayN/7.0"),
            timeout=float(hh.get("timeout_sec", 6)),
        )

    return SubscriptionManager(providers, default_provider)
