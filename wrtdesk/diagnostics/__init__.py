"""Diagnostics & 1-click safe repairs over SSH."""
from __future__ import annotations

import html
import re
import subprocess
from typing import Any

from ..config import AppConfig, is_valid_router_id
from ..inventory import CompositeInventory, RouterRecord

SAFE_URL_RE = re.compile(r"^https?://[A-Za-z0-9._:/?#\[\]@!$&'()*+,;=%-]+$")


class DiagnosticEngine:
    def __init__(self, cfg: AppConfig, inventory: CompositeInventory):
        self.cfg = cfg
        self.inventory = inventory
        self.ssh_cfg = cfg.raw.get("ssh", {})
        self.diag_cfg = cfg.raw.get("diagnostics", {})
        mods = cfg.raw.get("modules")
        if isinstance(mods, dict):
            enabled: set[str] = set()
            if mods.get("wifi_split5g", True):
                enabled.add("split5g")
            if mods.get("dns_repair", True):
                enabled.add("dns")
            if mods.get("routing_podkop", False):
                enabled.add("podkop")
            if mods.get("routing_tailscale", False):
                enabled.add("tailscale")
            self.enabled_actions = enabled
        else:
            self.enabled_actions = {str(a).lower() for a in (self.diag_cfg.get("enabled_actions") or ["podkop", "split5g", "tailscale", "dns"])}

    def _ssh_exec(self, router: RouterRecord, script: str, timeout: int = 20) -> tuple[bool, str]:
        if not router.host or not router.port:
            return False, "Не заданы SSH host/port роутера"
        ssh_key = router.ssh_key or str(self.ssh_cfg.get("default_key") or "")
        strict = str(self.ssh_cfg.get("strict_host_key_checking") or "accept-new")
        conn_timeout = int(self.ssh_cfg.get("connect_timeout_sec", 6))

        cmd = [
            "ssh",
            "-o", f"ConnectTimeout={conn_timeout}",
            "-o", "BatchMode=yes",
            "-o", f"StrictHostKeyChecking={strict}",
            "-p", str(router.port),
        ]
        if ssh_key:
            cmd.extend(["-i", ssh_key])
        cmd.extend([f"{router.user or 'root'}@{router.host}", script])

        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
            out = (proc.stdout or "").strip()
            err = (proc.stderr or "").strip()
            if proc.returncode != 0 and not out:
                return False, err or f"exit {proc.returncode}"
            return proc.returncode == 0, out or err
        except subprocess.TimeoutExpired:
            return False, "Таймаут подключения к роутеру"
        except FileNotFoundError:
            return False, "Не найден бинарник ssh (openssh-client)"
        except Exception as e:
            return False, str(e)

    def _run_remote(self, router_id: str, action: str, script: str, *, timeout: int = 20, **_: Any) -> tuple[bool, str]:
        if not is_valid_router_id(router_id):
            return False, "Некорректный ID роутера"
        router = self.inventory.get_router(router_id)
        if not router:
            return False, "Роутер не найден в инвентаре"
        return self._ssh_exec(router, script, timeout=timeout)

    def _endpoints(self) -> list[tuple[str, str]]:
        eps = self.diag_cfg.get("endpoints") or [
            {"name": "YouTube", "url": "https://www.youtube.com/"},
            {"name": "Instagram", "url": "https://www.instagram.com/"},
            {"name": "ChatGPT", "url": "https://chatgpt.com/cdn-cgi/trace"},
        ]
        res: list[tuple[str, str]] = []
        for item in eps[:5]:
            name = str(item.get("name") or "Check")[:24]
            url = str(item.get("url") or "").strip()
            if SAFE_URL_RE.match(url):
                res.append((name, url))
        return res

    def run_vpn_check(self, router_id: str) -> dict[str, Any]:
        eps = self._endpoints()
        parts = [
            "sb=$(podkop get_sing_box_status 2>/dev/null || echo '{}'); ",
            "ts=$(ip -4 addr show tailscale0 2>/dev/null | awk '/inet/{print $2}' | head -n1); ",
            "whits=$(logread 2>/dev/null | grep -ciE 'local deauth request|Prune association' || true); [ -n \"$whits\" ] || whits=0; ",
            "serr=$(logread 2>/dev/null | grep -i 'sing-box' | grep -iE 'timeout|refused|failed|fatal' | grep -v 'error code 0' | tail -n 3 | tr '\\n' ';'); ",
        ]
        for idx, (_, url) in enumerate(eps):
            parts.append(
                f"ep{idx}=$(curl -s --max-time 6 -o /dev/null -w '%{{http_code}}/%{{time_total}}s' '{url}' 2>/dev/null || echo '000/0s'); "
            )
        parts.append('echo "SB=$sb"; echo "TS=$ts"; echo "WHITS=$whits"; echo "SERR=$serr"; ')
        for idx in range(len(eps)):
            parts.append(f'echo "EP{idx}=$ep{idx}"; ')

        script = "".join(parts)
        ok, out = self._run_remote(
            router_id,
            "diag",
            script,
            timeout=28,
            hub_params={"endpoints": [{"name": n, "url": u} for n, u in eps]},
        )
        data: dict[str, Any] = {"ok": ok, "raw": out, "endpoints": []}
        kv: dict[str, str] = {}
        for line in out.splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                kv[k.strip()] = v.strip()
        data.update(kv)
        for idx, (name, _) in enumerate(eps):
            val = kv.get(f"EP{idx}", "—")
            data["endpoints"].append({"name": name, "result": val, "ok": val.startswith("200")})
        return data

    def get_wifi_info(self, router_id: str) -> tuple[bool, str]:
        script = (
            "s0=$(uci -q get wireless.default_radio0.ssid || uci -q get wireless.wifinet1.ssid || echo '—'); "
            "s1=$(uci -q get wireless.default_radio1.ssid || echo '—'); "
            'echo "S0=$s0"; echo "S1=$s1"'
        )
        ok, out = self._run_remote(router_id, "wifi_info", script, timeout=12)
        if not ok:
            return False, out
        kv = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
        s0, s1 = kv.get("S0", "—"), kv.get("S1", "—")
        msg = (
            f"📶 <b>Сети Wi-Fi роутера <code>{html.escape(router_id)}</code>:</b>\n\n"
            f"• <b>2.4 GHz:</b> <code>{html.escape(s0)}</code> — лучше добивает через стены и в дальние комнаты.\n"
            f"• <b>5 GHz:</b> <code>{html.escape(s1)}</code> — максимальная скорость рядом с роутером.\n\n"
            f"💡 Пароль одинаковый для обеих сетей. Если в дальней комнате «прыгает» Wi-Fi — подключитесь к 2.4 GHz."
        )
        return True, msg

    def repair_podkop(self, router_id: str) -> tuple[bool, str]:
        if "podkop" not in self.enabled_actions:
            return False, "Модуль podkop отключён в конфигурации."
        return self._run_remote(
            router_id,
            "podkop_restart",
            "/usr/bin/podkop restart </dev/null >/dev/null 2>&1 && sleep 3 && podkop get_sing_box_status",
            timeout=75,
        )

    def repair_split5g(self, router_id: str) -> tuple[bool, str]:
        if "split5g" not in self.enabled_actions:
            return False, "Модуль split5g отключён в конфигурации."
        if "mesh" in router_id.lower():
            return False, "Запрещено: mesh-узлы нельзя менять автоматически."
        script = (
            "if uci show wireless 2>/dev/null | grep -q \"mode='mesh'\"; then echo 'BLOCKED_MESH'; exit 1; fi; "
            "s1=$(uci -q get wireless.default_radio1.ssid || echo ''); "
            'if [ -z "$s1" ]; then echo \'NO_RADIO1\'; exit 1; fi; '
            'case "$s1" in *_5G) echo "ALREADY:$s1"; exit 0 ;; esac; '
            "cp /etc/config/wireless /root/wireless.bak-wrtdesk-$(date +%Y%m%d%H%M) && "
            'uci set wireless.default_radio1.ssid="${s1}_5G" && uci commit wireless && '
            'wifi reload radio1 && sleep 3 && echo "DONE:${s1}_5G"'
        )
        return self._run_remote(router_id, "split5g", script, timeout=25)

    def repair_tailscale(self, router_id: str) -> tuple[bool, str]:
        if "tailscale" not in self.enabled_actions:
            return False, "Модуль tailscale отключён в конфигурации."
        script = (
            "cp /etc/init.d/tailscale /etc/init.d/tailscale.bak-wrtdesk-$(date +%Y%m%d%H%M) && "
            "sed -i '/--tun=userspace-networking/d; /--socks5-server=127.0.0.1:1055/d' /etc/init.d/tailscale && "
            "uci set tailscale.settings.fw_mode='nftables' && uci commit tailscale && "
            "/etc/init.d/tailscale restart && sleep 5 && "
            "tailscale set --accept-dns=false --accept-routes=false || true; "
            "ip -4 addr show tailscale0 2>/dev/null | awk '/inet/{print $2}'"
        )
        return self._run_remote(router_id, "tailscale_fix", script, timeout=40)

    def repair_dns(self, router_id: str) -> tuple[bool, str]:
        if "dns" not in self.enabled_actions:
            return False, "Модуль dns отключён в конфигурации."
        return self._run_remote(
            router_id,
            "dns_restart",
            "/etc/init.d/dnsmasq restart </dev/null >/dev/null 2>&1 && sleep 2 && pgrep dnsmasq | head -n1",
            timeout=25,
        )

    def get_router_logs(self, router_id: str) -> tuple[bool, str]:
        script = (
            "mem=$(free -m 2>/dev/null | awk '/Mem:/{printf \"%s/%s MB (свободно %s MB)\", $3, $2, $7}'); "
            "ov=$(df -h /overlay 2>/dev/null | awk 'NR==2{printf \"%s/%s (%s)\", $3, $2, $5}'); "
            "la=$(awk '{print $1, $2, $3}' /proc/loadavg 2>/dev/null || echo '—'); "
            "logs=$(logread 2>/dev/null | grep -iE 'error|warn|fail|crit|sing-box|podkop|dnsmasq|deauth|oom' | tail -n 12); "
            "if [ -z \"$logs\" ]; then logs=$(logread 2>/dev/null | tail -n 10); fi; "
            'echo "MEM=$mem"; echo "OV=$ov"; echo "LA=$la"; echo "---LOGS---"; echo "$logs"'
        )
        return self._run_remote(router_id, "logs", script, timeout=15)

    def reboot_router(self, router_id: str) -> tuple[bool, str]:
        # Запускаем reboot с задержкой 1 сек, чтобы SSH успел корректно вернуть ответ
        ok, out = self._run_remote(router_id, "reboot", "(sleep 1 && reboot) >/dev/null 2>&1 & echo REBOOTING", timeout=10)
        return ok, out or "REBOOTING"

    def auto_repair(self, router_id: str) -> tuple[bool, str]:
        d = self.run_vpn_check(router_id)
        if not d.get("ok"):
            return False, f"❌ Нет связи с <code>{html.escape(router_id)}</code> — автопочинка невозможна."
        actions: list[str] = []
        if "tailscale" in self.enabled_actions and not d.get("TS"):
            ok, out = self.repair_tailscale(router_id)
            actions.append(f"{'✅' if ok else '❌'} Восстановление tailscale0: <code>{html.escape(out or 'ok')}</code>")

        try:
            wh = int(d.get("WHITS", "0"))
        except ValueError:
            wh = 0
        deauth_thr = int(self.diag_cfg.get("wifi_deauth_threshold", 15))
        if "split5g" in self.enabled_actions and wh >= deauth_thr and "mesh" not in router_id.lower():
            ok_w, w_out = self._run_remote(
                router_id,
                "wifi_same_check",
                's0=$(uci -q get wireless.default_radio0.ssid || uci -q get wireless.wifinet1.ssid); s1=$(uci -q get wireless.default_radio1.ssid); [ -n "$s1" ] && [ "$s0" = "$s1" ] && echo SAME || echo DIFF',
                timeout=10,
            )
            if ok_w and "SAME" in w_out:
                ok, out = self.repair_split5g(router_id)
                actions.append(f"{'✅' if ok else '❌'} Разделение 5G: <code>{html.escape(out)}</code>")

        eps = d.get("endpoints") or []
        all_ok = all(ep.get("ok") for ep in eps) if eps else True
        if not all_ok:
            res_parts = []
            if "podkop" in self.enabled_actions:
                ok_p, _ = self.repair_podkop(router_id)
                res_parts.append(f"{'✅' if ok_p else '❌'} Podkop restart")
            if "dns" in self.enabled_actions:
                ok_d, _ = self.repair_dns(router_id)
                res_parts.append(f"{'✅' if ok_d else '❌'} dnsmasq restart")
            if res_parts:
                actions.append(" + ".join(res_parts))
                d = self.run_vpn_check(router_id)

        if not actions:
            return True, f"✅ <b>Автопочинка <code>{html.escape(router_id)}</code>:</b> проблем не обнаружено.\n\n{format_diag_report(router_id, d)}"
        return True, f"🛠 <b>Автопочинка <code>{html.escape(router_id)}</code> завершена:</b>\n" + "\n".join(actions) + "\n\n" + format_diag_report(router_id, d)


def format_diag_report(router_id: str, d: dict[str, Any]) -> str:
    if not d.get("ok"):
        return f"❌ Нет связи с <code>{html.escape(router_id)}</code>: <code>{html.escape(str(d.get('raw', '')))[:200]}</code>"
    lines = [f"🔍 <b>Диагностика <code>{html.escape(router_id)}</code></b>"]
    for ep in d.get("endpoints") or []:
        lines.append(f"• {html.escape(ep['name'])}: <code>{html.escape(ep['result'])}</code>")
    ts = d.get("TS") or "нет tailscale0"
    wh = d.get("WHITS", "0")
    lines.append(f"• Tailnet: <code>{html.escape(str(ts))}</code>")
    lines.append(f"• Wi-Fi deauth/prune в логе: <code>{html.escape(str(wh))}</code>")
    serr = str(d.get("SERR") or "")[:240]
    if serr:
        lines.append(f"• Ошибки sing-box:\n<code>{html.escape(serr)}</code>")
    return "\n".join(lines)
