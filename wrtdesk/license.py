"""Offline Ed25519 licensing with Perpetual Fallback (no cloud kill-switch)."""
from __future__ import annotations

import base64
import json
import os
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from nacl.exceptions import BadSignatureError
from nacl.signing import SigningKey, VerifyKey

PREFIX = "WRTDESK"

TIER_DEFAULTS: dict[str, dict[str, Any]] = {
    "demo": {
        "max_routers": 5,
        "features": {"core", "yaml", "hub", "http_header"},
    },
    "starter": {
        "max_routers": 20,
        "features": {"core", "yaml", "hub", "http_header"},
    },
    "pro": {
        "max_routers": 100,
        "features": {"core", "yaml", "hub", "http_header", "3xui", "remnawave", "broadcast", "whitelabel"},
    },
    "fleet": {
        "max_routers": 500,
        "features": {"core", "yaml", "hub", "http_header", "3xui", "remnawave", "broadcast", "whitelabel"},
    },
}

# Замените на ваш публичный ключ после `botctl keygen` (приватный ключ хранится строго вне репозитория).
DEFAULT_PUBLIC_KEY_B64 = ""


def _b64e(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64d(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


@dataclass
class LicenseStatus:
    tier: str = "demo"
    max_routers: int = 5
    features: set[str] = field(default_factory=lambda: set(TIER_DEFAULTS["demo"]["features"]))
    valid: bool = False
    updates_until: str = ""
    updates_expired: bool = False
    customer: str = ""
    bot_id: int = 0
    reason: str = "demo mode (no license key)"

    def has_feature(self, name: str) -> bool:
        return name in self.features


def generate_keypair() -> tuple[str, str]:
    """Return (private_key_b64, public_key_b64)."""
    sk = SigningKey.generate()
    return _b64e(bytes(sk)), _b64e(bytes(sk.verify_key))


def issue_license(
    private_key_b64: str,
    *,
    tier: str,
    customer: str,
    bot_id: int = 0,
    max_routers: int | None = None,
    updates_until: str = "",
    features: list[str] | None = None,
) -> str:
    tier = tier.lower().strip()
    if tier not in TIER_DEFAULTS:
        raise ValueError(f"Unknown tier: {tier}")
    sk = SigningKey(_b64d(private_key_b64))
    defaults = TIER_DEFAULTS[tier]
    payload: dict[str, Any] = {
        "v": 1,
        "tier": tier,
        "customer": customer,
        "bot_id": int(bot_id),
        "max_routers": int(max_routers if max_routers is not None else defaults["max_routers"]),
        "features": sorted(features if features is not None else defaults["features"]),
        "updates_until": updates_until,
    }
    payload_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    sig = sk.sign(payload_bytes).signature
    return f"{PREFIX}.{_b64e(payload_bytes)}.{_b64e(sig)}"


def verify_license(
    license_key: str,
    *,
    expected_bot_id: int = 0,
    public_key_b64: str | None = None,
    today: date | None = None,
) -> LicenseStatus:
    if not license_key or not license_key.strip():
        return LicenseStatus()

    pub = (public_key_b64 if public_key_b64 is not None else os.environ.get("WRTDESK_LICENSE_PUBKEY") or DEFAULT_PUBLIC_KEY_B64).strip()
    if not pub:
        return LicenseStatus(reason="license public key not configured (fallback to demo)")

    parts = license_key.strip().split(".")
    if len(parts) != 3 or parts[0] != PREFIX:
        return LicenseStatus(reason="invalid license format")

    try:
        payload_bytes = _b64d(parts[1])
        sig = _b64d(parts[2])
        vk = VerifyKey(_b64d(pub))
        vk.verify(payload_bytes, sig)
        payload = json.loads(payload_bytes.decode("utf-8"))
    except (BadSignatureError, ValueError, json.JSONDecodeError) as e:
        return LicenseStatus(reason=f"signature check failed: {e}")

    lic_bot_id = int(payload.get("bot_id") or 0)
    if lic_bot_id and expected_bot_id and lic_bot_id != expected_bot_id:
        return LicenseStatus(reason=f"license bound to bot_id={lic_bot_id}, current={expected_bot_id}")

    tier = str(payload.get("tier") or "starter").lower()
    defaults = TIER_DEFAULTS.get(tier, TIER_DEFAULTS["starter"])
    max_routers = int(payload.get("max_routers") or defaults["max_routers"])
    feats = set(payload.get("features") or defaults["features"])
    updates_until = str(payload.get("updates_until") or "")
    updates_expired = False
    if updates_until:
        try:
            exp_date = date.fromisoformat(updates_until)
            updates_expired = (today or date.today()) > exp_date
        except ValueError:
            pass

    return LicenseStatus(
        tier=tier,
        max_routers=max_routers,
        features=feats,
        valid=True,
        updates_until=updates_until,
        updates_expired=updates_expired,
        customer=str(payload.get("customer") or ""),
        bot_id=lic_bot_id,
        reason="ok (updates expired, perpetual fallback active)" if updates_expired else "ok",
    )
