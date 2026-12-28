"""Core WrtDesk Telegram bot runtime, user-friendly menus, handlers and monitor loop."""
from __future__ import annotations

import html
import logging
import re
import secrets
import shlex
import signal
import threading
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import __version__
from .config import AppConfig, is_valid_router_id
from .diagnostics import DiagnosticEngine, format_diag_report
from .formatting import SSH_PUBKEY_RE, _friendly_latency, _short_label, fmt_age, fmt_uptime
from .http_client import HttpClient
from .i18n import tr
from .integrations.api import IntegrationApiServer, WebhookDispatcher
from .inventory import CompositeInventory, RouterRecord, build_inventory
from .storage import Storage
from .subscriptions import SubInfo, SubscriptionManager, build_subscriptions
from .telegram_api import TelegramClient

log = logging.getLogger("wrtdesk.bot")


class WrtDeskBot:
    def __init__(self, cfg: AppConfig, *, tg_client: TelegramClient | None = None):
        self.cfg = cfg
        self.storage = Storage(cfg.db_path)
        if cfg.config_admin_group_id and not self.storage.get_setting("admin_group_id"):
            self.storage.set_setting("admin_group_id", str(cfg.config_admin_group_id))
        self.tg = tg_client or TelegramClient(cfg.bot_token)
        self.inventory: CompositeInventory = build_inventory(cfg, storage=self.storage)
        self.subs: SubscriptionManager = build_subscriptions(cfg)
        self.diag = DiagnosticEngine(cfg, self.inventory)
        int_cfg = cfg.raw.get("integration", {})
        self.webhooks = WebhookDispatcher(
            url=str(int_cfg.get("outbound_webhook_url") or ""),
            secret=cfg.outbound_webhook_secret,
        )
        self.integration_api: IntegrationApiServer | None = None
        if self.integration_api_enabled:
            self.integration_api = IntegrationApiServer(
                self,
                host=str(int_cfg.get("bind_host") or "127.0.0.1"),
                port=int(int_cfg.get("bind_port") or 18090),
                token=cfg.integration_api_token,
                allowed_cidrs=int_cfg.get("allowed_cidrs"),
            )

        self._cooldowns: dict[tuple[str, str], float] = {}
        self._pending_broadcast: dict[str, tuple[str, float]] = {}
        self._pending_rebind: dict[str, tuple[str, str, float]] = {}
        self._pending_add_router: dict[int, dict[str, Any]] = {}
        self._user_active_router: dict[int, str] = {}
        self._awaiting_support: set[int] = set()
        self._stop_event = threading.Event()

    def init_identity(self) -> None:
        me = self.tg.get_me()
        if me.get("ok"):
            self.inventory = build_inventory(self.cfg, storage=self.storage)
            self.subs = build_subscriptions(self.cfg)
            self.diag = DiagnosticEngine(self.cfg, self.inventory)

    @property
    def billing_enabled(self) -> bool:
        mods = self.cfg.raw.get("modules")
        if isinstance(mods, dict) and "billing" in mods:
            return bool(mods["billing"])
        return True

    @property
    def integration_api_enabled(self) -> bool:
        return self.cfg.module_enabled("integration_api", default=False)

    def _billing_url_for(self, router_id: str) -> str:
        ext = self.storage.get_external_sub(router_id)
        if ext and ext.get("billing_url"):
            return str(ext["billing_url"]).strip()
        if self.cfg.billing_url:
            return self.cfg.billing_url.replace("{router_id}", router_id)
        return ""

    def _register_commands(self) -> None:
        user_cmds = [
            {"command": "start", "description": tr('🏠 Мой роутер')},
            {"command": "check", "description": tr('⚡ Проверить интернет')},
            {"command": "support", "description": tr('🆘 Написать мастеру')},
        ]
        self.tg.call("setMyCommands", {"commands": user_cmds})

        admin_cmds = [
            {"command": "admin", "description": tr('🎛 Панель управления')},
            {"command": "fleet", "description": tr('📡 Парк роутеров')},
        ]
        if self.billing_enabled:
            admin_cmds.append({"command": "expiring", "description": tr('⏳ Истекающие подписки')})
        admin_cmds.extend(
            [
                {"command": "bind", "description": tr('🔗 Ссылка привязки')},
                {"command": "owners", "description": tr('👥 Привязанные клиенты')},
                {"command": "broadcast", "description": tr('📢 Рассылка клиентам')},
                {"command": "modules", "description": tr('⚙️ Активные модули')},
                {"command": "start", "description": tr('🏠 Главное меню')},
            ]
        )
        for aid in self.cfg.admin_ids:
            self.tg.call("setMyCommands", {"commands": admin_cmds, "scope": {"type": "chat", "chat_id": aid}})

    def is_admin(self, uid: int) -> bool:
        return int(uid) in self.cfg.admin_ids

    def get_admin_group_id(self) -> int:
        v = self.storage.get_setting("admin_group_id", "")
        return int(v) if v.lstrip("-").isdigit() else 0

    def ensure_router_topic(self, router_id: str) -> int | None:
        grp = self.get_admin_group_id()
        if not grp:
            return None
        tid = self.storage.get_topic(router_id)
        if tid:
            return tid
        tid = self.tg.create_forum_topic(grp, f"📡 {router_id}")
        if tid:
            self.storage.set_topic(router_id, tid)
        return tid

    # ---------------- Keyboards ----------------

    def user_menu_kb(self, router_id: str, *, uid: int = 0) -> dict[str, Any]:
        rows: list[list[dict[str, Any]]] = [
            [
                {"text": tr('⚡ Проверить интернет'), "callback_data": f"u:check:{router_id}"},
                {"text": tr('🔧 Починить в 1 клик'), "callback_data": f"u:repair:{router_id}"},
            ],
        ]
        row2 = [{"text": tr('📶 Мой Wi-Fi'), "callback_data": f"u:wifi:{router_id}"}]
        if self.billing_enabled:
            row2.append({"text": tr('⏳ Подписка и оплата'), "callback_data": f"u:billing:{router_id}"})
        rows.append(row2)
        rows.append([{"text": tr('🆘 Написать мастеру'), "callback_data": f"u:support:{router_id}"}])
        if uid:
            rids = self.storage.get_user_routers(uid)
            if len(rids) > 1:
                rows.append([{"text": tr('🔀 Мои роутеры ({rids})', rids=len(rids)), "callback_data": f"u:switch:{router_id}"}])
            if self.is_admin(uid):
                rows.append([{"text": tr('🎛 Панель администратора'), "callback_data": "adm:menu:0"}])
        return {"inline_keyboard": rows}

    def user_back_kb(self, router_id: str, *, include_repair: bool = False, include_billing_url: bool = False) -> dict[str, Any]:
        rows: list[list[dict[str, Any]]] = []
        if include_repair:
            rows.append([{"text": tr('🔧 Починить в 1 клик (15 сек)'), "callback_data": f"u:repair:{router_id}"}])
        b_url = self._billing_url_for(router_id) if (include_billing_url and self.billing_enabled) else ""
        if b_url:
            rows.append([{"text": tr('💳 Оплатить / Продлить подписку'), "url": b_url}])
        rows.append(
            [
                {"text": tr('⬅️ Главное меню'), "callback_data": f"u:status:{router_id}"},
                {"text": tr('🆘 Написать мастеру'), "callback_data": f"u:support:{router_id}"},
            ]
        )
        return {"inline_keyboard": rows}

    def admin_router_kb(self, router_id: str) -> dict[str, Any]:
        rows: list[list[dict[str, Any]]] = [
            [
                {"text": tr('🛠 Автопочинка'), "callback_data": f"fix:auto:{router_id}"},
                {"text": tr('🔍 Диагностика'), "callback_data": f"fix:diag:{router_id}"},
            ],
            [
                {"text": tr('📋 Логи и RAM'), "callback_data": f"fix:logs:{router_id}"},
                {"text": tr('⚠️ Перезагрузка'), "callback_data": f"fix:reboot_ask:{router_id}"},
            ],
        ]
        row2: list[dict[str, Any]] = []
        if "podkop" in self.diag.enabled_actions:
            row2.append({"text": "🔄 VPN (Podkop/Tachyon)", "callback_data": f"fix:podkop:{router_id}"})
        if "dns" in self.diag.enabled_actions:
            row2.append({"text": "🔁 DNS", "callback_data": f"fix:dns:{router_id}"})
        if row2:
            rows.append(row2)
        if "podkop" in self.diag.enabled_actions:
            rows.append(
                [
                    {"text": tr('🌐 Прокси-узлы'), "callback_data": f"fix:proxies:{router_id}"},
                    {"text": tr('📥 Списки'), "callback_data": f"fix:lists:{router_id}"},
                ]
            )
        rows.append(
            [
                {"text": "🩺 Global Check", "callback_data": f"fix:gcheck:{router_id}"},
                {"text": tr('💾 Бэкап'), "callback_data": f"fix:backup:{router_id}"},
            ]
        )
        if "split5g" in self.diag.enabled_actions:
            rows.append([{"text": tr('📶 Разделить 5G'), "callback_data": f"fix:split5g:{router_id}"}])
        row4 = [{"text": tr('🔗 Ссылка привязки'), "callback_data": f"adm:genbind:{router_id}"}]
        if self.billing_enabled:
            row4.append({"text": tr('⏳ Подписка'), "callback_data": f"adm:rsub:{router_id}"})
        else:
            row4.append({"text": tr('🔄 Обновить'), "callback_data": f"adm:router:{router_id}"})
        rows.append(row4)
        owners = self.storage.get_router_owners(router_id)
        if owners:
            rows.append([{"text": tr('🚫 Отвязать владельца ({owners})', owners=len(owners)), "callback_data": f"unbind:{router_id}:{owners[0]}"}])
        rows.append(
            [
                {"text": tr('⬅️ К парку'), "callback_data": "adm:fleet:all"},
                {"text": tr('🎛 В панель'), "callback_data": "adm:menu:0"},
            ]
        )
        return {"inline_keyboard": rows}

    def admin_fix_kb(self, router_id: str) -> dict[str, Any]:
        return self.admin_router_kb(router_id)

    def admin_main_kb(self, *, online_cnt: int = 0, total_cnt: int = 0, uid: int = 0) -> dict[str, Any]:
        fleet_label = tr('📡 Парк ({online_cnt}/{total_cnt})', online_cnt=online_cnt, total_cnt=total_cnt) if total_cnt else tr('📡 Парк роутеров')
        row1 = [
            {"text": fleet_label, "callback_data": "adm:fleet:all"},
            {"text": tr('🩺 Сводка здоровья'), "callback_data": "adm:health:0"},
        ]
        row2 = [{"text": tr('🔗 Привязать клиента'), "callback_data": "adm:bindmenu:0"}, {"text": tr('👥 Клиенты'), "callback_data": "adm:owners:0"}]
        row3: list[dict[str, Any]] = []
        if self.billing_enabled:
            row3.append({"text": tr('⏳ Подписки'), "callback_data": "adm:expiring:0"})
        row3.append({"text": tr('📢 Рассылка'), "callback_data": "adm:bchelp:0"})
        if not self.billing_enabled:
            row3.append({"text": tr('📜 Журнал'), "callback_data": "adm:audit:0"})
        row4 = [
            {"text": tr('📜 Журнал') if self.billing_enabled else tr('⚙️ Модули'), "callback_data": "adm:audit:0" if self.billing_enabled else "adm:modules:0"},
            {"text": tr('🌐 Серверы'), "callback_data": "adm:servers:0"} if self.cfg.raw.get("servers") else {"text": tr('✨ Обновить меню'), "callback_data": "adm:refresh:0"},
        ]
        row5 = [
            {"text": tr('⚙️ Модули'), "callback_data": "adm:modules:0"},
            {"text": tr('🔄 Обновить'), "callback_data": "adm:menu:0"},
        ]
        rows = [row1, row2, row3, row4]
        if self.billing_enabled:
            rows.append(row5)
        else:
            rows.append([{"text": tr('🔄 Обновить'), "callback_data": "adm:menu:0"}])
        if self.integration_api_enabled:
            rows.append([{"text": tr('📱 Приложение (iOS / Android)'), "callback_data": "adm:mobile:0"}])
        if uid and self.storage.get_user_routers(uid):
            first_rid = self.storage.get_user_routers(uid)[0]
            rows.append([{"text": tr('👤 Режим клиента (мой роутер)'), "callback_data": f"u:status:{first_rid}"}])
        return {"inline_keyboard": rows}

    def _is_problem_router(self, r: RouterRecord) -> bool:
        if not r.online:
            return True
        is_mesh_sat = "mesh" in r.id.lower()
        if "podkop" in self.diag.enabled_actions and not is_mesh_sat:
            if r.routing and r.routing.get("engine") not in (None, "", "none"):
                if not r.routing.get("up"):
                    return True
            elif r.podkop and not r.podkop.get("singbox_up"):
                return True
        ov = r.health.get("overlay_pct") if r.health else None
        if isinstance(ov, (int, float)) and ov >= 80:
            return True
        return False

    def build_fleet_kb(self, routers: dict[str, RouterRecord], *, filt: str = "all") -> dict[str, Any]:
        flt = filt if filt in ("all", "on", "off", "prob") else "all"
        items = list(routers.values())
        if flt == "on":
            items = [r for r in items if r.online]
        elif flt == "off":
            items = [r for r in items if not r.online]
        elif flt == "prob":
            items = [r for r in items if self._is_problem_router(r)]

        ordered = sorted(items, key=lambda x: (not self._is_problem_router(x), not x.online, x.id))
        filter_row = [
            {"text": (tr('• Все') if flt == "all" else tr('Все')), "callback_data": "adm:fleet:all"},
            {"text": ("• 🟢" if flt == "on" else "🟢"), "callback_data": "adm:fleet:on"},
            {"text": ("• 🔴" if flt == "off" else "🔴"), "callback_data": "adm:fleet:off"},
            {"text": ("• ⚠️" if flt == "prob" else "⚠️"), "callback_data": "adm:fleet:prob"},
        ]
        rows: list[list[dict[str, Any]]] = [filter_row]
        row = []
        for r in ordered[:30]:
            ico = "🔴" if not r.online else ("⚠️" if self._is_problem_router(r) else "🟢")
            label = r.name if r.name and r.name != r.id else r.id
            row.append({"text": f"{ico} {_short_label(label, 18)}", "callback_data": f"adm:router:{r.id}"})
            if len(row) == 2:
                rows.append(row)
                row = []
        if row:
            rows.append(row)
        rows.append(
            [
                {"text": tr('➕ Добавить роутер'), "callback_data": "adm:addrouter:0"},
                {"text": tr('🩺 Сводка'), "callback_data": "adm:health:0"},
            ]
        )
        rows.append(
            [
                {"text": tr('🔄 Обновить'), "callback_data": f"adm:fleet:{flt}"},
                {"text": tr('⬅️ Панель'), "callback_data": "adm:menu:0"},
            ]
        )
        return {"inline_keyboard": rows}

    def build_bind_kb(self, routers: dict[str, RouterRecord]) -> dict[str, Any]:
        all_r = sorted(routers.values(), key=lambda x: (not x.online, x.id))
        rows, row = [], []
        for r in all_r:
            ico = "🟢" if r.online else "🔴"
            label = r.name if r.name and r.name != r.id else r.id
            row.append({"text": f"{ico} {_short_label(label, 18)}", "callback_data": f"adm:genbind:{r.id}"})
            if len(row) == 2:
                rows.append(row)
                row = []
        if row:
            rows.append(row)
        rows.append([{"text": tr('⬅️ В панель'), "callback_data": "adm:menu:0"}])
        return {"inline_keyboard": rows}

    # ---------------- Formatters ----------------

    def format_admin_dashboard(self) -> tuple[str, int, int]:
        routers = self.inventory.list_routers()
        on = sum(1 for r in routers.values() if r.online)
        off = len(routers) - on
        probs = [r for r in routers.values() if self._is_problem_router(r)]
        owners = self.storage.list_all_owners()
        grp_ok = tr('✅ привязана') if self.get_admin_group_id() else tr('⚠️ не задана (/init в группе)')
        lines = [
            tr('🎛 <b>Панель управления {brand_name}</b>', brand_name=html.escape(self.cfg.brand_name)),
            "━━━━━━━━━━━━━━━━━━━━",
            tr('📡 <b>Парк:</b> 🟢 {on} онлайн  ·  🔴 {off} оффлайн', on=on, off=off),
            tr('👥 <b>Привязано клиентов:</b> {owners}', owners=len(owners)),
            tr('💬 <b>Группа тикетов:</b> {grp_ok}', grp_ok=grp_ok),
            tr('📦 <b>Версия:</b> <code>WrtDesk v{__version__} · MIT</code>', __version__=__version__),
        ]
        if probs:
            plist = ", ".join(f"<code>{html.escape(r.id)}</code>" for r in probs[:5])
            lines.append(tr('⚠️ <b>Требуют внимания ({probs}):</b> {plist}', probs=len(probs), plist=plist))
        else:
            lines.append(tr('✅ <b>Все системы в норме</b>'))
        if self.inventory.last_truncated:
            lines.append(tr('⚠️ Скрыто сверх лимита: {last_truncated}', last_truncated=self.inventory.last_truncated))
        lines.append(tr('\nВыберите раздел ниже:'))
        return "\n".join(lines), on, len(routers)

    def format_health_summary(self) -> str:
        routers = self.inventory.list_routers()
        if not routers:
            return tr('🩺 <b>Сводка здоровья</b>\n\nВ инвентаре пока нет роутеров.')
        owners_map: dict[str, int] = {}
        for rid_o, _, _ in self.storage.list_all_owners():
            owners_map[rid_o] = owners_map.get(rid_o, 0) + 1
        lines = [tr('🩺 <b>Сводка здоровья парка ({routers})</b>', routers=len(routers)), "━━━━━━━━━━━━━━━━━━━━"]
        for r in sorted(routers.values(), key=lambda x: (not self._is_problem_router(x), not x.online, x.age_s, x.id)):
            if not r.online:
                parts = [f"🔴 <b>{html.escape(r.name)}</b>", tr('оффлайн {age_s}', age_s=fmt_age(r.age_s))]
                if owners_map.get(r.id):
                    parts.append(f"👤{owners_map[r.id]}")
                lines.append(" · ".join(parts))
                continue
            ico = "⚠️" if self._is_problem_router(r) else "🟢"
            parts = [f"{ico} <b>{html.escape(r.name)}</b>"]
            if r.temp and str(r.temp) != "—":
                parts.append(f"🌡{html.escape(str(r.temp))}")
            ov = r.health.get("overlay_pct") if r.health else None
            if ov is not None:
                parts.append(f"💾{ov}%")
            if r.podkop:
                parts.append("Podkop:" + ("✅" if r.podkop.get("singbox_up") else "❌"))
            if owners_map.get(r.id):
                parts.append(f"👤{owners_map[r.id]}")
            lines.append(" · ".join(parts))
        return "\n".join(lines)

    def format_audit_log(self) -> str:
        rows = self.storage.list_recent_audit(12)
        if not rows:
            return tr('📜 <b>Журнал действий</b>\n\nПока не зафиксировано ни одного действия.')
        lines = [tr('📜 <b>Журнал действий (последние 12)</b>'), "━━━━━━━━━━━━━━━━━━━━"]
        for ts, actor_id, rid, act, ok, _ in rows:
            t_str = datetime.fromtimestamp(ts, tz=timezone.utc).astimezone(self.cfg.tz).strftime("%d.%m %H:%M")
            who = tr('админ') if self.is_admin(actor_id) else f"id:{actor_id}"
            lines.append(f"{'✅' if ok else '❌'} <code>{t_str}</code> · <code>{html.escape(rid)}</code> · <b>{html.escape(act)}</b> ({who})")
        return "\n".join(lines)

    def format_admin_router_card(self, router_id: str) -> str:
        r = self.inventory.get_router(router_id)
        if not r:
            return tr('❌ Роутер <code>{router_id}</code> не найден в инвентаре.', router_id=html.escape(router_id))
        state = tr('🟢 Онлайн') if r.online else tr('🔴 Оффлайн ({age_s})', age_s=fmt_age(r.age_s))
        pdk = r.podkop or {}
        pdk_str = tr('✅ активен') if pdk.get("singbox_up") else tr('⚠️ проверить')
        owners = [u or str(oid) for rid_o, oid, u in self.storage.list_all_owners() if rid_o == router_id]
        owner_str = ", ".join(html.escape(o) for o in owners) if owners else tr('не привязан')
        lines = [
            f"📡 <b>{html.escape(r.name)}</b> (<code>{html.escape(r.id)}</code>)",
            "━━━━━━━━━━━━━━━━━━━━",
            tr('• Статус: <b>{state}</b>', state=state),
            tr('• Источник: <code>{source}</code>', source=r.source),
            tr('• Модель: {model} ({release})', model=html.escape(str(r.model)), release=html.escape(str(r.release))),
            tr('• Аптайм: {uptime}  ·  🌡 {temp}', uptime=fmt_uptime(r.uptime), temp=html.escape(str(r.temp))),
            f"• Podkop: {pdk_str}",
            tr('• Владелец: {owner_str}', owner_str=owner_str),
        ]
        if r.health and r.health.get("overlay_pct") is not None:
            lines.append(tr('• Память overlay: {overlay_pct}%', overlay_pct=html.escape(str(r.health['overlay_pct']))))
        lines.append(tr('\nВыберите действие:'))
        return "\n".join(lines)

    def format_status(self, router_id: str) -> str:
        r = self.inventory.get_router(router_id)
        if not r:
            return tr('❌ Роутер <code>{router_id}</code> не найден в системе.', router_id=html.escape(router_id))
        title = r.name if r.name and r.name != r.id else r.id
        if r.online:
            check_pdk = ("podkop" in self.diag.enabled_actions) and bool(r.podkop)
            pdk_ok = bool(r.podkop.get("singbox_up")) if check_pdk else True
            headline = tr('🟢 <b>Всё работает отлично</b>') if pdk_ok else tr('🟡 <b>Роутер в сети, проверьте соединение</b>')
        else:
            headline = tr('🔴 <b>Роутер не в сети</b> (был {age_s} мин назад)', age_s=r.age_s // 60)
        lines = [
            tr('🏠 <b>Мой роутер — {title}</b>', title=html.escape(title)),
            "━━━━━━━━━━━━━━━━━━━━",
            headline,
            "",
            tr('• Модель: {model}', model=html.escape(str(r.model))),
            tr('• Работает без сбоев: {uptime}', uptime=fmt_uptime(r.uptime)),
        ]
        if r.temp and str(r.temp) != "—":
            lines.append(tr('• Температура: {temp}', temp=html.escape(str(r.temp))))
        lines.append(tr('\nВыберите, чем помочь:'))
        return "\n".join(lines)

    def _resolve_sub_entry(self, router_id: str) -> tuple[str, str, str] | None:
        sub = self.storage.get_router_sub(router_id)
        if sub:
            return sub
        r = self.inventory.get_router(router_id)
        if r and r.sub_ref:
            return (r.client_name, r.sub_provider, r.sub_ref)
        return None

    def format_billing(self, router_id: str) -> str:
        if not self.billing_enabled:
            return tr('ℹ️ Модуль подписок отключён администратором.')
        ext = self.storage.get_external_sub(router_id)
        if ext:
            info = SubInfo(
                ok=True,
                provider="external",
                client_name=ext["client_name"],
                upload_bytes=ext["upload_bytes"],
                download_bytes=ext["download_bytes"],
                total_bytes=ext["total_bytes"],
                expire_ts=ext["expire_ts"],
                enabled=ext["enabled"],
            )
        else:
            entry = self._resolve_sub_entry(router_id)
            if not entry:
                return self.cfg.msg("billing_unbound", router_id=html.escape(router_id))
            cname, prov, sub_ref = entry
            info = self.subs.fetch(sub_ref, provider=prov, client_name=cname)
            if not info.ok:
                return tr('⚠️ Не удалось получить данные подписки: <code>{error}</code>', error=html.escape(info.error[:140]))

        used_gb = (info.upload_bytes + info.download_bytes) / (1024 ** 3)
        traffic_str = tr('{used_gb:.2f} ГБ / безлимит', used_gb=used_gb) if info.total_bytes == 0 else tr('{used_gb:.2f} / {total_bytes:.1f} ГБ', used_gb=used_gb, total_bytes=info.total_bytes / 1024 ** 3)

        if info.expire_ts == 0:
            exp_str = tr('♾️ Бессрочно')
            status_str = tr('🟢 Активна') if info.enabled else tr('🔴 Отключена')
        else:
            now_ts = int(time.time())
            dt = datetime.fromtimestamp(info.expire_ts, tz=timezone.utc).astimezone(self.cfg.tz).strftime("%d.%m.%Y")
            days_left = (info.expire_ts - now_ts) // 86400
            if not info.enabled:
                exp_str = f"{dt}"
                status_str = tr('🔴 Отключена')
            elif days_left < 0:
                exp_str = tr('{dt} (истекла)', dt=dt)
                status_str = tr('🔴 Истекла — требуется продление')
            elif days_left <= 7:
                exp_str = tr('{dt} (осталось {days_left} дн.)', dt=dt, days_left=days_left)
                status_str = tr('🟡 Скоро истекает')
            else:
                exp_str = tr('{dt} (осталось {days_left} дн.)', dt=dt, days_left=days_left)
                status_str = tr('🟢 Активна')

        lines = [
            tr('⏳ <b>Моя подписка — {router_id}</b>', router_id=html.escape(router_id)),
            "━━━━━━━━━━━━━━━━━━━━",
            tr('• Статус: <b>{status_str}</b>', status_str=status_str),
            tr('• Профиль: {router_id}', router_id=html.escape(info.client_name or router_id)),
            tr('• Оплачено до: <b>{exp_str}</b>', exp_str=exp_str),
            tr('• Трафик: {traffic_str}', traffic_str=traffic_str),
        ]
        if info.last_sub_request:
            lines.append(tr('• Последнее обновление: <code>{last_sub_request}</code>', last_sub_request=html.escape(info.last_sub_request[:60])))
        return "\n".join(lines)

    def format_modules(self) -> str:
        inv_names = [p.name for p in self.inventory.providers] or ["—"]
        sub_names = sorted(self.subs.providers.keys()) or ["—"]
        mods = [
            ("Wi-Fi 5G Split", "split5g" in self.diag.enabled_actions),
            ("DNS Repair", "dns" in self.diag.enabled_actions),
            ("Podkop", "podkop" in self.diag.enabled_actions),
            (tr('Подписки (billing)'), self.billing_enabled),
            ("Integration REST API", self.integration_api_enabled),
            ("Outbound Webhooks", self.webhooks.enabled),
        ]
        lines = [
            tr('⚙️ <b>Модули {brand_name}</b> (<code>v{__version__} · MIT</code>)', brand_name=html.escape(self.cfg.brand_name), __version__=__version__),
            "━━━━━━━━━━━━━━━━━━━━",
            tr('• Инвентарь: <code>{inv_names}</code>', inv_names=', '.join(inv_names)),
            tr('• Подписки: <code>{sub_names}</code>', sub_names=', '.join(sub_names)),
            "",
        ]
        for label, on in mods:
            lines.append(f"{'🟢' if on else '⚪️'} {label}")
        return "\n".join(lines)

    def check_all_servers(self) -> str:
        servers = self.cfg.raw.get("servers") or []
        if not servers:
            return tr('ℹ️ Список серверов в <code>config.yaml → servers</code> пуст.')
        http = HttpClient(verify_tls=True)
        lines = [tr('🌐 <b>Статус серверов {brand_name}</b>\n━━━━━━━━━━━━━━━━━━━━', brand_name=html.escape(self.cfg.brand_name))]
        for item in servers:
            label = str(item.get("label") or item.get("url") or "Node")
            url = str(item.get("url") or "").strip()
            if not url:
                continue
            t0 = time.time()
            try:
                resp = http.request("HEAD", url, timeout=4.0)
                ms = int((time.time() - t0) * 1000)
                ok = resp.status in (200, 301, 302, 403, 404)
                lines.append(tr('{ok} <b>{label}</b> — {ms} мс (HTTP {status})', ok='🟢' if ok else '🔴', label=html.escape(label), ms=ms, status=resp.status))
            except Exception as e:
                lines.append(tr('🔴 <b>{label}</b> — недоступен ({__name__})', label=html.escape(label), __name__=html.escape(type(e).__name__)))
        return "\n".join(lines)

    def check_expiring_subs(self, *, notify_clients: bool = False) -> str:
        sched = self.cfg.raw.get("scheduler", {})
        warn_days = int(sched.get("expiry_warn_days", 14))
        notify_days = {int(d) for d in (sched.get("expiry_notify_days") or [3, 1])}

        entries: dict[str, tuple[str, str, str]] = {}
        for rid, r in self.inventory.list_routers().items():
            if r.sub_ref:
                entries[rid] = (r.client_name, r.sub_provider, r.sub_ref)
        for rid, cname, prov, sref in self.storage.list_router_subs():
            entries[rid] = (cname, prov, sref)

        ext_map = dict(self.storage.list_external_subs())
        all_rids = sorted(set(entries.keys()) | set(ext_map.keys()))

        now_ts = int(time.time())
        soon: list[tuple[int, str, str, str]] = []
        for rid in all_rids:
            if rid in ext_map:
                e = ext_map[rid]
                info = SubInfo(ok=True, provider="external", client_name=e["client_name"], expire_ts=e["expire_ts"], enabled=e["enabled"])
            else:
                cname, prov, sref = entries[rid]
                info = self.subs.fetch(sref, provider=prov, client_name=cname)
            if not info.ok or info.expire_ts <= 0:
                continue
            days_left = (info.expire_ts - now_ts) // 86400
            dt = datetime.fromtimestamp(info.expire_ts, tz=timezone.utc).astimezone(self.cfg.tz).strftime("%d.%m.%Y")
            if days_left <= warn_days:
                soon.append((days_left, rid, info.client_name or rid, dt))
            if notify_clients and days_left in notify_days:
                tag = f"{dt}_{days_left}d"
                if not self.storage.was_expiry_notified(rid, tag):
                    b_url = self._billing_url_for(rid)
                    kb = {"inline_keyboard": [[{"text": tr('💳 Оплатить / Продлить'), "url": b_url}]]} if b_url else None
                    for oid in self.storage.get_router_owners(rid):
                        self.tg.send_msg(
                            oid,
                            tr('⏳ <b>Напоминание по роутеру <code>{rid}</code></b>\n\nСрок подписки заканчивается <b>{dt}</b> (осталось <b>{days_left} дн.</b>).', rid=html.escape(rid), dt=dt, days_left=days_left),
                            reply_markup=kb,
                        )
                    self.webhooks.emit("subscription.expiring", {"router_id": rid, "days_left": days_left, "expire_date": dt})
                    self.storage.mark_expiry_notified(rid, tag)

        soon.sort()
        if not soon:
            return tr('✅ <b>Подписки роутеров:</b> в ближайшие {warn_days} дней ничего не истекает.', warn_days=warn_days)
        lines = [tr('⏳ <b>Истекающие подписки (≤ {warn_days} дней)</b>\n━━━━━━━━━━━━━━━━━━━━', warn_days=warn_days)]
        for dleft, rid, cname, dt in soon:
            ico = "🔴" if dleft <= 1 else ("🟡" if dleft <= 7 else "🟢")
            lines.append(tr('{ico} <b>{cname}</b> (<code>{rid}</code>) — до <b>{dt}</b> ({dleft} дн.)', ico=ico, cname=html.escape(cname), rid=html.escape(rid), dt=dt, dleft=dleft))
        return "\n".join(lines)

    def _generate_bind_link(self, router_id: str) -> str:
        tok = secrets.token_urlsafe(12).replace("-", "").replace("_", "")[:16]
        self.storage.create_bind_token(tok, router_id)
        uname = self.tg.bot_username or "your_bot"
        return f"https://t.me/{uname}?start=bind_{tok}"

    def _format_user_check_result(self, rid: str, d: dict[str, Any]) -> tuple[str, bool]:
        """Return (friendly_html, needs_repair)."""
        if not d.get("ok"):
            return (
                tr('⚠️ <b>Роутер сейчас не отвечает.</b>\n\nПроверьте питание и кабель интернета. Если не помогло — нажмите «Написать мастеру».'),
                False,
            )
        eps = d.get("endpoints") or []
        ep_lines = []
        ok_count = 0
        for ep in eps:
            ep_ok, nice = _friendly_latency(str(ep.get("result") or ""))
            if ep_ok:
                ok_count += 1
            ep_lines.append(f"{'🟢' if ep_ok else '🔴'} <b>{html.escape(ep['name'])}</b> — {html.escape(nice)}")
        all_ok = (ok_count == len(eps)) if eps else True
        if all_ok:
            txt = (
                tr('✅ <b>Интернет на роутере работает отлично!</b>\n━━━━━━━━━━━━━━━━━━━━\n')
                + "\n".join(ep_lines)
                + tr('\n\n💡 Если сайт не открывается на телефоне — перезапустите приложение или переподключите Wi-Fi.')
            )
            return txt, False
        txt = (
            tr('⚠️ <b>Обнаружена проблема со связью</b>\n━━━━━━━━━━━━━━━━━━━━\n')
            + "\n".join(ep_lines)
            + tr('\n\nНажмите <b>«🔧 Починить в 1 клик»</b> — это мягко перезапустит службу за 15 секунд (Wi-Fi не пропадёт).')
        )
        return txt, True

    # ---------------- Handlers ----------------

    def handle_message(self, msg: dict[str, Any]) -> None:
        chat = msg.get("chat", {})
        chat_id = int(chat.get("id") or 0)
        chat_type = str(chat.get("type") or "")
        user = msg.get("from", {})
        uid = int(user.get("id") or 0)
        uname = str(user.get("username") or user.get("first_name") or uid)
        text = str(msg.get("text") or msg.get("caption") or "").strip()
        thread_id = msg.get("message_thread_id")
        if not chat_id or not uid:
            return

        cmd_text = text
        if cmd_text.startswith("/") and "@" in cmd_text.split()[0]:
            first, *rest = cmd_text.split(None, 1)
            cmd_text = first.split("@", 1)[0] + (" " + rest[0] if rest else "")

        if cmd_text == "/whoami":
            self.tg.send_msg(chat_id, tr('🆔 Ваш Telegram ID: <code>{uid}</code>\nЧат ID: <code>{chat_id}</code>', uid=uid, chat_id=chat_id), thread_id=thread_id)
            return

        # 1. Admin commands & pending interactive admin flows
        if self.is_admin(uid) and (chat_type == "private" or chat_id == self.get_admin_group_id() or cmd_text.startswith("/init")):
            if self._handle_admin_command(chat_id, chat_type, uid, cmd_text, thread_id):
                return
            if chat_type == "private" and text and not text.startswith("/") and uid in self._pending_add_router:
                if self._handle_pending_add_router(chat_id, uid, text):
                    return

        # 2. Admin group replies -> bound owners
        if chat_type in ("group", "supergroup"):
            if chat_id == self.get_admin_group_id() and self.is_admin(uid) and thread_id and text and not text.startswith("/"):
                rid = self.storage.router_by_topic(int(thread_id))
                if rid:
                    owners = self.storage.get_router_owners(rid)
                    if not owners:
                        self.tg.send_msg(chat_id, tr('⚠️ К этому роутеру не привязан ни один владелец.'), thread_id=thread_id)
                        return
                    prefix = self.cfg.msg("admin_reply_prefix", router_id=html.escape(rid))
                    for oid in owners:
                        self.tg.send_msg(oid, f"{prefix}\n\n{html.escape(text)}", reply_markup=self.user_menu_kb(rid, uid=oid))
            return

        # 3. Private chat /start + bind deep-link
        if text.startswith("/start"):
            self._awaiting_support.discard(uid)
            parts = text.split(None, 1)
            if len(parts) == 2 and parts[1].strip() == "mobile" and self.is_admin(uid):
                self._send_mobile_connect(chat_id, None, uid, None)
                return
            if len(parts) == 2 and parts[1].startswith("bind_"):
                raw_tok = parts[1][5:].strip()
                status, rid = self.storage.consume_bind_token(raw_tok, self.cfg.bind_ttl_sec)
                if status == "invalid":
                    self.tg.send_msg(chat_id, tr('❌ Ссылка привязки недействительна.'))
                    return
                if status == "used":
                    self.tg.send_msg(chat_id, tr('⚠️ Эта ссылка уже использована. Запросите новую у мастера.'))
                    return
                if status == "expired":
                    self.tg.send_msg(chat_id, tr('⚠️ Срок действия ссылки истёк. Запросите новую у мастера.'))
                    return
                assert rid is not None
                self.storage.bind_owner(rid, uid, uname)
                self._user_active_router[uid] = rid
                self.webhooks.emit("owner.bound", {"router_id": rid, "telegram_id": uid, "username": uname, "source": "bind_link"})
                self.tg.send_msg(chat_id, self.cfg.msg("welcome_bound", router_id=html.escape(rid)), reply_markup=self.user_menu_kb(rid, uid=uid))
                grp = self.get_admin_group_id()
                if grp:
                    tid = self.ensure_router_topic(rid)
                    kb_bind = {"inline_keyboard": self.admin_router_kb(rid)["inline_keyboard"] + [[{"text": tr('🚫 Отвязать этого пользователя'), "callback_data": f"unbind:{rid}:{uid}"}]]}
                    self.tg.send_msg(
                        grp,
                        tr('🔗 Клиент <a href="tg://user?id={uid}">{uname}</a> (<code>{uid2}</code>) привязал роутер <code>{rid}</code>.', uid=uid, uname=html.escape(uname), uid2=uid, rid=html.escape(rid)),
                        reply_markup=kb_bind,
                        thread_id=tid,
                    )
                return

            rids = self.storage.get_user_routers(uid)
            if not rids:
                if self.is_admin(uid):
                    dash, on, tot = self.format_admin_dashboard()
                    self.tg.send_msg(chat_id, dash, reply_markup=self.admin_main_kb(online_cnt=on, total_cnt=tot, uid=uid))
                else:
                    self.tg.send_msg(chat_id, self.cfg.msg("welcome_unbound"))
                return
            rid = self._user_active_router.get(uid) if self._user_active_router.get(uid) in rids else rids[0]
            self._user_active_router[uid] = rid
            self.tg.send_msg(chat_id, self.format_status(rid), reply_markup=self.user_menu_kb(rid, uid=uid))
            return

        # 4. User shortcuts & support forwarding
        rids = self.storage.get_user_routers(uid)
        if not rids:
            return
        rid = self._user_active_router.get(uid) if self._user_active_router.get(uid) in rids else rids[0]
        if text == "/status":
            self._awaiting_support.discard(uid)
            self.tg.send_msg(chat_id, self.format_status(rid), reply_markup=self.user_menu_kb(rid, uid=uid))
            return
        if text in ("/balance", "/billing"):
            self._awaiting_support.discard(uid)
            self.tg.send_msg(chat_id, self.format_billing(rid), reply_markup=self.user_back_kb(rid, include_billing_url=True))
            return
        if text == "/wifi":
            self._awaiting_support.discard(uid)
            _, wmsg = self.diag.get_wifi_info(rid)
            self.tg.send_msg(chat_id, wmsg, reply_markup=self.user_back_kb(rid))
            return
        if text == "/check":
            self._awaiting_support.discard(uid)
            self.tg.send_msg(chat_id, tr('⏳ Проверяю соединение на вашем роутере (5–10 сек)...'))
            d = self.diag.run_vpn_check(rid)
            txt, needs_fix = self._format_user_check_result(rid, d)
            self.tg.send_msg(chat_id, txt, reply_markup=self.user_back_kb(rid, include_repair=needs_fix))
            return
        if text == "/support":
            self._awaiting_support.add(uid)
            kb = {"inline_keyboard": [[{"text": tr('❌ Отмена'), "callback_data": f"u:status:{rid}"}]]}
            self.tg.send_msg(chat_id, self.cfg.msg("support_prompt"), reply_markup=kb)
            return

        if text and not text.startswith("/"):
            self._awaiting_support.discard(uid)
            grp = self.get_admin_group_id()
            if not grp:
                self.tg.send_msg(chat_id, tr('⚠️ Админ-группа пока не настроена — напишите мастеру напрямую ({support_handle}).', support_handle=html.escape(self.cfg.support_handle)), reply_markup=self.user_menu_kb(rid, uid=uid))
                return
            tid = self.ensure_router_topic(rid)
            self.tg.send_msg(chat_id, self.cfg.msg("support_forwarded"), reply_markup=self.user_menu_kb(rid, uid=uid))
            d = self.diag.run_vpn_check(rid)
            admin_txt = (
                tr('📩 <b>Обращение от <a href="tg://user?id={uid}">{uname}</a></b> (<code>{uid2}</code>)\n<blockquote>{text}</blockquote>\n\n{d}', uid=uid, uname=html.escape(uname), uid2=uid, text=html.escape(text), d=format_diag_report(rid, d))
            )
            self.tg.send_msg(grp, admin_txt, reply_markup=self.admin_router_kb(rid), thread_id=tid)
            self.webhooks.emit("support.ticket_created", {"router_id": rid, "telegram_id": uid, "username": uname, "text": text[:300]})

    def _handle_admin_command(self, chat_id: int, chat_type: str, uid: int, cmd_text: str, thread_id: int | None) -> bool:
        if cmd_text.startswith("/init"):
            if chat_type in ("group", "supergroup"):
                self.storage.set_setting("admin_group_id", str(chat_id))
                self.tg.send_msg(chat_id, tr('✅ Эта группа (<code>{chat_id}</code>) привязана как админ-группа тикетов.', chat_id=chat_id), thread_id=thread_id)
            else:
                self.tg.send_msg(chat_id, tr('ℹ️ Команду <code>/init</code> нужно отправить <b>внутри админ-группы</b> (где включены темы и бот добавлен администратором).'))
            return True

        if cmd_text.startswith(("/admin", "/menu")) or (cmd_text.startswith("/start") and chat_type in ("group", "supergroup")):
            dash, on, tot = self.format_admin_dashboard()
            self.tg.send_msg(chat_id, dash, reply_markup=self.admin_main_kb(online_cnt=on, total_cnt=tot, uid=uid), thread_id=thread_id)
            return True

        if cmd_text.startswith(("/modules", "/license")):
            kb = {"inline_keyboard": [[{"text": tr('⬅️ В панель'), "callback_data": "adm:menu:0"}]]}
            self.tg.send_msg(chat_id, self.format_modules(), reply_markup=kb, thread_id=thread_id)
            return True

        if cmd_text.startswith("/servers"):
            kb = {"inline_keyboard": [[{"text": tr('🔄 Повторить'), "callback_data": "adm:servers:0"}, {"text": tr('⬅️ В панель'), "callback_data": "adm:menu:0"}]]}
            self.tg.send_msg(chat_id, self.check_all_servers(), reply_markup=kb, thread_id=thread_id)
            return True

        if cmd_text.startswith("/owners"):
            self._send_owners(chat_id, None, thread_id)
            return True

        if cmd_text.startswith("/unbind"):
            parts = cmd_text.split(None, 1)
            if len(parts) < 2 or not parts[1].strip().isdigit():
                self.tg.send_msg(chat_id, tr('Использование: <code>/unbind &lt;telegram_id&gt;</code>'), thread_id=thread_id)
                return True
            target_uid = int(parts[1].strip())
            deleted = self.storage.unbind_user(target_uid)
            msg = tr('🚫 Пользователь <code>{target_uid}</code> отвязан (удалено: {deleted}).', target_uid=target_uid, deleted=deleted) if deleted else tr('⚠️ Пользователь <code>{target_uid}</code> не найден.', target_uid=target_uid)
            self.tg.send_msg(chat_id, msg, thread_id=thread_id)
            return True

        if cmd_text.startswith("/setsub"):
            parts = cmd_text.split(None, 4)
            if len(parts) < 4 or not is_valid_router_id(parts[1]):
                self.tg.send_msg(chat_id, tr('Использование: <code>/setsub &lt;router_id&gt; &lt;http_header|3xui|remnawave&gt; &lt;sub_ref&gt; [Имя]</code>'), thread_id=thread_id)
                return True
            rid, prov, sref = parts[1], parts[2].lower(), parts[3]
            cname = parts[4] if len(parts) >= 5 else rid
            self.storage.set_router_sub(rid, sref, client_name=cname, provider=prov)
            self.tg.send_msg(chat_id, tr('✅ Подписка для <code>{rid}</code> сохранена (<code>{prov}</code>).', rid=html.escape(rid), prov=html.escape(prov)), thread_id=thread_id)
            return True

        if cmd_text.startswith("/expiring"):
            kb = {"inline_keyboard": [[{"text": tr('🔄 Обновить'), "callback_data": "adm:expiring:0"}, {"text": tr('⬅️ В панель'), "callback_data": "adm:menu:0"}]]}
            self.tg.send_msg(chat_id, self.check_expiring_subs(notify_clients=False), reply_markup=kb, thread_id=thread_id)
            return True

        if cmd_text.startswith("/broadcast"):
            parts = cmd_text.split(None, 1)
            if len(parts) < 2 or not parts[1].strip():
                self.tg.send_msg(chat_id, tr('Использование: <code>/broadcast Текст сообщения</code>'), thread_id=thread_id)
                return True
            btext = parts[1].strip()
            uids = self.storage.list_distinct_owner_ids(self.cfg.admin_ids)
            now_ts = time.time()
            self._pending_broadcast = {k: v for k, v in self._pending_broadcast.items() if now_ts - v[1] < 900}
            btok = secrets.token_hex(4)
            self._pending_broadcast[btok] = (btext, now_ts)
            kb = {"inline_keyboard": [[
                {"text": tr('✅ Отправить ({uids} чел.)', uids=len(uids)), "callback_data": f"bc:send:{btok}"},
                {"text": tr('❌ Отмена'), "callback_data": f"bc:cancel:{btok}"},
            ]]}
            self.tg.send_msg(chat_id, tr('📢 <b>Предпросмотр рассылки ({uids} получателей):</b>\n\n{btext}', uids=len(uids), btext=html.escape(btext)), reply_markup=kb, thread_id=thread_id)
            return True

        if cmd_text.startswith("/fleet"):
            self._send_fleet(chat_id, None, thread_id)
            return True

        if cmd_text.startswith("/addrouter"):
            parts = cmd_text.split(None, 1)
            if len(parts) < 2 or not parts[1].strip():
                self._start_add_router_prompt(chat_id, None, uid, thread_id)
            else:
                self._start_add_router_step2(chat_id, None, uid, parts[1].strip(), thread_id)
            return True

        if cmd_text.startswith("/mobile"):
            self._send_mobile_connect(chat_id, None, uid, thread_id)
            return True

        if cmd_text.startswith("/route"):
            parts = cmd_text.split()
            if len(parts) < 3:
                self.tg.send_msg(chat_id, tr('Использование: <code>/route &lt;router_id&gt; &lt;domain&gt;</code>\nНапример: <code>/route my-router-nx62 youtube.com</code>'), thread_id=thread_id)
                return True
            rid_r, dom_r = parts[1].strip(), parts[2].strip()
            if rid_r not in self.inventory.list_routers():
                self.tg.send_msg(chat_id, tr('❌ Роутер <code>{rid_r}</code> не найден.', rid_r=html.escape(rid_r)), thread_id=thread_id)
                return True
            ok, out = self.diag.check_domain_route(rid_r, dom_r)
            self.tg.send_msg(chat_id, f"<pre>{html.escape(out)}</pre>", reply_markup=self.admin_router_kb(rid_r), thread_id=thread_id)
            return True

        if cmd_text.startswith("/switch"):
            parts = cmd_text.split(None, 3)
            if len(parts) < 4:
                self.tg.send_msg(chat_id, tr('Использование: <code>/switch &lt;router_id&gt; &lt;group&gt; &lt;node&gt;</code>\nПереключает активный узел в Clash API (:9090).'), thread_id=thread_id)
                return True
            rid_s, grp_s, node_s = parts[1].strip(), parts[2].strip(), parts[3].strip()
            if rid_s not in self.inventory.list_routers():
                self.tg.send_msg(chat_id, tr('❌ Роутер <code>{rid_s}</code> не найден.', rid_s=html.escape(rid_s)), thread_id=thread_id)
                return True
            ok, out = self.diag.switch_proxy_node(rid_s, grp_s, node_s)
            self.storage.log_audit(uid, rid_s, "proxy_switch", ok, f"{grp_s} -> {node_s}")
            self.tg.send_msg(chat_id, f"{'✅' if ok else '❌'} <code>{html.escape(out)}</code>", reply_markup=self.admin_router_kb(rid_s), thread_id=thread_id)
            return True

        if cmd_text.startswith("/rebind"):
            parts = cmd_text.split()
            if len(parts) < 3:
                self.tg.send_msg(chat_id, tr('Использование: <code>/rebind &lt;old_router_id&gt; &lt;new_router_id&gt;</code>\nАтомарно переносит владельца и подписку на новый роутер.'), thread_id=thread_id)
                return True
            old_id, new_id = parts[1].strip(), parts[2].strip()
            if old_id == new_id or not is_valid_router_id(old_id) or not is_valid_router_id(new_id):
                self.tg.send_msg(chat_id, tr('❌ Укажите два разных корректных <code>router_id</code>.'), thread_id=thread_id)
                return True
            if new_id not in self.inventory.list_routers():
                self.tg.send_msg(chat_id, tr('❌ Целевой роутер <code>{new_id}</code> не найден в инвентаре.', new_id=html.escape(new_id)), thread_id=thread_id)
                return True
            owners = self.storage.get_router_owners(old_id)
            sub_row = self.storage.get_router_sub(old_id)
            ext_row = self.storage.get_external_sub(old_id)
            if not owners and not sub_row and not ext_row:
                self.tg.send_msg(chat_id, tr('ℹ️ На <code>{old_id}</code> нет привязанных клиентов и подписок.', old_id=html.escape(old_id)), thread_id=thread_id)
                return True
            now_ts = time.time()
            self._pending_rebind = {k: v for k, v in self._pending_rebind.items() if now_ts - v[2] < 900}
            rtok = secrets.token_hex(4)
            self._pending_rebind[rtok] = (old_id, new_id, now_ts)
            kb = {
                "inline_keyboard": [
                    [{"text": tr('✅ Перенести и уведомить клиента'), "callback_data": f"rb:notify:{rtok}"}],
                    [{"text": tr('✅ Перенести тихо'), "callback_data": f"rb:silent:{rtok}"}, {"text": tr('❌ Отмена'), "callback_data": f"rb:cancel:{rtok}"}],
                ]
            }
            sub_lbl = tr('да') if (sub_row or ext_row) else tr('нет')
            self.tg.send_msg(
                chat_id,
                tr('🔄 <b>Перенос роутера</b>\n━━━━━━━━━━━━━━━━━━━━\n• Откуда: <code>{old_id}</code>\n• Куда: <code>{new_id}</code>\n• Владельцев к переносу: <b>{owners}</b>\n• Подписка к переносу: <b>{sub_lbl}</b>\n\nПодтвердите перенос:', old_id=html.escape(old_id), new_id=html.escape(new_id), owners=len(owners), sub_lbl=sub_lbl),
                reply_markup=kb,
                thread_id=thread_id,
            )
            return True

        if cmd_text.startswith("/bind"):
            parts = cmd_text.split(None, 1)
            if len(parts) < 2:
                routers = self.inventory.list_routers()
                self.tg.send_msg(chat_id, tr('🔗 <b>Выберите роутер</b>, чтобы выдать одноразовую ссылку клиенту:'), reply_markup=self.build_bind_kb(routers), thread_id=thread_id)
                return True
            rid = parts[1].strip()
            if rid not in self.inventory.list_routers():
                self.tg.send_msg(chat_id, tr('❌ Роутер <code>{rid}</code> не найден в инвентаре.', rid=html.escape(rid)), thread_id=thread_id)
                return True
            link = self._generate_bind_link(rid)
            kb = {"inline_keyboard": [[{"text": tr('📡 Карточка роутера'), "callback_data": f"adm:router:{rid}"}, {"text": tr('⬅️ В панель'), "callback_data": "adm:menu:0"}]]}
            self.tg.send_msg(chat_id, tr('🔗 <b>Одноразовая ссылка для <code>{rid}</code></b> (действует 7 дней):\n\n<code>{link}</code>\n\nОтправьте её клиенту.', rid=html.escape(rid), link=link), reply_markup=kb, thread_id=thread_id)
            return True

        if cmd_text.startswith("/diag"):
            parts = cmd_text.split(None, 1)
            rid = parts[1].strip() if len(parts) >= 2 else (self.storage.router_by_topic(int(thread_id)) if thread_id else None)
            if not rid:
                self.tg.send_msg(chat_id, tr('Укажите роутер: <code>/diag &lt;router_id&gt;</code> (или вызовите внутри темы роутера).'), thread_id=thread_id)
                return True
            self.tg.send_msg(chat_id, tr('⏳ Проверяю <code>{rid}</code>...', rid=html.escape(rid)), thread_id=thread_id)
            d = self.diag.run_vpn_check(rid)
            self.tg.send_msg(chat_id, format_diag_report(rid, d), reply_markup=self.admin_router_kb(rid), thread_id=thread_id)
            return True

        return False

    def _send_fleet(self, chat_id: int, msg_id: int | None, thread_id: int | None, *, filt: str = "all") -> None:
        routers = self.inventory.list_routers()
        on = sum(1 for r in routers.values() if r.online)
        off = len(routers) - on
        prob = sum(1 for r in routers.values() if self._is_problem_router(r))
        lines = [
            tr('📡 <b>Парк роутеров</b> — 🟢 {on} · 🔴 {off} · ⚠️ {prob}', on=on, off=off, prob=prob),
            "━━━━━━━━━━━━━━━━━━━━",
            tr('Фильтры сверху, нажатие открывает карточку роутера:'),
        ]
        self.tg.edit_msg(chat_id, msg_id, "\n".join(lines), reply_markup=self.build_fleet_kb(routers, filt=filt), thread_id=thread_id)

    def _send_owners(self, chat_id: int, msg_id: int | None, thread_id: int | None) -> None:
        rows = self.storage.list_all_owners()
        kb = {"inline_keyboard": [[{"text": tr('🔗 Привязать клиента'), "callback_data": "adm:bindmenu:0"}, {"text": tr('⬅️ В панель'), "callback_data": "adm:menu:0"}]]}
        if not rows:
            self.tg.edit_msg(chat_id, msg_id, tr('👥 <b>Клиенты</b>\n\nПока ни один роутер не привязан. Нажмите «Привязать клиента», чтобы выдать ссылку.'), reply_markup=kb, thread_id=thread_id)
            return
        lines = [tr('👥 <b>Привязанные клиенты ({rows})</b>\n━━━━━━━━━━━━━━━━━━━━', rows=len(rows))]
        for rid_o, oid, ouname in rows:
            mark = tr(' <i>(админ)</i>') if self.is_admin(oid) else ""
            lines.append(f"• <code>{html.escape(rid_o)}</code> → <a href=\"tg://user?id={oid}\">{html.escape(ouname or str(oid))}</a> (<code>{oid}</code>){mark}")
        lines.append(tr('\nОтвязать: <code>/unbind &lt;telegram_id&gt;</code>'))
        self.tg.edit_msg(chat_id, msg_id, "\n".join(lines), reply_markup=kb, thread_id=thread_id)

    def handle_callback(self, cb: dict[str, Any]) -> None:
        cb_id = str(cb["id"])
        uid = int(cb["from"]["id"])
        uname = str(cb["from"].get("username") or cb["from"].get("first_name") or uid)
        msg = cb.get("message", {})
        chat_id = int(msg.get("chat", {}).get("id") or 0)
        msg_id = msg.get("message_id")
        thread_id = msg.get("message_thread_id")
        parts = str(cb.get("data") or "").split(":")
        if len(parts) != 3:
            self.tg.answer_cb(cb_id)
            return
        scope, action, rid = parts

        if scope == "u":
            if rid not in self.storage.get_user_routers(uid) and not self.is_admin(uid):
                self.tg.answer_cb(cb_id, tr('Нет доступа к этому роутеру.'), alert=True)
                return
            self._awaiting_support.discard(uid)
            self._user_active_router[uid] = rid
            if action == "status":
                self.tg.answer_cb(cb_id)
                self.tg.edit_msg(chat_id, msg_id, self.format_status(rid), reply_markup=self.user_menu_kb(rid, uid=uid))
            elif action == "switch":
                self.tg.answer_cb(cb_id)
                rids = self.storage.get_user_routers(uid)
                btns = [[{"text": f"{'✅ ' if r == rid else '📡 '}{r}", "callback_data": f"u:status:{r}"}] for r in rids]
                btns.append([{"text": tr('⬅️ Назад'), "callback_data": f"u:status:{rid}"}])
                self.tg.edit_msg(chat_id, msg_id, tr('🔀 <b>Выберите роутер:</b>'), reply_markup={"inline_keyboard": btns})
            elif action == "wifi":
                self.tg.answer_cb(cb_id, tr('Загружаю Wi-Fi...'))
                _, wmsg = self.diag.get_wifi_info(rid)
                self.tg.edit_msg(chat_id, msg_id, wmsg, reply_markup=self.user_back_kb(rid))
            elif action == "billing":
                self.tg.answer_cb(cb_id, tr('Проверяю подписку...'))
                self.tg.edit_msg(chat_id, msg_id, self.format_billing(rid), reply_markup=self.user_back_kb(rid, include_billing_url=True))
            elif action == "check":
                self.tg.answer_cb(cb_id, tr('Проверяю соединение (5–10 сек)...'))
                self.tg.edit_msg(chat_id, msg_id, tr('⏳ <b>Проверяю интернет на вашем роутере...</b>\n\nОбычно это занимает 5–10 секунд.'))
                d = self.diag.run_vpn_check(rid)
                txt, needs_fix = self._format_user_check_result(rid, d)
                self.tg.edit_msg(chat_id, msg_id, txt, reply_markup=self.user_back_kb(rid, include_repair=needs_fix))
            elif action == "repair":
                now = time.time()
                last = self._cooldowns.get((rid, "repair"), 0.0)
                cd = self.cfg.repair_cooldown_sec
                if not self.is_admin(uid) and now - last < cd:
                    self.tg.answer_cb(cb_id, tr('Подождите ещё {last} сек.', last=int(cd - (now - last))), alert=True)
                    return
                self._cooldowns[(rid, "repair")] = now
                self.tg.answer_cb(cb_id, tr('Перезапускаю службу (15–20 сек)...'))
                self.tg.edit_msg(chat_id, msg_id, tr('🔧 <b>Перезапускаю службу на роутере...</b>\n\nWi-Fi не отключится. Подождите 15–20 секунд.'))
                if "podkop" in self.diag.enabled_actions:
                    ok_p, out_p = self.diag.repair_podkop(rid)
                else:
                    ok_p, out_p = self.diag.repair_dns(rid)
                self.storage.log_audit(uid, rid, "user_repair", ok_p, out_p)
                d = self.diag.run_vpn_check(rid)
                txt, needs_fix = self._format_user_check_result(rid, d)
                self.tg.edit_msg(chat_id, msg_id, txt, reply_markup=self.user_back_kb(rid, include_repair=needs_fix))
                if needs_fix:
                    grp = self.get_admin_group_id()
                    if grp:
                        tid = self.ensure_router_topic(rid)
                        self.tg.send_msg(
                            grp,
                            tr('🚨 <b>Авто-тикет:</b> клиент @{uname} запустил перезапуск на <code>{rid}</code>, но проблема сохранилась.\n\n{d}', uname=html.escape(uname), rid=html.escape(rid), d=format_diag_report(rid, d)),
                            reply_markup=self.admin_router_kb(rid),
                            thread_id=tid,
                        )
                    self.webhooks.emit("support.ticket_created", {"router_id": rid, "telegram_id": uid, "username": uname, "source": "auto_repair_failed"})
            elif action == "support":
                self.tg.answer_cb(cb_id)
                self._awaiting_support.add(uid)
                kb = {"inline_keyboard": [[{"text": tr('❌ Отмена'), "callback_data": f"u:status:{rid}"}]]}
                self.tg.edit_msg(chat_id, msg_id, self.cfg.msg("support_prompt"), reply_markup=kb)
            return

        if not self.is_admin(uid):
            self.tg.answer_cb(cb_id, tr('Только для администратора.'), alert=True)
            return

        if scope == "adm":
            self._handle_admin_callback(cb_id, uid, chat_id, msg_id, thread_id, action, rid)
        elif scope == "unbind":
            target_rid = action
            target_uid = int(rid) if rid.isdigit() else 0
            deleted = self.storage.unbind_user(target_uid, router_id=target_rid)
            self.webhooks.emit("owner.unbound", {"router_id": target_rid, "telegram_id": target_uid, "deleted": deleted})
            self.tg.answer_cb(cb_id, tr('Пользователь отвязан') if deleted else tr('Уже отвязан'))
            self.tg.edit_msg(chat_id, msg_id, self.format_admin_router_card(target_rid), reply_markup=self.admin_router_kb(target_rid), thread_id=thread_id)
        elif scope == "bc":
            entry = self._pending_broadcast.pop(rid, None)
            if action == "cancel" or not entry or (time.time() - entry[1] > 900):
                self.tg.answer_cb(cb_id, tr('Отменено или устарело'))
                self.tg.edit_msg(chat_id, msg_id, tr('❌ Рассылка отменена (или истекло время подтверждения).'), thread_id=thread_id)
                return
            btext = entry[0]
            self.tg.answer_cb(cb_id, tr('Отправляю рассылку...'))
            uids = self.storage.list_distinct_owner_ids(self.cfg.admin_ids)
            sent, blocked = 0, 0
            prefix = self.cfg.msg("broadcast_prefix")
            for oid in uids:
                res = self.tg.send_msg(oid, f"{prefix}\n\n{html.escape(btext)}")
                if res.get("ok"):
                    sent += 1
                elif res.get("error_code") == 403:
                    blocked += 1
                if self.cfg.broadcast_delay_sec > 0:
                    time.sleep(self.cfg.broadcast_delay_sec)
            kb = {"inline_keyboard": [[{"text": tr('⬅️ В панель'), "callback_data": "adm:menu:0"}]]}
            self.tg.edit_msg(chat_id, msg_id, tr('✅ <b>Рассылка завершена</b>\nДоставлено: <b>{sent}/{uids}</b> (заблокировали: {blocked}).', sent=sent, uids=len(uids), blocked=blocked), reply_markup=kb, thread_id=thread_id)
        elif scope == "rb":
            entry = self._pending_rebind.pop(rid, None)
            if action == "cancel" or not entry or (time.time() - entry[2] > 900):
                self.tg.answer_cb(cb_id, tr('Отменено или устарело'))
                self.tg.edit_msg(chat_id, msg_id, tr('❌ Перенос отменён (или истекло время подтверждения).'), thread_id=thread_id)
                return
            old_id, new_id, _ = entry
            res = self.storage.rebind_router(old_id, new_id)
            self.storage.log_audit(uid, new_id, "rebind", bool(res.get("ok")), f"{old_id} -> {new_id}: {res.get('error') or 'ok'}")
            if not res.get("ok"):
                self.tg.answer_cb(cb_id, tr('Конфликт переноса'), alert=True)
                self.tg.edit_msg(chat_id, msg_id, tr('❌ Не удалось перенести <code>{old_id}</code> → <code>{new_id}</code>:\n{error}', old_id=html.escape(old_id), new_id=html.escape(new_id), error=html.escape(str(res.get('error') or ''))), thread_id=thread_id)
                return
            notified = 0
            if action == "notify":
                for oid, _ in res.get("moved_owners") or []:
                    self._user_active_router[oid] = new_id
                    if self.tg.send_msg(
                        oid,
                        tr('🔄 <b>Ваш роутер обновлён!</b>\nТеперь к вашему аккаунту привязан роутер <code>{new_id}</code>.', new_id=html.escape(new_id)),
                        reply_markup=self.user_menu_kb(new_id, uid=oid),
                    ).get("ok"):
                        notified += 1
            self.tg.answer_cb(cb_id, tr('Перенос выполнен'))
            kb = {"inline_keyboard": [[{"text": tr('📡 Открыть {new_id}', new_id=new_id), "callback_data": f"adm:router:{new_id}"}, {"text": tr('🎛 В панель'), "callback_data": "adm:menu:0"}]]}
            self.tg.edit_msg(
                chat_id,
                msg_id,
                tr('✅ <b>Перенос завершён:</b> <code>{old_id}</code> → <code>{new_id}</code>\n• Владельцев перенесено: <b>{moved_owners}</b>', old_id=html.escape(old_id), new_id=html.escape(new_id), moved_owners=len(res.get('moved_owners') or []))
                + (tr(' (уведомлено: {notified})', notified=notified) if action == "notify" else "")
                + tr("\n• Подписка перенесена: <b>{sub_moved}</b>", sub_moved=tr('да') if (res.get('moved_sub') or res.get('moved_ext_sub')) else tr('нет')),
                reply_markup=kb,
                thread_id=thread_id,
            )
        elif scope == "fix":
            self._handle_fix_callback(cb_id, uid, chat_id, msg_id, thread_id, action, rid)

    def _handle_admin_callback(self, cb_id: str, uid: int, chat_id: int, msg_id: int | None, thread_id: int | None, action: str, rid: str) -> None:
        if action == "menu":
            self.tg.answer_cb(cb_id)
            dash, on, tot = self.format_admin_dashboard()
            self.tg.edit_msg(chat_id, msg_id, dash, reply_markup=self.admin_main_kb(online_cnt=on, total_cnt=tot, uid=uid), thread_id=thread_id)
        elif action == "fleet":
            self.tg.answer_cb(cb_id)
            self._send_fleet(chat_id, msg_id, thread_id, filt=rid if rid in ("all", "on", "off", "prob") else "all")
        elif action == "health":
            self.tg.answer_cb(cb_id)
            kb = {"inline_keyboard": [[{"text": tr('📡 К парку'), "callback_data": "adm:fleet:all"}, {"text": tr('🔄 Обновить'), "callback_data": "adm:health:0"}], [{"text": tr('⬅️ В панель'), "callback_data": "adm:menu:0"}]]}
            self.tg.edit_msg(chat_id, msg_id, self.format_health_summary(), reply_markup=kb, thread_id=thread_id)
        elif action == "audit":
            self.tg.answer_cb(cb_id)
            kb = {"inline_keyboard": [[{"text": tr('🔄 Обновить'), "callback_data": "adm:audit:0"}, {"text": tr('⬅️ В панель'), "callback_data": "adm:menu:0"}]]}
            self.tg.edit_msg(chat_id, msg_id, self.format_audit_log(), reply_markup=kb, thread_id=thread_id)
        elif action == "rsub":
            self.tg.answer_cb(cb_id, tr('Проверяю подписку...'))
            kb = {"inline_keyboard": [[{"text": tr('⬅️ Карточка роутера'), "callback_data": f"adm:router:{rid}"}, {"text": tr('🎛 В панель'), "callback_data": "adm:menu:0"}]]}
            self.tg.edit_msg(chat_id, msg_id, self.format_billing(rid), reply_markup=kb, thread_id=thread_id)
        elif action == "router":
            self.tg.answer_cb(cb_id)
            self.tg.edit_msg(chat_id, msg_id, self.format_admin_router_card(rid), reply_markup=self.admin_router_kb(rid), thread_id=thread_id)
        elif action in ("modules", "license"):
            self.tg.answer_cb(cb_id)
            kb = {"inline_keyboard": [[{"text": tr('⬅️ В панель'), "callback_data": "adm:menu:0"}]]}
            self.tg.edit_msg(chat_id, msg_id, self.format_modules(), reply_markup=kb, thread_id=thread_id)
        elif action == "servers":
            self.tg.answer_cb(cb_id, tr('Проверяю серверы...'))
            kb = {"inline_keyboard": [[{"text": tr('🔄 Повторить'), "callback_data": "adm:servers:0"}, {"text": tr('⬅️ В панель'), "callback_data": "adm:menu:0"}]]}
            self.tg.edit_msg(chat_id, msg_id, self.check_all_servers(), reply_markup=kb, thread_id=thread_id)
        elif action == "expiring":
            self.tg.answer_cb(cb_id, tr('Проверяю подписки...'))
            kb = {"inline_keyboard": [[{"text": tr('🔄 Обновить'), "callback_data": "adm:expiring:0"}, {"text": tr('⬅️ В панель'), "callback_data": "adm:menu:0"}]]}
            self.tg.edit_msg(chat_id, msg_id, self.check_expiring_subs(notify_clients=False), reply_markup=kb, thread_id=thread_id)
        elif action == "owners":
            self.tg.answer_cb(cb_id)
            self._send_owners(chat_id, msg_id, thread_id)
        elif action == "bindmenu":
            self.tg.answer_cb(cb_id)
            self.tg.edit_msg(chat_id, msg_id, tr('🔗 <b>Привязка клиента</b>\n\nВыберите роутер, чтобы создать одноразовую ссылку (действует 7 дней):'), reply_markup=self.build_bind_kb(self.inventory.list_routers()), thread_id=thread_id)
        elif action == "genbind":
            self.tg.answer_cb(cb_id, tr('Ссылка создана'))
            link = self._generate_bind_link(rid)
            kb = {"inline_keyboard": [[{"text": tr('📡 Карточка роутера'), "callback_data": f"adm:router:{rid}"}, {"text": tr('⬅️ В панель'), "callback_data": "adm:menu:0"}]]}
            self.tg.edit_msg(chat_id, msg_id, tr('🔗 <b>Одноразовая ссылка для <code>{rid}</code></b> (7 дней):\n\n<code>{link}</code>\n\nПерешлите её клиенту.', rid=html.escape(rid), link=link), reply_markup=kb, thread_id=thread_id)
        elif action == "refresh":
            self.tg.answer_cb(cb_id, tr('Обновляю меню...'))
            rows = [(r, o) for r, o, _ in self.storage.list_all_owners() if not self.is_admin(o)]
            sent = 0
            for rid_r, oid in rows:
                if self.tg.send_msg(oid, tr('✨ <b>Меню роутера <code>{rid_r}</code> обновлено!</b>', rid_r=html.escape(rid_r)), reply_markup=self.user_menu_kb(rid_r, uid=oid)).get("ok"):
                    sent += 1
                if self.cfg.broadcast_delay_sec > 0:
                    time.sleep(self.cfg.broadcast_delay_sec)
            kb = {"inline_keyboard": [[{"text": tr('⬅️ В панель'), "callback_data": "adm:menu:0"}]]}
            self.tg.edit_msg(chat_id, msg_id, tr('✅ Обновлённое меню отправлено: <b>{sent}/{rows}</b>.', sent=sent, rows=len(rows)), reply_markup=kb, thread_id=thread_id)
        elif action == "bchelp":
            self.tg.answer_cb(cb_id)
            kb = {"inline_keyboard": [[{"text": tr('⬅️ В панель'), "callback_data": "adm:menu:0"}]]}
            self.tg.edit_msg(chat_id, msg_id, tr('📢 <b>Массовая рассылка клиентам</b>\n\nОтправьте команду:\n<code>/broadcast Ваш текст сообщения</code>\n\nБот сначала покажет предпросмотр и количество получателей.'), reply_markup=kb, thread_id=thread_id)
        elif action == "addrouter":
            self.tg.answer_cb(cb_id)
            self._start_add_router_prompt(chat_id, msg_id, uid, thread_id)
        elif action == "addcancel":
            self._pending_add_router.pop(uid, None)
            self.tg.answer_cb(cb_id, tr('Отменено'))
            self._send_fleet(chat_id, msg_id, thread_id)
        elif action == "mobile":
            self.tg.answer_cb(cb_id)
            self._send_mobile_connect(chat_id, msg_id, uid, thread_id)

    def _send_mobile_connect(self, chat_id: int, msg_id: int | None, uid: int, thread_id: int | None) -> None:
        kb = {"inline_keyboard": [[{"text": tr('⬅️ В панель'), "callback_data": "adm:menu:0"}]]}
        if chat_id != uid:
            rows_grp: list[list[dict[str, Any]]] = []
            if self.tg.bot_username:
                rows_grp.append([{"text": tr('💬 Открыть личный чат с ботом'), "url": f"https://t.me/{self.tg.bot_username}?start=mobile"}])
            rows_grp.append([{"text": tr('⬅️ В панель'), "callback_data": "adm:menu:0"}])
            self.tg.edit_msg(chat_id, msg_id, tr('🔒 Из соображений безопасности ссылки подключения к приложению выдаются <b>только в личном чате с ботом</b>.\n\nНажмите кнопку ниже — откроется личка с ботом и сразу появятся ссылки:'), reply_markup={"inline_keyboard": rows_grp}, thread_id=thread_id)
            return
        int_cfg = self.cfg.raw.get("integration") or {}
        pub_url = str(int_cfg.get("public_api_url") or "").strip().rstrip("/")
        tok = self.cfg.integration_api_token
        if not pub_url or not tok:
            self.tg.edit_msg(chat_id, msg_id, tr('⚠️ Для 1-тап входа укажите <code>integration.public_api_url</code> в <code>config.yaml</code> и <code>WRTDESK_INTEGRATION_TOKEN</code> в <code>.env</code>.'), reply_markup=kb, thread_id=thread_id)
            return
        ios_url = f"{pub_url}/api/v1/app#token={urllib.parse.quote(tok, safe='')}"
        android_url = f"wrtdesk://connect?url={urllib.parse.quote(pub_url, safe='')}&token={urllib.parse.quote(tok, safe='')}"
        kb_mob = {
            "inline_keyboard": [
                [{"text": tr('🌐 Открыть веб-панель (ПК / iPhone / Mac)'), "url": ios_url}],
                [{"text": tr('⬅️ В панель'), "callback_data": "adm:menu:0"}],
            ]
        }
        txt = (
            tr('📱 <b>Веб-панель и приложения {brand_name}</b>\n━━━━━━━━━━━━━━━━━━━━\n💻 <b>ПК (Chrome / Edge / Firefox / Safari) и 🍏 Apple (PWA):</b>\nНажмите кнопку <b>«🌐 Открыть веб-панель»</b> ниже — вход сработает в 1 клик (на iPhone/iPad затем нажмите «Поделиться → На экран «Домой»»).\n\n🤖 <b>Android (WrtDesk APK):</b>\nНажмите или скопируйте ссылку для автонастройки приложения в 1 тап:\n<code>{android_url}</code>\n\n🔒 <i>Ссылки и кнопка содержат админ-токен — никому их не пересылайте.</i>', brand_name=html.escape(self.cfg.brand_name), android_url=html.escape(android_url))
        )
        self.tg.edit_msg(chat_id, msg_id, txt, reply_markup=kb_mob, thread_id=thread_id)

    def _start_add_router_prompt(self, chat_id: int, msg_id: int | None, uid: int, thread_id: int | None) -> None:
        self._pending_add_router[uid] = {"stage": "await_id", "ts": time.time()}
        kb = {"inline_keyboard": [[{"text": tr('❌ Отмена'), "callback_data": "adm:addcancel:0"}]]}
        txt = (
            tr('➕ <b>Добавление нового роутера</b> (шаг 1 из 2)\n━━━━━━━━━━━━━━━━━━━━\nОтправьте короткий ID роутера (латиница, цифры, <code>-</code>, <code>_</code>).\nНапример: <code>office-ax3000</code>')
        )
        self.tg.edit_msg(chat_id, msg_id, txt, reply_markup=kb, thread_id=thread_id)

    def _build_add_router_cmd(self, router_id: str, port: int) -> tuple[bool, str]:
        prov = self.cfg.raw.get("agent_provisioning") or {}
        server_host = str(prov.get("server_host") or "").strip()
        if not server_host:
            return False, tr('Не задан <code>agent_provisioning.server_host</code> в <code>config.yaml</code>.')
        server_user = str(prov.get("server_user") or "root").strip()
        server_ssh_port = int(prov.get("server_ssh_port") or 22)
        int_cfg = self.cfg.raw.get("integration") or {}
        api_port = int(prov.get("api_port") or int_cfg.get("bind_port") or 21090)
        base_url = str(prov.get("installer_base_url") or "https://raw.githubusercontent.com/Blackorange0110/wrtdesk/main/agent").rstrip("/")
        agent_tok = self.cfg.agent_token or self.cfg.integration_api_token
        if not agent_tok:
            return False, tr('Не задан <code>WRTDESK_AGENT_TOKEN</code> в <code>.env</code>.')

        server_pubkey = ""
        key_path = str((self.cfg.raw.get("ssh") or {}).get("default_key") or "").strip()
        if key_path:
            pub_file = Path(key_path + ".pub")
            if pub_file.exists():
                server_pubkey = pub_file.read_text(encoding="utf-8").strip().splitlines()[0].strip()

        env_parts = [
            f"SERVER_HOST={shlex.quote(server_host)}",
            f"SERVER_USER={shlex.quote(server_user)}",
            f"SERVER_SSH_PORT={server_ssh_port}",
            f"API_PORT={api_port}",
            f"ROUTER_ID={shlex.quote(router_id)}",
            f"TUNNEL_PORT={port}",
            f"WRTDESK_AGENT_TOKEN={shlex.quote(agent_tok)}",
        ]
        if server_pubkey:
            env_parts.append(f"SERVER_PUBKEY={shlex.quote(server_pubkey)}")

        cmd = (
            f"curl -fsSL {shlex.quote(base_url + '/wrtdesk-agent.sh')} -o /usr/bin/wrtdesk-agent.sh && "
            f"chmod +x /usr/bin/wrtdesk-agent.sh && "
            f"curl -fsSL {shlex.quote(base_url + '/install-agent.sh')} | "
            f"{' '.join(env_parts)} sh"
        )
        return True, cmd

    def _start_add_router_step2(self, chat_id: int, msg_id: int | None, uid: int, raw_rid: str, thread_id: int | None) -> None:
        rid = raw_rid.strip()
        if not is_valid_router_id(rid):
            kb = {"inline_keyboard": [[{"text": tr('❌ Отмена'), "callback_data": "adm:addcancel:0"}]]}
            self.tg.edit_msg(chat_id, msg_id, tr('❌ Некорректный ID роутера. Используйте только латиницу, цифры, <code>-</code>, <code>_</code>, <code>.</code> (до 44 символов).'), reply_markup=kb, thread_id=thread_id)
            return
        prov = self.cfg.raw.get("agent_provisioning") or {}
        p_start = int(prov.get("port_range_start") or 20101)
        p_end = int(prov.get("port_range_end") or 20999)
        port = self.storage.allocate_next_ssh_port(rid, start=p_start, end=p_end)
        ok, cmd_or_err = self._build_add_router_cmd(rid, port)
        if not ok:
            self._pending_add_router.pop(uid, None)
            self.tg.edit_msg(chat_id, msg_id, f"❌ {cmd_or_err}", thread_id=thread_id)
            return
        self.storage.reserve_managed_router(rid, port)
        self._pending_add_router[uid] = {"stage": "await_pubkey", "router_id": rid, "port": port, "ts": time.time()}
        kb = {"inline_keyboard": [[{"text": tr('❌ Отмена'), "callback_data": "adm:addcancel:0"}]]}
        txt = (
            tr('➕ <b>Подключение <code>{rid}</code></b> (порт <code>{port}</code>) — шаг 2 из 2\n━━━━━━━━━━━━━━━━━━━━\n1️⃣ Выполните команду по SSH на роутере:\n\n<pre>{cmd_or_err}</pre>\n\n2️⃣ В конце вывода роутер напечатает строку <code>TUNNEL_PUBKEY:ssh-ed25519 ...</code>.\nСкопируйте её и отправьте сюда — я сам безопасно пропишу уникальный ключ с правами <code>restrict,port-forwarding</code>.', rid=html.escape(rid), port=port, cmd_or_err=html.escape(cmd_or_err))
        )
        self.tg.edit_msg(chat_id, msg_id, txt, reply_markup=kb, thread_id=thread_id)

    def _install_agent_pubkey(self, router_id: str, port: int, raw_text: str) -> tuple[bool, str]:
        cleaned = raw_text.strip()
        if cleaned.startswith("TUNNEL_PUBKEY:"):
            cleaned = cleaned[len("TUNNEL_PUBKEY:") :].strip()
        # Take first non-empty line in case user copied extra blank lines
        lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]
        if len(lines) != 1 or not SSH_PUBKEY_RE.match(lines[0]):
            return False, tr('Неверный формат публичного SSH-ключа. Ожидается одна строка вида <code>ssh-ed25519 AAAA...</code>.')
        key_parts = lines[0].split()
        pubkey_core = f"{key_parts[0]} {key_parts[1]}"

        prov = self.cfg.raw.get("agent_provisioning") or {}
        int_cfg = self.cfg.raw.get("integration") or {}
        api_port = int(prov.get("api_port") or int_cfg.get("bind_port") or 21090)
        ak_path = Path(str(prov.get("authorized_keys_path") or "/root/.ssh/authorized_keys"))
        marker = f"wrtdesk-agent-{router_id}"
        entry = (
            f'restrict,port-forwarding,permitlisten="127.0.0.1:{port}",'
            f'permitopen="127.0.0.1:{api_port}",command="/bin/false" {pubkey_core} {marker}'
        )
        try:
            ak_path.parent.mkdir(parents=True, exist_ok=True)
            existing = ak_path.read_text(encoding="utf-8").splitlines() if ak_path.exists() else []
            filtered = [ln for ln in existing if not ln.rstrip().endswith(f" {marker}")]
            filtered.append(entry)
            tmp_path = ak_path.with_suffix(".wrtdesk.tmp")
            tmp_path.write_text("\n".join(filtered) + "\n", encoding="utf-8")
            tmp_path.replace(ak_path)
            return True, tr('Ключ <code>{marker}</code> (порт <code>{port}</code>) установлен.', marker=html.escape(marker), port=port)
        except Exception as e:
            return False, tr('Ошибка записи <code>{ak_path}</code>: {e}', ak_path=html.escape(str(ak_path)), e=html.escape(str(e)))

    def _handle_pending_add_router(self, chat_id: int, uid: int, text: str) -> bool:
        st = self._pending_add_router.get(uid)
        if not st:
            return False
        if time.time() - float(st.get("ts") or 0) > 1800:
            self._pending_add_router.pop(uid, None)
            return False
        stage = st.get("stage")
        if stage == "await_id":
            self._start_add_router_step2(chat_id, None, uid, text, None)
            return True
        if stage == "await_pubkey":
            rid = str(st["router_id"])
            port = int(st["port"])
            ok, msg = self._install_agent_pubkey(rid, port, text)
            self.storage.log_audit(uid, rid, "add_router_key", ok, msg[:200])
            if not ok:
                kb = {"inline_keyboard": [[{"text": tr('❌ Отмена'), "callback_data": "adm:addcancel:0"}]]}
                self.tg.send_msg(chat_id, tr('❌ {msg}\n\nПопробуйте ещё раз или нажмите «Отмена».', msg=msg), reply_markup=kb)
                return True
            self._pending_add_router.pop(uid, None)
            kb = {"inline_keyboard": [[{"text": tr('📡 Открыть парк'), "callback_data": "adm:fleet:all"}, {"text": tr('🎛 В панель'), "callback_data": "adm:menu:0"}]]}
            self.tg.send_msg(
                chat_id,
                tr('✅ {msg}\n\nТуннель роутера <code>{rid}</code> подключится автоматически в течение 10–15 секунд.', msg=msg, rid=html.escape(rid)),
                reply_markup=kb,
            )
            return True
        return False

    def _handle_fix_callback(self, cb_id: str, uid: int, chat_id: int, msg_id: int | None, thread_id: int | None, action: str, rid: str) -> None:
        if action == "auto":
            self.tg.answer_cb(cb_id, tr('Запускаю автопочинку...'))
            self.tg.edit_msg(chat_id, msg_id, tr('🛠 <b>Выполняю автопочинку <code>{rid}</code>...</b>', rid=html.escape(rid)), thread_id=thread_id)
            ok, report = self.diag.auto_repair(rid)
            self.storage.log_audit(uid, rid, "auto_repair", ok, report[:200])
            self.tg.edit_msg(chat_id, msg_id, report, reply_markup=self.admin_router_kb(rid), thread_id=thread_id)
        elif action == "diag":
            self.tg.answer_cb(cb_id, tr('Запускаю диагностику...'))
            self.tg.edit_msg(chat_id, msg_id, tr('🔍 <b>Проверяю <code>{rid}</code>...</b>', rid=html.escape(rid)), thread_id=thread_id)
            d = self.diag.run_vpn_check(rid)
            self.tg.edit_msg(chat_id, msg_id, format_diag_report(rid, d), reply_markup=self.admin_router_kb(rid), thread_id=thread_id)
        elif action == "podkop":
            self.tg.answer_cb(cb_id, tr('Перезапускаю VPN-службу...'))
            self.tg.edit_msg(chat_id, msg_id, tr('🔄 <b>Перезапускаю Podkop/Tachyon на <code>{rid}</code>...</b>', rid=html.escape(rid)), thread_id=thread_id)
            ok, out = self.diag.repair_podkop(rid)
            self.storage.log_audit(uid, rid, "routing_restart", ok, out)
            d = self.diag.run_vpn_check(rid)
            self.tg.edit_msg(chat_id, msg_id, f"{'✅' if ok else '❌'} <b>VPN restart ({html.escape(rid)})</b>\n\n{format_diag_report(rid, d)}", reply_markup=self.admin_router_kb(rid), thread_id=thread_id)
        elif action == "lists":
            self.tg.answer_cb(cb_id, tr('Обновляю списки...'))
            self.tg.edit_msg(chat_id, msg_id, tr('📥 <b>Обновляю списки на <code>{rid}</code>...</b>', rid=html.escape(rid)), thread_id=thread_id)
            ok, out = self.diag.update_lists(rid)
            self.storage.log_audit(uid, rid, "list_update", ok, out)
            self.tg.edit_msg(chat_id, msg_id, tr('{ok} <b>Обновление списков ({rid}):</b>\n<code>{out}</code>', ok='✅' if ok else '❌', rid=html.escape(rid), out=html.escape(out)), reply_markup=self.admin_router_kb(rid), thread_id=thread_id)
        elif action == "proxies":
            self.tg.answer_cb(cb_id, tr('Читаю прокси-узлы...'))
            ok, out = self.diag.get_proxy_nodes(rid)
            self.tg.edit_msg(chat_id, msg_id, f"<pre>{html.escape(out)}</pre>", reply_markup=self.admin_router_kb(rid), thread_id=thread_id)
        elif action == "gcheck":
            self.tg.answer_cb(cb_id, tr('Запускаю Global Check...'))
            ok, out = self.diag.get_global_check(rid)
            self.tg.edit_msg(chat_id, msg_id, f"<pre>{html.escape(out)}</pre>", reply_markup=self.admin_router_kb(rid), thread_id=thread_id)
        elif action == "backup":
            self.tg.answer_cb(cb_id, tr('Снимаю бэкап OpenWrt...'))
            self.tg.edit_msg(chat_id, msg_id, tr('💾 <b>Снимаю бэкап конфигурации <code>{rid}</code>...</b>', rid=html.escape(rid)), thread_id=thread_id)
            ok, fp, summ = self.diag.backup_router(rid, self.cfg.data_dir / "backups")
            self.storage.log_audit(uid, rid, "backup", ok, summ[:200])
            if not ok or not fp:
                self.tg.edit_msg(chat_id, msg_id, tr('❌ <b>Бэкап <code>{rid}</code> не удался:</b>\n<code>{summ}</code>', rid=html.escape(rid), summ=html.escape(summ)), reply_markup=self.admin_router_kb(rid), thread_id=thread_id)
                return
            doc_res = self.tg.send_document(
                chat_id,
                fp,
                caption=tr('💾 <b>Бэкап <code>{rid}</code></b>\n{summ}', rid=html.escape(rid), summ=html.escape(summ)),
                thread_id=thread_id,
            )
            note = tr('Архив отправлен в чат и сохранён на сервере (ротация 5 шт.).') if doc_res.get("ok") else tr('Сохранён на сервере, но отправка в Telegram не удалась: {description}', description=html.escape(str(doc_res.get('description') or '')))
            self.tg.edit_msg(chat_id, msg_id, f"✅ <b>{html.escape(summ)}</b>\n{note}", reply_markup=self.admin_router_kb(rid), thread_id=thread_id)
        elif action == "split5g":
            self.tg.answer_cb(cb_id, tr('Разделяю 5 GHz...'))
            ok, out = self.diag.repair_split5g(rid)
            self.storage.log_audit(uid, rid, "split5g", ok, out)
            self.tg.edit_msg(chat_id, msg_id, f"{'✅' if ok else '❌'} <b>Split 5G ({html.escape(rid)}):</b> <code>{html.escape(out)}</code>", reply_markup=self.admin_router_kb(rid), thread_id=thread_id)
        elif action == "dns":
            self.tg.answer_cb(cb_id, tr('Перезапускаю dnsmasq...'))
            ok, out = self.diag.repair_dns(rid)
            self.storage.log_audit(uid, rid, "dns_restart", ok, out)
            self.tg.edit_msg(chat_id, msg_id, f"{'✅' if ok else '❌'} <b>dnsmasq restart ({html.escape(rid)})</b>", reply_markup=self.admin_router_kb(rid), thread_id=thread_id)
        elif action == "logs":
            self.tg.answer_cb(cb_id, tr('Читаю логи и RAM...'))
            ok, out = self.diag.get_router_logs(rid)
            self.storage.log_audit(uid, rid, "logs", ok, "ok" if ok else out[:120])
            if not ok:
                txt = tr('❌ Не удалось получить логи <code>{rid}</code>:\n<code>{out}</code>', rid=html.escape(rid), out=html.escape(out[:300]))
            else:
                mem, ov, la = "—", "—", "—"
                log_part = out
                if "---LOGS---" in out:
                    head, log_part = out.split("---LOGS---", 1)
                    for ln in head.splitlines():
                        if ln.startswith("MEM="):
                            mem = ln[4:].strip()
                        elif ln.startswith("OV="):
                            ov = ln[3:].strip()
                        elif ln.startswith("LA="):
                            la = ln[3:].strip()
                txt = (
                    tr("📋 <b>Ресурсы и логи <code>{rid}</code></b>\n", rid=html.escape(rid)) +
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"• RAM: <code>{html.escape(mem)}</code>\n"
                    f"• Overlay: <code>{html.escape(ov)}</code>\n"
                    f"• Load: <code>{html.escape(la)}</code>\n\n"
                    f"<pre>{html.escape(log_part.strip()[-1800:] or tr('логов нет'))}</pre>"
                )
            self.tg.edit_msg(chat_id, msg_id, txt, reply_markup=self.admin_router_kb(rid), thread_id=thread_id)
        elif action == "reboot_ask":
            self.tg.answer_cb(cb_id)
            kb = {
                "inline_keyboard": [
                    [
                        {"text": tr('✅ Да, перезагрузить'), "callback_data": f"fix:reboot_yes:{rid}"},
                        {"text": tr('❌ Отмена'), "callback_data": f"adm:router:{rid}"},
                    ]
                ]
            }
            self.tg.edit_msg(
                chat_id,
                msg_id,
                tr('⚠️ <b>Подтверждение перезагрузки</b>\n\nРоутер <code>{rid}</code> будет недоступен ~1–2 минуты. Продолжить?', rid=html.escape(rid)),
                reply_markup=kb,
                thread_id=thread_id,
            )
        elif action == "reboot_yes":
            self.tg.answer_cb(cb_id, tr('Отправляю reboot...'))
            ok, out = self.diag.reboot_router(rid)
            self.storage.log_audit(uid, rid, "reboot", ok, out)
            txt = tr('🔄 <b>Команда перезагрузки отправлена на <code>{rid}</code>.</b>\nОбычно возвращается в сеть через 1–2 минуты.', rid=html.escape(rid)) if ok else tr('❌ Ошибка перезагрузки <code>{rid}</code>: <code>{out}</code>', rid=html.escape(rid), out=html.escape(out[:200]))
            self.tg.edit_msg(chat_id, msg_id, txt, reply_markup=self.admin_router_kb(rid), thread_id=thread_id)

    # ---------------- Monitor & Run ----------------

    def _touch_heartbeat(self) -> None:
        try:
            self.cfg.heartbeat_path.write_text(str(int(time.time())), encoding="utf-8")
        except Exception:
            pass

    def monitor_once(self) -> None:
        grp = self.get_admin_group_id()
        sched = self.cfg.raw.get("scheduler", {})
        min_age = int(sched.get("offline_min_age_sec", 1200))
        max_age = int(sched.get("offline_max_age_sec", 86400))
        check_hour = int(sched.get("daily_expiry_check_hour", 11))

        if grp:
            routers = self.inventory.list_routers()
            for rid, r in routers.items():
                was_off, _ = self.storage.get_alert_state(rid)
                if not r.online and min_age <= r.age_s <= max_age and not was_off:
                    tid = self.ensure_router_topic(rid)
                    self.tg.send_msg(grp, tr('🔴 Роутер <b><code>{rid}</code></b> ушёл в оффлайн ({age_s} мин назад).', rid=html.escape(rid), age_s=r.age_s // 60), thread_id=tid)
                    self.storage.set_alert_state(rid, 1)
                    self.webhooks.emit("router.offline", {"router_id": rid, "age_s": r.age_s})
                elif r.online and was_off:
                    tid = self.ensure_router_topic(rid)
                    self.tg.send_msg(grp, tr('🟢 Роутер <b><code>{rid}</code></b> вернулся в сеть!', rid=html.escape(rid)), thread_id=tid)
                    self.storage.set_alert_state(rid, 0)
                    self.webhooks.emit("router.online", {"router_id": rid})

            now_local = datetime.now(self.cfg.tz)
            today_str = now_local.strftime("%Y-%m-%d")
            if self.billing_enabled and now_local.hour == check_hour and self.storage.get_setting("last_expiry_check_day") != today_str:
                self.storage.set_setting("last_expiry_check_day", today_str)
                rep = self.check_expiring_subs(notify_clients=True)
                if tr('Истекающие подписки') in rep:
                    self.tg.send_msg(grp, rep)

            if bool(sched.get("auto_backup_enabled", False)):
                bk_day = int(sched.get("weekly_backup_day", 6))  # 6 = Sunday
                bk_hour = int(sched.get("weekly_backup_hour", 4))
                week_tag = now_local.strftime("%Y-W%W")
                if now_local.weekday() == bk_day and now_local.hour == bk_hour and self.storage.get_setting("last_weekly_backup") != week_tag:
                    self.storage.set_setting("last_weekly_backup", week_tag)
                    ok_cnt, total_on, failed = self.run_fleet_backup()
                    summary = tr('💾 <b>Плановый бэкап парка ({week_tag}):</b> {ok_cnt}/{total_on} OK', week_tag=week_tag, ok_cnt=ok_cnt, total_on=total_on)
                    if failed:
                        summary += tr('\n⚠️ Ошибки: <code>{failed}</code>', failed=html.escape(', '.join(failed[:10])))
                    self.tg.send_msg(grp, summary)

    def run_fleet_backup(self) -> tuple[int, int, list[str]]:
        routers = [r for r in self.inventory.list_routers().values() if r.online]
        ok_cnt = 0
        failed: list[str] = []
        for r in routers:
            ok, _, summ = self.diag.backup_router(r.id, self.cfg.data_dir / "backups")
            self.storage.log_audit(0, r.id, "auto_backup", ok, summ[:200])
            if ok:
                ok_cnt += 1
            else:
                failed.append(r.id)
        return ok_cnt, len(routers), failed

    def _monitor_loop(self) -> None:
        interval = max(30, int(self.cfg.raw.get("scheduler", {}).get("monitor_interval_sec", 300)))
        self._stop_event.wait(30)
        while not self._stop_event.is_set():
            try:
                self.monitor_once()
            except Exception as e:
                log.warning("Monitor loop error: %s", e)
            self._stop_event.wait(interval)

    def run_forever(self) -> None:
        assert self.cfg.bot_token, "BOT_TOKEN is empty"
        self.init_identity()
        self._register_commands()

        def _handle_sig(*_: Any) -> None:
            self._stop_event.set()

        for sig in (signal.SIGTERM, signal.SIGINT):
            try:
                signal.signal(sig, _handle_sig)
            except ValueError:
                pass

        if self.integration_api is not None:
            self.integration_api.start()
        threading.Thread(target=self._monitor_loop, daemon=True).start()
        log.info(
            "WrtDesk started: @%s (id=%s) | v%s (MIT) | admins=%s",
            self.tg.bot_username,
            self.tg.bot_id,
            __version__,
            sorted(self.cfg.admin_ids),
        )
        offset = 0
        while not self._stop_event.is_set():
            self._touch_heartbeat()
            r = self.tg.get_updates(offset=offset, timeout=20)
            if not r.get("ok"):
                self._stop_event.wait(3)
                continue
            for upd in r.get("result") or []:
                offset = int(upd["update_id"]) + 1
                if "message" in upd:
                    threading.Thread(target=self.handle_message, args=(upd["message"],), daemon=True).start()
                elif "callback_query" in upd:
                    threading.Thread(target=self.handle_callback, args=(upd["callback_query"],), daemon=True).start()
