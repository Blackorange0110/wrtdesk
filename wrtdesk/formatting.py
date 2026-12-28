"""Pure formatting and validation helpers for WrtDesk."""
from __future__ import annotations

import re

from .i18n import tr

SSH_PUBKEY_RE = re.compile(
    r"^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp256)\s+[A-Za-z0-9+/=]{20,2048}(?:\s+[A-Za-z0-9._@:-]{1,64})?$"
)


def fmt_uptime(sec: int) -> str:
    if not sec:
        return "—"
    d, rem = divmod(int(sec), 86400)
    h, rem = divmod(rem, 3600)
    m = rem // 60
    if d:
        return tr("{d} дн. {h} ч.", d=d, h=h)
    if h:
        return tr("{h} ч. {m} мин.", h=h, m=m)
    return tr("{m} мин.", m=m)


def fmt_age(sec: int) -> str:
    if sec <= 0 or sec >= 999990:
        return tr("давно")
    d, rem = divmod(int(sec), 86400)
    h, rem = divmod(rem, 3600)
    m = rem // 60
    if d:
        return tr("{d} дн.", d=d)
    if h:
        return tr("{h} ч.", h=h)
    return tr("{m} мин.", m=max(1, m))


def _short_label(text: str, limit: int = 20) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _friendly_latency(raw: str) -> tuple[bool, str]:
    """Convert curl '200/0.529443s' into human-friendly ('отлично · 0.5 сек')."""
    if "/" not in raw:
        return False, tr("нет ответа")
    code, t_str = raw.split("/", 1)
    ok = code.startswith("200")
    try:
        sec = float(t_str.rstrip("s"))
        sec_txt = tr("{sec:.1f} сек", sec=sec)
    except ValueError:
        sec_txt = t_str
    if ok:
        quality = tr("отлично") if sec_txt.startswith(("0.", "1.")) else tr("медленно")
        return True, f"{quality} · {sec_txt}"
    if code == "000":
        return False, tr("нет ответа")
    return False, tr("ошибка {code}", code=code)
