"""Open-source edition feature flags (zero external crypto dependencies)."""
from __future__ import annotations

from dataclasses import dataclass, field

ALL_FEATURES = {
    "core",
    "agent",
    "yaml",
    "hub",
    "http_header",
    "3xui",
    "remnawave",
    "broadcast",
    "whitelabel",
    "integration_api",
}


@dataclass
class LicenseStatus:
    tier: str = "oss"
    max_routers: int = 10000
    features: set[str] = field(default_factory=lambda: set(ALL_FEATURES))
    valid: bool = True
    updates_until: str = ""
    updates_expired: bool = False
    customer: str = "Open Source (MIT)"
    bot_id: int = 0
    reason: str = "MIT Open Source"

    def has_feature(self, name: str) -> bool:
        return name in self.features


def verify_license(*_: object, **__: object) -> LicenseStatus:
    """Open-source core has no artificial router caps or cloud lock-in."""
    return LicenseStatus()
