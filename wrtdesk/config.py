"""Configuration loader for WrtDesk (config.yaml + .env + messages.yaml)."""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from datetime import timedelta, timezone
from pathlib import Path
from typing import Any

from .i18n import normalize_lang, set_language, tr

try:
    import yaml  # type: ignore
except ImportError:
    yaml = None


def _load_structured(path: Path) -> Any:
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        return json.loads(text)
    if yaml is not None:
        return yaml.safe_load(text)
    try:
        return json.loads(text)
    except Exception as e:
        raise RuntimeError(f"Install PyYAML or use .json format to read {path.name}") from e

ROUTER_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,43}$")

DEFAULT_MESSAGES: dict[str, str] = {
    "welcome_unbound": "👋 Здравствуйте! Чтобы привязать ваш роутер {brand}, перейдите по персональной ссылке от мастера.",
    "welcome_bound": "✅ Роутер <b><code>{router_id}</code></b> успешно привязан к вашему аккаунту!\n\nВыберите действие ниже:",
    "support_prompt": "✍️ Напишите вашу проблему в чат — я сразу передам её мастеру вместе с диагностикой роутера.",
    "support_forwarded": "✅ Сообщение передано мастеру. Ответ придёт прямо сюда.",
    "admin_reply_prefix": "👨‍💻 <b>Ответ мастера ({router_id}):</b>",
    "broadcast_prefix": "📢 <b>Сообщение от {brand}:</b>",
    "billing_unbound": "💳 <b>Подписка роутера <code>{router_id}</code></b>\n\nДанные о подписке не привязаны — уточните у мастера ({support_handle}).",
}


DEFAULT_MESSAGES_EN: dict[str, str] = {
    "welcome_unbound": "👋 Hello! To link your {brand} router, open the personal link you received from your technician.",
    "welcome_bound": "✅ Router <b><code>{router_id}</code></b> has been linked to your account!\n\nChoose an action below:",
    "support_prompt": "✍️ Describe your problem in the chat — I'll forward it to the technician together with router diagnostics.",
    "support_forwarded": "✅ Message sent to the technician. The reply will arrive right here.",
    "admin_reply_prefix": "👨‍💻 <b>Technician reply ({router_id}):</b>",
    "broadcast_prefix": "📢 <b>Message from {brand}:</b>",
    "billing_unbound": "💳 <b>Subscription for router <code>{router_id}</code></b>\n\nNo subscription data is linked — please ask your technician ({support_handle}).",
}


def default_messages(lang: str) -> dict[str, str]:
    return dict(DEFAULT_MESSAGES_EN if normalize_lang(lang) == "en" else DEFAULT_MESSAGES)


def is_valid_router_id(router_id: str) -> bool:
    return bool(router_id and ROUTER_ID_RE.match(router_id))


def parse_tz(spec: str) -> timezone:
    spec = (spec or "UTC+3").strip().upper()
    if spec in ("UTC", "Z"):
        return timezone.utc
    m = re.match(r"^UTC([+-])(\d{1,2})(?::?(\d{2}))?$", spec)
    if not m:
        return timezone(timedelta(hours=3))
    sign = 1 if m.group(1) == "+" else -1
    hours = int(m.group(2))
    mins = int(m.group(3) or 0)
    return timezone(timedelta(hours=sign * hours, minutes=sign * mins))


def load_dotenv(path: Path) -> dict[str, str]:
    env: dict[str, str] = {}
    if not path.exists():
        return env
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
            v = v[1:-1]
        env[k.strip()] = v
    return env


