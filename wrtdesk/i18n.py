"""Zero-dependency i18n for WrtDesk.

Russian source strings are the translation keys. English translations live in
``wrtdesk/locales/en/*.json`` (one flat ``{"ru": "en"}`` object per module; all
files are merged). Usage::

    from wrtdesk.i18n import tr
    tr("Роутер {rid} оффлайн", rid=router_id)

The active language is instance-wide: ``language: ru|en`` in ``config.yaml``
(env ``WRTDESK_LANG`` overrides). Missing translations fall back to Russian.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

SUPPORTED = ("ru", "en")
DEFAULT_LANG = "ru"
_LOCALES_DIR = Path(__file__).resolve().parent / "locales"

_lang = DEFAULT_LANG
_catalogs: dict[str, dict[str, str]] = {}


def normalize_lang(value: Any) -> str:
    v = str(value or "").strip().lower().replace("_", "-").split("-")[0]
    return v if v in SUPPORTED else DEFAULT_LANG


def load_catalog(lang: str) -> dict[str, str]:
    lang = normalize_lang(lang)
    if lang in _catalogs:
        return _catalogs[lang]
    merged: dict[str, str] = {}
    d = _LOCALES_DIR / lang
    if lang != DEFAULT_LANG and d.is_dir():
        for p in sorted(d.glob("*.json")):
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                merged.update({str(k): str(v) for k, v in data.items()})
    _catalogs[lang] = merged
    return merged


def set_language(lang: Any) -> str:
    global _lang
    _lang = normalize_lang(lang)
    load_catalog(_lang)
    return _lang


def get_language() -> str:
    return _lang


def tr(text: str, /, **kwargs: Any) -> str:
    """Translate a Russian source string into the active language and format it."""
    s = text
    if _lang != DEFAULT_LANG:
        s = load_catalog(_lang).get(text, text)
    return s.format(**kwargs) if kwargs else s


def tr_lang(lang: str, text: str, /, **kwargs: Any) -> str:
    """Translate into an explicit language regardless of the active one."""
    lang = normalize_lang(lang)
    s = text if lang == DEFAULT_LANG else load_catalog(lang).get(text, text)
    return s.format(**kwargs) if kwargs else s
