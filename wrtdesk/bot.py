"""Core WrtDesk Telegram bot runtime, handlers, keyboards and monitor loop."""
from __future__ import annotations

import html
import logging
import secrets
import threading
import time
from datetime import datetime, timezone
from typing import Any

from .config import AppConfig, is_valid_router_id
from .diagnostics import DiagnosticEngine, format_diag_report
from .http_client import HttpClient
from .inventory import CompositeInventory, RouterRecord, build_inventory
from .license import LicenseStatus, verify_license
from .storage import Storage
from .subscriptions import SubInfo, SubscriptionManager, build_subscriptions
from .telegram_api import TelegramClient

log = logging.getLogger("wrtdesk.bot")


def fmt_uptime(sec: int) -> str:
    if not sec:
        return "—"
    d, rem = divmod(int(sec), 86400)
    h, rem = divmod(rem, 3600)
    m = rem // 60
    return f"{d}д {h}ч {m}м" if d else f"{h}ч {m}м"


def _short_label(rid: str, limit: int = 18) -> str:
    return rid if len(rid) <= limit else rid[: limit - 1] + "…"


class WrtDeskBot:
    def __init__(self, cfg: AppConfig, *, tg_client: TelegramClient | None = None):
        self.cfg = cfg
        self.storage = Storage(cfg.db_path)
        if cfg.config_admin_group_id and not self.storage.get_setting("admin_group_id"):
            self.storage.set_setting("admin_group_id", str(cfg.config_admin_group_id))
        self.tg = tg_client or TelegramClient(cfg.bot_token)
        self.lic: LicenseStatus = verify_license(cfg.license_key)
        self.inventory: CompositeInventory = build_inventory(cfg, self.lic)
        self.subs: SubscriptionManager = build_subscriptions(cfg, self.lic)
        self.diag = DiagnosticEngine(cfg, self.inventory)

        self._cooldowns: dict[tuple[str, str], float] = {}
        self._pending_broadcast: dict[str, str] = {}
        self._user_active_router: dict[int, str] = {}
        self._stop_event = threading.Event()

    def init_identity(self) -> None:
        me = self.tg.get_me()
        if me.get("ok"):
            self.lic = verify_license(self.cfg.license_key, expected_bot_id=self.tg.bot_id)
            self.inventory = build_inventory(self.cfg, self.lic)
            self.subs = build_subscriptions(self.cfg, self.lic)
            self.diag = DiagnosticEngine(self.cfg, self.inventory)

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

    def user_menu_kb(self, router_id: str) -> dict[str, Any]:
        rows: list[list[dict[str, Any]]] = [
            [
                {"text": "📡 Статус роутера", "callback_data": f"u:status:{router_id}"},
                {"text": "🔍 Проверить сеть", "callback_data": f"u:check:{router_id}"},
            ],
            [
                {"text": "🔧 Починить (рестарт)", "callback_data": f"u:repair:{router_id}"},
                {"text": "📶 Мой Wi-Fi", "callback_data": f"u:wifi:{router_id}"},
            ],
        ]
        bill_row: list[dict[str, Any]] = [{"text": "⏳ Остаток дней", "callback_data": f"u:billing:{router_id}"}]
        if self.cfg.billing_url:
            bill_row.append({"text": "💰 Оплатить / Продлить", "url": self.cfg.billing_url})
        rows.append(bill_row)
        rows.append([{"text": "🆘 Написать мастеру", "callback_data": f"u:support:{router_id}"}])
        return {"inline_keyboard": rows}

    def admin_fix_kb(self, router_id: str) -> dict[str, Any]:
        rows: list[list[dict[str, Any]]] = [
            [{"text": "🛠 Автопочинка", "callback_data": f"fix:auto:{router_id}"}],
            [{"text": "🔍 Диагностика", "callback_data": f"fix:diag:{router_id}"}],
        ]
        if "podkop" in self.diag.enabled_actions:
            rows[1].append({"text": "🔄 Podkop restart", "callback_data": f"fix:podkop:{router_id}"})
        row3: list[dict[str, Any]] = []
        if "split5g" in self.diag.enabled_actions:
            row3.append({"text": "📶 Разделить 5G", "callback_data": f"fix:split5g:{router_id}"})
        if "tailscale" in self.diag.enabled_actions:
            row3.append({"text": "🌐 Починить tailscale0", "callback_data": f"fix:ts:{router_id}"})
        if row3:
            rows.append(row3)
        if "dns" in self.diag.enabled_actions:
            rows.append([{"text": "🔁 Перезапуск DNS", "callback_data": f"fix:dns:{router_id}"}])
        return {"inline_keyboard": rows}

    def admin_main_kb(self) -> dict[str, Any]:
        row1 = [{"text": "📊 Парк роутеров", "callback_data": "adm:fleet:0"}]
        if self.cfg.raw.get("servers"):
            row1.append({"text": "🌐 Серверы", "callback_data": "adm:servers:0"})
        rows = [
            row1,
            [
                {"text": "⏳ Истекающие подписки", "callback_data": "adm:expiring:0"},
                {"text": "👥 Владельцы", "callback_data": "adm:owners:0"},
            ],
            [{"text": "🔗 Выдать ссылку привязки", "callback_data": "adm:bindmenu:0"}],
            [
                {"text": "✨ Обновить меню клиентам", "callback_data": "adm:refresh:0"},
                {"text": "📢 Рассылка", "callback_data": "adm:bchelp:0"},
            ],
        ]
        return {"inline_keyboard": rows}

    def build_fleet_kb(self, routers: dict[str, RouterRecord]) -> dict[str, Any]:
        on = sorted([r for r in routers.values() if r.online], key=lambda x: x.id)
        rows, row = [], []
        for r in on:
            row.append({"text": f"🟢 {_short_label(r.id)}", "callback_data": f"fix:diag:{r.id}"})
            if len(row) == 3:
                rows.append(row)
                row = []
        if row:
            rows.append(row)
        rows.append([{"text": "⬅️ Админ-меню", "callback_data": "adm:menu:0"}])
        return {"inline_keyboard": rows}

    def build_bind_kb(self, routers: dict[str, RouterRecord]) -> dict[str, Any]:
        all_r = sorted(routers.values(), key=lambda x: x.id)
        rows, row = [], []
        for r in all_r:
            ico = "🟢" if r.online else "🔴"
            row.append({"text": f"{ico} {_short_label(r.id)}", "callback_data": f"adm:genbind:{r.id}"})
            if len(row) == 3:
                rows.append(row)
                row = []
        if row:
            rows.append(row)
        rows.append([{"text": "⬅️ Админ-меню", "callback_data": "adm:menu:0"}])
        return {"inline_keyboard": rows}

    # ---------------- Formatters ----------------

    def format_status(self, router_id: str) -> str:
        r = self.inventory.get_router(router_id)
        if not r:
            return f"❌ Роутер <code>{html.escape(router_id)}</code> не найден в системе."
        state = "🟢 Онлайн" if r.online else f"🔴 Оффлайн (был {r.age_s // 60} мин назад)"
        pdk = r.podkop or {}
        vpn = "✅ Работает" if pdk.get("singbox_up") else "⚠️ Требуется проверка"
        lines = [
            f"📡 <b>Роутер <code>{html.escape(r.id)}</code></b>",
            "",
            f"• Статус: <b>{state}</b>",
            f"• Модель: {html.escape(str(r.model))}",
            f"• Аптайм: {fmt_uptime(r.uptime)}",
            f"• Служба маршрутизации: {vpn}",
            f"• Температура: {html.escape(str(r.temp))}",
        ]
        if r.health:
            ov = r.health.get("overlay_pct")
            if ov is not None:
                lines.append(f"• Память overlay: {html.escape(str(ov))}%")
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
        entry = self._resolve_sub_entry(router_id)
        if not entry:
            return self.cfg.msg("billing_unbound", router_id=html.escape(router_id))
        cname, prov, sub_ref = entry
        info: SubInfo = self.subs.fetch(sub_ref, provider=prov, client_name=cname)
        if not info.ok:
            return f"⚠️ Не удалось получить данные подписки: <code>{html.escape(info.error[:140])}</code>"

        used_gb = (info.upload_bytes + info.download_bytes) / (1024 ** 3)
        traffic_str = f"{used_gb:.2f} ГБ / ∞" if info.total_bytes == 0 else f"{used_gb:.2f} / {info.total_bytes / (1024 ** 3):.1f} ГБ"

        if info.expire_ts == 0:
            exp_str = "♾️ Бессрочно"
            status_str = "🟢 Активна" if info.enabled else "🔴 Отключена"
        else:
            now_ts = int(time.time())
            dt = datetime.fromtimestamp(info.expire_ts, tz=timezone.utc).astimezone(self.cfg.tz).strftime("%d.%m.%Y")
            days_left = (info.expire_ts - now_ts) // 86400
            if not info.enabled:
                exp_str = f"{dt}"
                status_str = "🔴 Отключена"
            elif days_left < 0:
                exp_str = f"{dt} (истекла)"
                status_str = "🔴 Истекла — требуется продление"
            elif days_left <= 7:
                exp_str = f"{dt} (осталось {days_left} дн.)"
                status_str = "🟡 Скоро истекает"
            else:
                exp_str = f"{dt} (осталось {days_left} дн.)"
                status_str = "🟢 Активна"

        lines = [
            f"⏳ <b>Срок подписки — <code>{html.escape(router_id)}</code></b>",
            "",
            f"• Профиль: <b>{html.escape(info.client_name or router_id)}</b>",
            f"• Статус: {status_str}",
            f"• Оплачено до: <b>{exp_str}</b>",
            f"• Трафик: {traffic_str}",
        ]
        if info.last_sub_request:
            lines.append(f"• Последний запрос: <code>{html.escape(info.last_sub_request[:60])}</code>")
        if self.cfg.billing_url:
            lines.append("\nДля продления нажмите кнопку <b>«💰 Оплатить / Продлить»</b> ниже.")
        return "\n".join(lines)

    def check_all_servers(self) -> str:
        servers = self.cfg.raw.get("servers") or []
        if not servers:
            return "ℹ️ Список серверов в <code>config.yaml → servers</code> пуст."
        http = HttpClient(verify_tls=True)
        lines = [f"🌐 <b>Статус серверов {html.escape(self.cfg.brand_name)}:</b>\n"]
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
                lines.append(f"{'🟢' if ok else '🔴'} <b>{html.escape(label)}</b> — HTTP {resp.status} ({ms} ms)")
            except Exception as e:
                lines.append(f"🔴 <b>{html.escape(label)}</b> — ошибка ({html.escape(type(e).__name__)})")
        return "\n".join(lines)

    def check_expiring_subs(self, *, notify_clients: bool = False) -> str:
        sched = self.cfg.raw.get("scheduler", {})
        warn_days = int(sched.get("expiry_warn_days", 14))
        notify_days = {int(d) for d in (sched.get("expiry_notify_days") or [3, 1])}

        # Собираем из bot.db + yaml-инвентаря
        entries: dict[str, tuple[str, str, str]] = {}
        for rid, r in self.inventory.list_routers().items():
            if r.sub_ref:
                entries[rid] = (r.client_name, r.sub_provider, r.sub_ref)
        for rid, cname, prov, sref in self.storage.list_router_subs():
            entries[rid] = (cname, prov, sref)

        now_ts = int(time.time())
        soon: list[tuple[int, str, str, str]] = []
        for rid, (cname, prov, sref) in sorted(entries.items()):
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
                    kb = {"inline_keyboard": [[{"text": "💰 Оплатить / Продлить", "url": self.cfg.billing_url}]]} if self.cfg.billing_url else None
                    for oid in self.storage.get_router_owners(rid):
                        self.tg.send_msg(
                            oid,
                            f"⏳ <b>Напоминание по роутеру <code>{html.escape(rid)}</code></b>\n\n"
                            f"Срок подписки заканчивается <b>{dt}</b> (осталось <b>{days_left} дн.</b>).",
                            reply_markup=kb,
                        )
                    self.storage.mark_expiry_notified(rid, tag)

        soon.sort()
        if not soon:
            return f"✅ <b>Подписки роутеров:</b> в ближайшие {warn_days} дней ничего не истекает."
        lines = [f"⏳ <b>Истекающие подписки (≤ {warn_days} дней):</b>\n"]
        for dleft, rid, cname, dt in soon:
            ico = "🔴" if dleft <= 1 else ("🟡" if dleft <= 7 else "🟢")
            lines.append(f"{ico} <code>{html.escape(rid)}</code> ({html.escape(cname)}) — до <b>{dt}</b> ({dleft} дн.)")
        return "\n".join(lines)

    def _generate_bind_link(self, router_id: str) -> str:
        tok = secrets.token_urlsafe(12).replace("-", "").replace("_", "")[:16]
        self.storage.create_bind_token(tok, router_id)
        uname = self.tg.bot_username or "your_bot"
        return f"https://t.me/{uname}?start=bind_{tok}"

    def _send_user_check_result(self, chat_id: int, rid: str, d: dict[str, Any]) -> None:
        if not d.get("ok"):
            self.tg.send_msg(
                chat_id,
                "⚠️ Роутер сейчас не отвечает. Проверьте питание и кабель интернета, затем нажмите «Написать мастеру».",
                reply_markup=self.user_menu_kb(rid),
            )
            return
        eps = d.get("endpoints") or []
        all_ok = all(ep["ok"] for ep in eps[:2]) if eps else True
        ep_lines = "\n".join(f"• {html.escape(ep['name'])}: {'✅' if ep['ok'] else '❌'} ({html.escape(ep['result'])})" for ep in eps)
        if all_ok:
            msg = (
                f"✅ <b>Соединение на роутере <code>{html.escape(rid)}</code> работает!</b>\n\n"
                f"{ep_lines}\n\n"
                f"Если сайт не открывается на телефоне — попробуйте перезапустить браузер или переключить Wi-Fi."
            )
        else:
            msg = (
                f"⚠️ <b>Обнаружена проблема на <code>{html.escape(rid)}</code>:</b>\n\n"
                f"{ep_lines}\n\n"
                f"Нажмите <b>«🔧 Починить (рестарт)»</b> — это мягко перезапустит службу за 15 секунд."
            )
        self.tg.send_msg(chat_id, msg, reply_markup=self.user_menu_kb(rid))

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
            self.tg.send_msg(
                chat_id,
                f"🆔 Ваш Telegram ID: <code>{uid}</code>\nЧат ID: <code>{chat_id}</code>",
                thread_id=thread_id,
            )
            return

        # 1. Admin commands
        if self.is_admin(uid) and (chat_type == "private" or chat_id == self.get_admin_group_id() or cmd_text.startswith("/init")):
            if self._handle_admin_command(chat_id, chat_type, uid, cmd_text, thread_id):
                return

        # 2. Admin group replies -> bound owners
        if chat_type in ("group", "supergroup"):
            if chat_id == self.get_admin_group_id() and self.is_admin(uid) and thread_id and text and not text.startswith("/"):
                rid = self.storage.router_by_topic(int(thread_id))
                if rid:
                    owners = self.storage.get_router_owners(rid)
                    if not owners:
                        self.tg.send_msg(chat_id, "⚠️ К этому роутеру не привязан ни один владелец.", thread_id=thread_id)
                        return
                    prefix = self.cfg.msg("admin_reply_prefix", router_id=html.escape(rid))
                    for oid in owners:
                        self.tg.send_msg(oid, f"{prefix}\n\n{html.escape(text)}", reply_markup=self.user_menu_kb(rid))
            return

        # 3. Private chat /start + bind deep-link
        if text.startswith("/start"):
            parts = text.split(None, 1)
            if len(parts) == 2 and parts[1].startswith("bind_"):
                raw_tok = parts[1][5:].strip()
                status, rid = self.storage.consume_bind_token(raw_tok, self.cfg.bind_ttl_sec)
                if status == "invalid":
                    self.tg.send_msg(chat_id, "❌ Ссылка привязки недействительна.")
                    return
                if status == "used":
                    self.tg.send_msg(chat_id, "⚠️ Эта ссылка уже использована. Запросите новую у мастера.")
                    return
                if status == "expired":
                    self.tg.send_msg(chat_id, "⚠️ Срок действия ссылки истёк. Запросите новую у мастера.")
                    return
                assert rid is not None
                self.storage.bind_owner(rid, uid, uname)
                self._user_active_router[uid] = rid
                self.tg.send_msg(chat_id, self.cfg.msg("welcome_bound", router_id=html.escape(rid)), reply_markup=self.user_menu_kb(rid))
                grp = self.get_admin_group_id()
                if grp:
                    tid = self.ensure_router_topic(rid)
                    kb_bind = {"inline_keyboard": self.admin_fix_kb(rid)["inline_keyboard"] + [[{"text": "🚫 Отвязать этого пользователя", "callback_data": f"unbind:{rid}:{uid}"}]]}
                    self.tg.send_msg(
                        grp,
                        f"🔗 Владелец <a href=\"tg://user?id={uid}\">{html.escape(uname)}</a> (<code>{uid}</code>) привязал роутер <code>{html.escape(rid)}</code>.",
                        reply_markup=kb_bind,
                        thread_id=tid,
                    )
                return

            rids = self.storage.get_user_routers(uid)
            if not rids:
                if self.is_admin(uid):
                    self.tg.send_msg(
                        chat_id,
                        f"⚙️ <b>Админ-панель {html.escape(self.cfg.brand_name)}</b>\n"
                        f"Лицензия: <code>{self.lic.tier}</code> (лимит: {self.lic.max_routers} роутеров)\n\n"
                        f"Команды: /admin /fleet /bind /diag /expiring /owners /setsub /license",
                        reply_markup=self.admin_main_kb(),
                    )
                else:
                    self.tg.send_msg(chat_id, self.cfg.msg("welcome_unbound"))
                return
            self._user_active_router[uid] = rids[0]
            for rid in rids:
                self.tg.send_msg(chat_id, self.format_status(rid), reply_markup=self.user_menu_kb(rid))
            return

        # 4. User shortcuts & forwarding to admin topic
        rids = self.storage.get_user_routers(uid)
        if not rids:
            return
        rid = self._user_active_router.get(uid) if self._user_active_router.get(uid) in rids else rids[0]
        if text == "/status":
            for r in rids:
                self.tg.send_msg(chat_id, self.format_status(r), reply_markup=self.user_menu_kb(r))
            return
        if text in ("/balance", "/billing"):
            self.tg.send_msg(chat_id, self.format_billing(rid), reply_markup=self.user_menu_kb(rid))
            return
        if text == "/wifi":
            _, wmsg = self.diag.get_wifi_info(rid)
            self.tg.send_msg(chat_id, wmsg, reply_markup=self.user_menu_kb(rid))
            return
        if text == "/check":
            self.tg.send_msg(chat_id, "⏳ Проверяю роутер (5–10 сек)...")
            d = self.diag.run_vpn_check(rid)
            self._send_user_check_result(chat_id, rid, d)
            return
        if text == "/support":
            self.tg.send_msg(chat_id, self.cfg.msg("support_prompt"))
            return

        if text and not text.startswith("/"):
            grp = self.get_admin_group_id()
            if not grp:
                self.tg.send_msg(chat_id, "⚠️ Админ-группа пока не настроена, напишите мастеру напрямую.")
                return
            tid = self.ensure_router_topic(rid)
            self.tg.send_msg(chat_id, self.cfg.msg("support_forwarded"))
            d = self.diag.run_vpn_check(rid)
            admin_txt = (
                f"📩 <b>Обращение от <a href=\"tg://user?id={uid}\">{html.escape(uname)}</a></b> (<code>{uid}</code>)\n"
                f"<blockquote>{html.escape(text)}</blockquote>\n\n"
                f"{format_diag_report(rid, d)}"
            )
            self.tg.send_msg(grp, admin_txt, reply_markup=self.admin_fix_kb(rid), thread_id=tid)

    def _handle_admin_command(self, chat_id: int, chat_type: str, uid: int, cmd_text: str, thread_id: int | None) -> bool:
        if cmd_text.startswith("/init") and chat_type in ("group", "supergroup"):
            self.storage.set_setting("admin_group_id", str(chat_id))
            self.tg.send_msg(chat_id, f"✅ Эта группа (<code>{chat_id}</code>) привязана как админ-группа тикетов.", thread_id=thread_id)
            return True

        if cmd_text.startswith(("/admin", "/menu")) or (cmd_text.startswith("/start") and chat_type in ("group", "supergroup")):
            note = "\n⚠️ <i>Срок обновлений лицензии истёк (работает perpetual fallback).</i>" if self.lic.updates_expired else ""
            self.tg.send_msg(
                chat_id,
                f"⚙️ <b>Админ-панель {html.escape(self.cfg.brand_name)}</b>{note}\n\nВыберите раздел кнопкой ниже:",
                reply_markup=self.admin_main_kb(),
                thread_id=thread_id,
            )
            return True

        if cmd_text.startswith("/license"):
            self.tg.send_msg(
                chat_id,
                f"🔑 <b>Лицензия {html.escape(self.cfg.brand_name)}</b>\n"
                f"• Тариф: <code>{self.lic.tier}</code>\n"
                f"• Лимит роутеров: <b>{self.lic.max_routers}</b>\n"
                f"• Модули: <code>{', '.join(sorted(self.lic.features))}</code>\n"
                f"• Обновления до: <code>{self.lic.updates_until or '—'}</code>\n"
                f"• Статус: <code>{html.escape(self.lic.reason)}</code>",
                thread_id=thread_id,
            )
            return True

        if cmd_text.startswith("/servers"):
            self.tg.send_msg(chat_id, "⏳ Проверяю серверы...", thread_id=thread_id)
            self.tg.send_msg(chat_id, self.check_all_servers(), thread_id=thread_id)
            return True

        if cmd_text.startswith("/owners"):
            rows = self.storage.list_all_owners()
            if not rows:
                self.tg.send_msg(chat_id, "Пока никто не привязан.", thread_id=thread_id)
                return True
            lines = [f"👥 <b>Привязанные владельцы ({len(rows)}):</b>\n"]
            for rid_o, oid, ouname in rows:
                mark = " (админ)" if self.is_admin(oid) else ""
                lines.append(f"• <code>{html.escape(rid_o)}</code> → <a href=\"tg://user?id={oid}\">{html.escape(ouname or str(oid))}</a> (<code>{oid}</code>){mark}")
            lines.append("\nОтвязать: <code>/unbind &lt;telegram_id&gt;</code>")
            self.tg.send_msg(chat_id, "\n".join(lines), thread_id=thread_id)
            return True

        if cmd_text.startswith("/unbind"):
            parts = cmd_text.split(None, 1)
            if len(parts) < 2 or not parts[1].strip().isdigit():
                self.tg.send_msg(chat_id, "Использование: <code>/unbind &lt;telegram_id&gt;</code>", thread_id=thread_id)
                return True
            target_uid = int(parts[1].strip())
            deleted = self.storage.unbind_user(target_uid)
            msg = f"🚫 Пользователь <code>{target_uid}</code> отвязан (удалено: {deleted})." if deleted else f"⚠️ Пользователь <code>{target_uid}</code> не найден."
            self.tg.send_msg(chat_id, msg, thread_id=thread_id)
            return True

        if cmd_text.startswith("/setsub"):
            # /setsub <router_id> <provider> <sub_ref> [client_name]
            parts = cmd_text.split(None, 4)
            if len(parts) < 4 or not is_valid_router_id(parts[1]):
                self.tg.send_msg(chat_id, "Использование: <code>/setsub &lt;router_id&gt; &lt;http_header|3xui|remnawave&gt; &lt;sub_ref&gt; [Имя клиента]</code>", thread_id=thread_id)
                return True
            rid, prov, sref = parts[1], parts[2].lower(), parts[3]
            cname = parts[4] if len(parts) >= 5 else rid
            self.storage.set_router_sub(rid, sref, client_name=cname, provider=prov)
            self.tg.send_msg(chat_id, f"✅ Подписка для <code>{html.escape(rid)}</code> сохранена (<code>{html.escape(prov)}</code>).", thread_id=thread_id)
            return True

        if cmd_text.startswith("/expiring"):
            self.tg.send_msg(chat_id, "⏳ Проверяю сроки подписок...", thread_id=thread_id)
            self.tg.send_msg(chat_id, self.check_expiring_subs(notify_clients=False), thread_id=thread_id)
            return True

        if cmd_text.startswith("/broadcast"):
            if not self.lic.has_feature("broadcast"):
                self.tg.send_msg(chat_id, "🔒 Рассылка <code>/broadcast</code> доступна начиная с тарифа <b>Pro</b>.", thread_id=thread_id)
                return True
            parts = cmd_text.split(None, 1)
            if len(parts) < 2 or not parts[1].strip():
                self.tg.send_msg(chat_id, "Использование: <code>/broadcast Текст сообщения</code>", thread_id=thread_id)
                return True
            btext = parts[1].strip()
            uids = self.storage.list_distinct_owner_ids(self.cfg.admin_ids)
            btok = secrets.token_hex(4)
            self._pending_broadcast[btok] = btext
            kb = {"inline_keyboard": [[
                {"text": f"✅ Отправить ({len(uids)} чел.)", "callback_data": f"bc:send:{btok}"},
                {"text": "❌ Отмена", "callback_data": f"bc:cancel:{btok}"},
            ]]}
            self.tg.send_msg(chat_id, f"📢 <b>Предпросмотр рассылки ({len(uids)} получателей):</b>\n\n{html.escape(btext)}", reply_markup=kb, thread_id=thread_id)
            return True

        if cmd_text.startswith("/fleet"):
            routers = self.inventory.list_routers()
            on = [r for r in routers.values() if r.online]
            off = [r for r in routers.values() if not r.online]
            lines = [f"📊 <b>Парк роутеров:</b> 🟢 {len(on)} онлайн / 🔴 {len(off)} оффлайн"]
            if self.inventory.last_truncated:
                lines.append(f"⚠️ Скрыто по лимиту тарифа <code>{self.lic.tier}</code>: {self.inventory.last_truncated}")
            if off:
                lines.append("<b>Оффлайн:</b> " + ", ".join(f"<code>{html.escape(r.id)}</code>" for r in sorted(off, key=lambda x: x.age_s)))
            lines.append("\nНажмите на любой онлайн-роутер для диагностики:")
            self.tg.send_msg(chat_id, "\n".join(lines), reply_markup=self.build_fleet_kb(routers), thread_id=thread_id)
            return True

        if cmd_text.startswith("/bind"):
            parts = cmd_text.split(None, 1)
            if len(parts) < 2:
                self.tg.send_msg(chat_id, "Использование: <code>/bind &lt;router_id&gt;</code>", thread_id=thread_id)
                return True
            rid = parts[1].strip()
            if rid not in self.inventory.list_routers():
                self.tg.send_msg(chat_id, f"❌ Роутер <code>{html.escape(rid)}</code> не найден в инвентаре.", thread_id=thread_id)
                return True
            link = self._generate_bind_link(rid)
            self.tg.send_msg(chat_id, f"🔗 Одноразовая ссылка привязки для <b><code>{html.escape(rid)}</code></b>:\n\n<code>{link}</code>", thread_id=thread_id)
            return True

        if cmd_text.startswith("/diag"):
            parts = cmd_text.split(None, 1)
            rid = parts[1].strip() if len(parts) >= 2 else (self.storage.router_by_topic(int(thread_id)) if thread_id else None)
            if not rid:
                self.tg.send_msg(chat_id, "Укажите роутер: <code>/diag &lt;router_id&gt;</code> (или вызовите внутри темы роутера).", thread_id=thread_id)
                return True
            self.tg.send_msg(chat_id, f"⏳ Проверяю <code>{html.escape(rid)}</code>...", thread_id=thread_id)
            d = self.diag.run_vpn_check(rid)
            self.tg.send_msg(chat_id, format_diag_report(rid, d), reply_markup=self.admin_fix_kb(rid), thread_id=thread_id)
            return True

        return False

    def handle_callback(self, cb: dict[str, Any]) -> None:
        cb_id = str(cb["id"])
        uid = int(cb["from"]["id"])
        uname = str(cb["from"].get("username") or cb["from"].get("first_name") or uid)
        msg = cb.get("message", {})
        chat_id = int(msg.get("chat", {}).get("id") or 0)
        thread_id = msg.get("message_thread_id")
        parts = str(cb.get("data") or "").split(":")
        if len(parts) != 3:
            self.tg.answer_cb(cb_id)
            return
        scope, action, rid = parts

        if scope == "u":
            if rid not in self.storage.get_user_routers(uid) and not self.is_admin(uid):
                self.tg.answer_cb(cb_id, "Нет доступа к этому роутеру.", alert=True)
                return
            self._user_active_router[uid] = rid
            if action == "status":
                self.tg.answer_cb(cb_id)
                self.tg.send_msg(chat_id, self.format_status(rid), reply_markup=self.user_menu_kb(rid))
            elif action == "wifi":
                self.tg.answer_cb(cb_id, "Загружаю Wi-Fi...")
                _, wmsg = self.diag.get_wifi_info(rid)
                self.tg.send_msg(chat_id, wmsg, reply_markup=self.user_menu_kb(rid))
            elif action == "billing":
                self.tg.answer_cb(cb_id, "Проверяю подписку...")
                self.tg.send_msg(chat_id, self.format_billing(rid), reply_markup=self.user_menu_kb(rid))
            elif action == "check":
                self.tg.answer_cb(cb_id, "Проверяю роутер (5–10 сек)...")
                d = self.diag.run_vpn_check(rid)
                self._send_user_check_result(chat_id, rid, d)
            elif action == "repair":
                now = time.time()
                last = self._cooldowns.get((rid, "repair"), 0.0)
                cd = self.cfg.repair_cooldown_sec
                if not self.is_admin(uid) and now - last < cd:
                    self.tg.answer_cb(cb_id, f"Подождите ещё {int(cd - (now - last))} сек.", alert=True)
                    return
                self._cooldowns[(rid, "repair")] = now
                self.tg.answer_cb(cb_id, "Перезапускаю службу...")
                self.tg.send_msg(chat_id, "🔧 Перезапускаю службу на роутере (Wi-Fi не отключится), подождите 15–20 секунд...")
                ok_p, out_p = self.diag.repair_podkop(rid)
                self.storage.log_audit(uid, rid, "user_repair", ok_p, out_p)
                d = self.diag.run_vpn_check(rid)
                self._send_user_check_result(chat_id, rid, d)
                eps = d.get("endpoints") or []
                if eps and not all(ep["ok"] for ep in eps[:2]):
                    grp = self.get_admin_group_id()
                    if grp:
                        tid = self.ensure_router_topic(rid)
                        self.tg.send_msg(
                            grp,
                            f"🚨 <b>Авто-тикет:</b> клиент @{html.escape(uname)} запустил перезапуск на <code>{html.escape(rid)}</code>, но проблема сохранилась.\n\n{format_diag_report(rid, d)}",
                            reply_markup=self.admin_fix_kb(rid),
                            thread_id=tid,
                        )
            elif action == "support":
                self.tg.answer_cb(cb_id)
                self.tg.send_msg(chat_id, self.cfg.msg("support_prompt"))
            return

        if not self.is_admin(uid):
            self.tg.answer_cb(cb_id, "Только для администратора.", alert=True)
            return

        if scope == "adm":
            self._handle_admin_callback(cb_id, chat_id, thread_id, action, rid)
        elif scope == "unbind":
            target_rid = action
            target_uid = int(rid) if rid.isdigit() else 0
            deleted = self.storage.unbind_user(target_uid, router_id=target_rid)
            self.tg.answer_cb(cb_id, "Пользователь отвязан" if deleted else "Уже отвязан")
            self.tg.send_msg(chat_id, f"🚫 Пользователь <code>{target_uid}</code> отвязан от <code>{html.escape(target_rid)}</code>.", thread_id=thread_id)
        elif scope == "bc":
            btext = self._pending_broadcast.pop(rid, None)
            if action == "cancel" or not btext:
                self.tg.answer_cb(cb_id, "Отменено")
                self.tg.send_msg(chat_id, "❌ Рассылка отменена.", thread_id=thread_id)
                return
            self.tg.answer_cb(cb_id, "Отправляю рассылку...")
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
            self.tg.send_msg(chat_id, f"✅ Рассылка завершена: доставлено <b>{sent}/{len(uids)}</b> (заблокировали бота: {blocked}).", thread_id=thread_id)
        elif scope == "fix":
            self._handle_fix_callback(cb_id, uid, chat_id, thread_id, action, rid)

    def _handle_admin_callback(self, cb_id: str, chat_id: int, thread_id: int | None, action: str, rid: str) -> None:
        if action == "menu":
            self.tg.answer_cb(cb_id)
            self.tg.send_msg(chat_id, f"⚙️ <b>Админ-панель {html.escape(self.cfg.brand_name)}</b>", reply_markup=self.admin_main_kb(), thread_id=thread_id)
        elif action == "fleet":
            self.tg.answer_cb(cb_id)
            routers = self.inventory.list_routers()
            on = [r for r in routers.values() if r.online]
            off = [r for r in routers.values() if not r.online]
            lines = [f"📊 <b>Парк роутеров:</b> 🟢 {len(on)} онлайн / 🔴 {len(off)} оффлайн"]
            if off:
                lines.append("<b>Оффлайн:</b> " + ", ".join(f"<code>{html.escape(r.id)}</code>" for r in sorted(off, key=lambda x: x.age_s)))
            self.tg.send_msg(chat_id, "\n".join(lines), reply_markup=self.build_fleet_kb(routers), thread_id=thread_id)
        elif action == "servers":
            self.tg.answer_cb(cb_id, "Проверяю серверы...")
            self.tg.send_msg(chat_id, self.check_all_servers(), reply_markup=self.admin_main_kb(), thread_id=thread_id)
        elif action == "expiring":
            self.tg.answer_cb(cb_id, "Проверяю подписки...")
            self.tg.send_msg(chat_id, self.check_expiring_subs(notify_clients=False), reply_markup=self.admin_main_kb(), thread_id=thread_id)
        elif action == "owners":
            self.tg.answer_cb(cb_id)
            rows = self.storage.list_all_owners()
            if not rows:
                self.tg.send_msg(chat_id, "Пока никто не привязан.", reply_markup=self.admin_main_kb(), thread_id=thread_id)
            else:
                lines = [f"👥 <b>Привязанные владельцы ({len(rows)}):</b>\n"]
                for rid_o, oid, ouname in rows:
                    lines.append(f"• <code>{html.escape(rid_o)}</code> → <a href=\"tg://user?id={oid}\">{html.escape(ouname or str(oid))}</a> (<code>{oid}</code>)")
                self.tg.send_msg(chat_id, "\n".join(lines), reply_markup=self.admin_main_kb(), thread_id=thread_id)
        elif action == "bindmenu":
            self.tg.answer_cb(cb_id)
            self.tg.send_msg(chat_id, "🔗 <b>Выберите роутер</b> для ссылки привязки:", reply_markup=self.build_bind_kb(self.inventory.list_routers()), thread_id=thread_id)
        elif action == "genbind":
            self.tg.answer_cb(cb_id, "Генерирую ссылку...")
            link = self._generate_bind_link(rid)
            self.tg.send_msg(chat_id, f"🔗 Одноразовая ссылка для <b><code>{html.escape(rid)}</code></b>:\n\n<code>{link}</code>", reply_markup=self.admin_main_kb(), thread_id=thread_id)
        elif action == "refresh":
            self.tg.answer_cb(cb_id, "Обновляю меню...")
            rows = [(r, o) for r, o, _ in self.storage.list_all_owners() if not self.is_admin(o)]
            sent = 0
            for rid_r, oid in rows:
                if self.tg.send_msg(oid, f"✨ <b>Меню роутера <code>{html.escape(rid_r)}</code> обновлено!</b>", reply_markup=self.user_menu_kb(rid_r)).get("ok"):
                    sent += 1
                if self.cfg.broadcast_delay_sec > 0:
                    time.sleep(self.cfg.broadcast_delay_sec)
            self.tg.send_msg(chat_id, f"✅ Обновлённое меню отправлено: <b>{sent}/{len(rows)}</b>.", reply_markup=self.admin_main_kb(), thread_id=thread_id)
        elif action == "bchelp":
            self.tg.answer_cb(cb_id)
            self.tg.send_msg(chat_id, "📢 Для рассылки отправьте:\n<code>/broadcast Ваш текст сообщения</code>", reply_markup=self.admin_main_kb(), thread_id=thread_id)

    def _handle_fix_callback(self, cb_id: str, uid: int, chat_id: int, thread_id: int | None, action: str, rid: str) -> None:
        if action == "auto":
            self.tg.answer_cb(cb_id, "Запускаю автопочинку...")
            ok, report = self.diag.auto_repair(rid)
            self.storage.log_audit(uid, rid, "auto_repair", ok, report[:200])
            self.tg.send_msg(chat_id, report, reply_markup=self.admin_fix_kb(rid), thread_id=thread_id)
        elif action == "diag":
            self.tg.answer_cb(cb_id, "Запускаю диагностику...")
            d = self.diag.run_vpn_check(rid)
            self.tg.send_msg(chat_id, format_diag_report(rid, d), reply_markup=self.admin_fix_kb(rid), thread_id=thread_id)
        elif action == "podkop":
            self.tg.answer_cb(cb_id, "Перезапускаю Podkop...")
            ok, out = self.diag.repair_podkop(rid)
            self.storage.log_audit(uid, rid, "podkop_restart", ok, out)
            d = self.diag.run_vpn_check(rid)
            self.tg.send_msg(chat_id, f"{'✅' if ok else '❌'} <b>Podkop restart ({html.escape(rid)})</b>\n\n{format_diag_report(rid, d)}", reply_markup=self.admin_fix_kb(rid), thread_id=thread_id)
        elif action == "split5g":
            self.tg.answer_cb(cb_id, "Разделяю 5 GHz...")
            ok, out = self.diag.repair_split5g(rid)
            self.storage.log_audit(uid, rid, "split5g", ok, out)
            self.tg.send_msg(chat_id, f"{'✅' if ok else '❌'} <b>Split 5G ({html.escape(rid)}):</b> <code>{html.escape(out)}</code>", reply_markup=self.admin_fix_kb(rid), thread_id=thread_id)
        elif action == "ts":
            self.tg.answer_cb(cb_id, "Чиню tailscale0...")
            ok, out = self.diag.repair_tailscale(rid)
            self.storage.log_audit(uid, rid, "tailscale_fix", ok, out)
            self.tg.send_msg(chat_id, f"{'✅' if ok else '❌'} <b>Tailscale0 ({html.escape(rid)}):</b> <code>{html.escape(out or 'ok')}</code>", reply_markup=self.admin_fix_kb(rid), thread_id=thread_id)
        elif action == "dns":
            self.tg.answer_cb(cb_id, "Перезапускаю dnsmasq...")
            ok, out = self.diag.repair_dns(rid)
            self.storage.log_audit(uid, rid, "dns_restart", ok, out)
            self.tg.send_msg(chat_id, f"{'✅' if ok else '❌'} <b>dnsmasq restart ({html.escape(rid)})</b>", reply_markup=self.admin_fix_kb(rid), thread_id=thread_id)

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
                    self.tg.send_msg(grp, f"🔴 Роутер <b><code>{html.escape(rid)}</code></b> ушёл в оффлайн ({r.age_s // 60} мин назад).", thread_id=tid)
                    self.storage.set_alert_state(rid, 1)
                elif r.online and was_off:
                    tid = self.ensure_router_topic(rid)
                    self.tg.send_msg(grp, f"🟢 Роутер <b><code>{html.escape(rid)}</code></b> вернулся в сеть!", thread_id=tid)
                    self.storage.set_alert_state(rid, 0)

            now_local = datetime.now(self.cfg.tz)
            today_str = now_local.strftime("%Y-%m-%d")
            if now_local.hour == check_hour and self.storage.get_setting("last_expiry_check_day") != today_str:
                self.storage.set_setting("last_expiry_check_day", today_str)
                rep = self.check_expiring_subs(notify_clients=True)
                if "Истекающие подписки" in rep:
                    self.tg.send_msg(grp, rep)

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
        self.tg.call(
            "setMyCommands",
            {
                "commands": [
                    {"command": "start", "description": "Главное меню / привязка роутера"},
                    {"command": "status", "description": "Статус моего роутера"},
                    {"command": "check", "description": "Проверить соединение"},
                    {"command": "wifi", "description": "Мои сети Wi-Fi"},
                    {"command": "billing", "description": "Срок подписки"},
                    {"command": "support", "description": "Написать мастеру"},
                ]
            },
        )
        threading.Thread(target=self._monitor_loop, daemon=True).start()
        log.info(
            "WrtDesk started: @%s (id=%s) | tier=%s (max_routers=%d) | admins=%s",
            self.tg.bot_username,
            self.tg.bot_id,
            self.lic.tier,
            self.lic.max_routers,
            sorted(self.cfg.admin_ids),
        )
        offset = 0
        while not self._stop_event.is_set():
            self._touch_heartbeat()
            r = self.tg.get_updates(offset=offset, timeout=30)
            if not r.get("ok"):
                time.sleep(3)
                continue
            for upd in r.get("result") or []:
                offset = int(upd["update_id"]) + 1
                if "message" in upd:
                    threading.Thread(target=self.handle_message, args=(upd["message"],), daemon=True).start()
                elif "callback_query" in upd:
                    threading.Thread(target=self.handle_callback, args=(upd["callback_query"],), daemon=True).start()