@dataclass
class AppConfig:
    raw: dict[str, Any]
    env: dict[str, str]
    messages: dict[str, str]
    data_dir: Path
    config_path: Path
    tz: timezone = field(default_factory=lambda: timezone(timedelta(hours=3)))

    @property
    def bot_token(self) -> str:
        return self.env.get("BOT_TOKEN", "")

    @property
    def agent_token(self) -> str:
        return self.env.get("WRTDESK_AGENT_TOKEN", "")

    @property
    def integration_api_token(self) -> str:
        return self.env.get("WRTDESK_INTEGRATION_TOKEN", "")

    @property
    def outbound_webhook_secret(self) -> str:
        return self.env.get("WRTDESK_WEBHOOK_SECRET", "")

    def module_enabled(self, name: str, default: bool = False) -> bool:
        mods = self.raw.get("modules")
        if isinstance(mods, dict) and name in mods:
            return bool(mods[name])
        return default

    @property
    def brand_name(self) -> str:
        return str(self.raw.get("brand", {}).get("name") or "WrtDesk")

    @property
    def support_handle(self) -> str:
        return str(self.raw.get("brand", {}).get("support_handle") or tr("мастеру"))

    @property
    def language(self) -> str:
        return normalize_lang(self.env.get("WRTDESK_LANG") or self.raw.get("language") or "ru")

    @property
    def billing_url(self) -> str:
        return str(self.raw.get("brand", {}).get("billing_url") or "").strip()

    @property
    def admin_ids(self) -> set[int]:
        tg_cfg = self.raw.get("telegram", {})
        ids = set()
        for item in tg_cfg.get("admin_ids") or []:
            try:
                ids.add(int(item))
            except (TypeError, ValueError):
                pass
        env_admins = self.env.get("ADMIN_IDS") or self.env.get("ADMIN_ID") or ""
        for part in env_admins.split(","):
            part = part.strip()
            if part.lstrip("-").isdigit():
                ids.add(int(part))
        return ids

    @property
    def config_admin_group_id(self) -> int:
        val = self.raw.get("telegram", {}).get("admin_group_id") or self.env.get("ADMIN_GROUP_ID") or 0
        try:
            return int(val)
        except (TypeError, ValueError):
            return 0

    @property
    def bind_ttl_sec(self) -> int:
        days = int(self.raw.get("telegram", {}).get("bind_ttl_days", 7))
        return max(1, days) * 86400

    @property
    def repair_cooldown_sec(self) -> int:
        return max(10, int(self.raw.get("telegram", {}).get("repair_cooldown_sec", 300)))

    @property
    def broadcast_delay_sec(self) -> float:
        ms = int(self.raw.get("telegram", {}).get("broadcast_delay_ms", 50))
        return max(0.0, ms / 1000.0)

    @property
    def db_path(self) -> Path:
        return self.data_dir / "bot.db"

    @property
    def heartbeat_path(self) -> Path:
        return self.data_dir / "heartbeat.ts"

    def msg(self, key: str, **kwargs: Any) -> str:
        tmpl = self.messages.get(key) or default_messages(self.language).get(key, "")
        ctx = {
            "brand": self.brand_name,
            "support_handle": self.support_handle,
            **kwargs,
        }
        return tmpl.format(**ctx)


def load_config(
    config_path: str | Path | None = None,
    env_path: str | Path | None = None,
    messages_path: str | Path | None = None,
    data_dir: str | Path | None = None,
) -> AppConfig:
    cfg_p = Path(config_path or os.environ.get("WRTDESK_CONFIG", "config.yaml"))
    raw: dict[str, Any] = {}
    if cfg_p.exists():
        raw = _load_structured(cfg_p) or {}

    env_p = Path(env_path or os.environ.get("WRTDESK_ENV", ".env"))
    merged_env = load_dotenv(env_p)
    for k, v in os.environ.items():
        if v != "":
            merged_env[k] = v

    lang = set_language(merged_env.get("WRTDESK_LANG") or raw.get("language") or "ru")

    msg_p = Path(messages_path or os.environ.get("WRTDESK_MESSAGES", "messages.yaml"))
    msgs = default_messages(lang)
    if msg_p.exists():
        loaded = _load_structured(msg_p) or {}
        if isinstance(loaded, dict):
            msgs.update({str(k): str(v) for k, v in loaded.items()})

    d_dir = Path(data_dir or os.environ.get("WRTDESK_DATA_DIR", "data"))
    d_dir.mkdir(parents=True, exist_ok=True)

    return AppConfig(
        raw=raw,
        env=merged_env,
        messages=msgs,
        data_dir=d_dir,
        config_path=cfg_p,
        tz=parse_tz(str(raw.get("timezone", "UTC+3"))),
    )
