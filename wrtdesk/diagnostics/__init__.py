"""Diagnostics & 1-click safe repairs over SSH."""
from __future__ import annotations

import html
import io
import json
import os
import re
import subprocess
import tarfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..config import AppConfig, is_valid_router_id
from ..i18n import tr
from ..inventory import CompositeInventory, RouterRecord

SAFE_URL_RE = re.compile(r"^https?://[A-Za-z0-9._:/?#\[\]@!$&'()*+,;=%-]+$")
SAFE_DOMAIN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.-]{0,118}[A-Za-z0-9]$")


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
            self.enabled_actions = enabled
        else:
            self.enabled_actions = {str(a).lower() for a in (self.diag_cfg.get("enabled_actions") or ["podkop", "split5g", "dns"])}

    def _ssh_exec(self, router: RouterRecord, script: str, timeout: int = 20) -> tuple[bool, str]:
        if not router.host or not router.port:
            return False, tr("Не заданы SSH host/port роутера")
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
            return False, tr("Таймаут подключения к роутеру")
        except FileNotFoundError:
            return False, tr("Не найден бинарник ssh (openssh-client)")
        except Exception as e:
            return False, str(e)

    def _ssh_exec_bytes(self, router: RouterRecord, script: str, timeout: int = 35) -> tuple[bool, bytes, str]:
        if not router.host or not router.port:
            return False, b"", tr("Не заданы SSH host/port роутера")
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
            proc = subprocess.run(cmd, capture_output=True, timeout=timeout)
            err = (proc.stderr or b"").decode("utf-8", "replace").strip()
            if proc.returncode != 0:
                return False, b"", err or f"exit {proc.returncode}"
            return True, proc.stdout or b"", err
        except subprocess.TimeoutExpired:
            return False, b"", tr("Таймаут снятия бэкапа с роутера")
        except FileNotFoundError:
            return False, b"", tr("Не найден бинарник ssh (openssh-client)")
        except Exception as e:
            return False, b"", str(e)

    def backup_router(self, router_id: str, backup_root: Path, *, keep: int = 5) -> tuple[bool, Path | None, str]:
        if not is_valid_router_id(router_id):
            return False, None, tr("Некорректный ID роутера")
        router = self.inventory.get_router(router_id)
        if not router:
            return False, None, tr("Роутер не найден в инвентаре")
        ok, raw, err = self._ssh_exec_bytes(router, "sysupgrade -b -", timeout=40)
        if not ok:
            return False, None, tr("Ошибка sysupgrade -b: {err}", err=err)
        if len(raw) < 32:
            return False, None, tr("Получен пустой архив бэкапа")
        try:
            with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tf:
                members = tf.getnames()
        except Exception as e:
            return False, None, tr("Архив повреждён (невалидный tar.gz): {err}", err=e)

        rdir = Path(backup_root) / router_id
        rdir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        out_path = rdir / f"{router_id}-{ts}.tar.gz"
        out_path.write_bytes(raw)
        if os.name != "nt":
            try:
                os.chmod(out_path, 0o600)
            except OSError:
                pass

        # Rotation: keep latest N archives per router
        archives = sorted(rdir.glob(f"{router_id}-*.tar.gz"), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in archives[max(1, int(keep)) :]:
            try:
                old.unlink()
            except OSError:
                pass

        kb = max(1, round(len(raw) / 1024))
        return True, out_path, tr("Бэкап {name} ({kb} КБ, {files} файлов)", name=out_path.name, kb=kb, files=len(members))

    def get_latest_backup(self, router_id: str, backup_root: Path) -> Path | None:
        if not is_valid_router_id(router_id):
            return None
        rdir = Path(backup_root) / router_id
        if not rdir.is_dir():
            return None
        archives = sorted(rdir.glob(f"{router_id}-*.tar.gz"), key=lambda p: p.stat().st_mtime, reverse=True)
        return archives[0] if archives else None

    def _run_remote(self, router_id: str, action: str, script: str, *, timeout: int = 20, **_: Any) -> tuple[bool, str]:
        if not is_valid_router_id(router_id):
            return False, tr("Некорректный ID роутера")
        router = self.inventory.get_router(router_id)
        if not router:
            return False, tr("Роутер не найден в инвентаре")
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
            "if command -v tachyon >/dev/null 2>&1; then "
            "  sb=$(tachyon get_tachyon_core_status 2>/dev/null || (pgrep -f 'tachyon-core|sing-box' >/dev/null && echo '{\"engine\":\"tachyon\",\"running\":1}' || echo '{\"engine\":\"tachyon\",\"running\":0}')); "
            "elif command -v podkop >/dev/null 2>&1; then "
            "  sb=$(podkop get_sing_box_status 2>/dev/null || echo '{}'); "
            "else sb='{}'; fi; ",
            "ts=$(ip -4 addr show tailscale0 2>/dev/null | awk '/inet/{print $2}' | head -n1); ",
            "whits=$(logread 2>/dev/null | grep -ciE 'local deauth request|Prune association' || true); [ -n \"$whits\" ] || whits=0; ",
            "serr=$(logread 2>/dev/null | grep -iE 'sing-box|tachyon' | grep -iE 'timeout|refused|failed|fatal' | grep -v 'error code 0' | tail -n 3 | tr '\\n' ';'); ",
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
        msg = tr(
            "📶 <b>Сети Wi-Fi роутера <code>{rid}</code>:</b>\n\n"
            "• <b>2.4 GHz:</b> <code>{s0}</code> — лучше добивает через стены и в дальние комнаты.\n"
            "• <b>5 GHz:</b> <code>{s1}</code> — максимальная скорость рядом с роутером.\n\n"
            "💡 Пароль одинаковый для обеих сетей. Если в дальней комнате «прыгает» Wi-Fi — подключитесь к 2.4 GHz.",
            rid=html.escape(router_id),
            s0=html.escape(s0),
            s1=html.escape(s1),
        )
        return True, msg

    def repair_podkop(self, router_id: str) -> tuple[bool, str]:
        if "podkop" not in self.enabled_actions:
            return False, tr("Модуль маршрутизации (Podkop/Tachyon) отключён в конфигурации.")
        script = (
            "if command -v tachyon >/dev/null 2>&1; then "
            "  if [ -x /etc/init.d/tachyon ] && grep -q 'reload_service' /etc/init.d/tachyon 2>/dev/null; then "
            "    (/etc/init.d/tachyon reload </dev/null >/dev/null 2>&1 || /etc/init.d/tachyon restart </dev/null >/dev/null 2>&1); "
            "  else "
            "    /usr/bin/tachyon restart </dev/null >/dev/null 2>&1; "
            "  fi; "
            "  sleep 3; "
            "  echo -n 'ENGINE=tachyon '; "
            "  (tachyon get_tachyon_core_status 2>/dev/null || (pgrep -f 'tachyon-core|sing-box' >/dev/null && echo 'running' || echo 'stopped')); "
            "elif command -v podkop >/dev/null 2>&1; then "
            "  /usr/bin/podkop restart </dev/null >/dev/null 2>&1 && sleep 3 && echo -n 'ENGINE=podkop ' && podkop get_sing_box_status; "
            "else "
            "  echo 'NO_ENGINE'; exit 1; "
            "fi"
        )
        return self._run_remote(router_id, "routing_restart", script, timeout=75)

    def update_lists(self, router_id: str) -> tuple[bool, str]:
        script = (
            "if command -v tachyon >/dev/null 2>&1; then "
            "  (tachyon list_update </dev/null >/dev/null 2>&1 || /etc/init.d/tachyon reload </dev/null >/dev/null 2>&1) && echo 'TACHYON_OK'; "
            "elif command -v podkop >/dev/null 2>&1; then "
            "  podkop list_update </dev/null >/dev/null 2>&1 && echo 'PODKOP_OK'; "
            "else echo 'NO_ENGINE'; exit 1; fi"
        )
        ok, out = self._run_remote(router_id, "list_update", script, timeout=75)
        if not ok:
            if "NO_ENGINE" in out:
                return False, tr("На роутере не найден Tachyon или Podkop")
            return False, out
        if "TACHYON_OK" in out:
            return True, tr("Tachyon: списки обновлены")
        if "PODKOP_OK" in out:
            return True, tr("Podkop: списки обновлены")
        return True, out

    def get_proxy_nodes(self, router_id: str) -> tuple[bool, str]:
        script = (
            "sec=$(sed -n 's/.*\"clash_api_secret\"[[:space:]]*:[[:space:]]*\"\\([^\"]*\\)\".*/\\1/p' /etc/tachyon/tachyon.json 2>/dev/null | head -n1); "
            "if [ -z \"$sec\" ]; then sec=$(sed -n 's/.*\"secret\"[[:space:]]*:[[:space:]]*\"\\([^\"]*\\)\".*/\\1/p' /etc/sing-box/config.json 2>/dev/null | head -n1); fi; "
            "lan=$(uci -q get network.lan.ipaddr 2>/dev/null || echo ''); "
            "for h in 127.0.0.1 $lan; do "
            "  if [ -n \"$sec\" ]; then "
            "    out=$(curl -fsS --max-time 4 -H \"Authorization: Bearer $sec\" \"http://${h}:9090/proxies\" 2>/dev/null || true); "
            "  else "
            "    out=$(curl -fsS --max-time 4 \"http://${h}:9090/proxies\" 2>/dev/null || true); "
            "  fi; "
            "  if [ -n \"$out\" ]; then printf '%s' \"$out\"; exit 0; fi; "
            "done; "
            "echo 'NO_CLASH_API'; exit 1"
        )
        ok, raw = self._run_remote(router_id, "proxy_nodes", script, timeout=12)
        if not ok or not raw or raw.startswith("NO_CLASH_API"):
            return False, tr("Clash API (:9090) не включён на этом роутере (yacd/dashboard отключён).")
        try:
            data = json.loads(raw)
            proxies = data.get("proxies") or {}
        except Exception as e:
            return False, tr("Ошибка разбора Clash API: {err}", err=e)

        groups: list[str] = []
        for name, info in sorted(proxies.items()):
            if not isinstance(info, dict):
                continue
            ptype = str(info.get("type") or "")
            if ptype not in ("URLTest", "Selector", "Fallback", "LoadBalance"):
                continue
            now = str(info.get("now") or "—")
            # Try to find latency of currently selected outbound
            delay_txt = ""
            sel = proxies.get(now) if isinstance(proxies.get(now), dict) else None
            hist = (sel.get("history") if sel else None) or info.get("history") or []
            if isinstance(hist, list) and hist:
                d_ms = hist[-1].get("delay")
                if isinstance(d_ms, (int, float)) and d_ms > 0:
                    delay_txt = f" ({int(d_ms)} ms)"
            groups.append(f"• {name} [{ptype}] → {now}{delay_txt}")
        if not groups:
            return True, tr("Clash API активен, но активных прокси-групп (URLTest/Selector) не найдено.")
        return True, tr("🌐 Прокси-группы ({rid}):\n", rid=router_id) + "\n".join(groups[:25])

    def switch_proxy_node(self, router_id: str, group: str, node: str) -> tuple[bool, str]:
        grp = (group or "").strip()
        nd = (node or "").strip()
        if not grp or not nd or "\n" in grp or "\n" in nd or len(grp) > 120 or len(nd) > 160:
            return False, tr("Некорректное имя группы или узла.")
        import urllib.parse
        enc_grp = urllib.parse.quote(grp, safe="")
        payload_json = json.dumps({"name": nd}, ensure_ascii=False).replace("'", "'\"'\"'")
        script = (
            "sec=$(sed -n 's/.*\"clash_api_secret\"[[:space:]]*:[[:space:]]*\"\\([^\"]*\\)\".*/\\1/p' /etc/tachyon/tachyon.json 2>/dev/null | head -n1); "
            "if [ -z \"$sec\" ]; then sec=$(sed -n 's/.*\"secret\"[[:space:]]*:[[:space:]]*\"\\([^\"]*\\)\".*/\\1/p' /etc/sing-box/config.json 2>/dev/null | head -n1); fi; "
            "lan=$(uci -q get network.lan.ipaddr 2>/dev/null || echo ''); "
            "for h in 127.0.0.1 $lan; do "
            f"  if [ -n \"$sec\" ]; then "
            f"    code=$(curl -s -o /dev/null -w '%{{http_code}}' --max-time 5 -X PUT -H \"Authorization: Bearer $sec\" -H 'Content-Type: application/json' -d '{payload_json}' \"http://${{h}}:9090/proxies/{enc_grp}\" 2>/dev/null || echo 000); "
            f"  else "
            f"    code=$(curl -s -o /dev/null -w '%{{http_code}}' --max-time 5 -X PUT -H 'Content-Type: application/json' -d '{payload_json}' \"http://${{h}}:9090/proxies/{enc_grp}\" 2>/dev/null || echo 000); "
            f"  fi; "
            "  if [ \"$code\" = '204' ] || [ \"$code\" = '200' ]; then echo \"SWITCHED:$code\"; exit 0; fi; "
            "  if [ \"$code\" != '000' ]; then echo \"HTTP_$code\"; exit 1; fi; "
            "done; "
            "echo 'NO_CLASH_API'; exit 1"
        )
        ok, out = self._run_remote(router_id, "proxy_switch", script, timeout=12)
        if ok and "SWITCHED:" in out:
            return True, tr("✅ Группа {grp} переключена на: {nd}", grp=grp, nd=nd)
        return False, tr("Не удалось переключить {grp} → {nd}: {out}", grp=grp, nd=nd, out=out)

    def check_domain_route(self, router_id: str, domain: str) -> tuple[bool, str]:
        dom = (domain or "").strip().lower().removeprefix("https://").removeprefix("http://").split("/")[0].split(":")[0]
        if not SAFE_DOMAIN_RE.match(dom):
            return False, tr("Некорректный домен. Пример: youtube.com или sber.ru")
        script = (
            f"ip=$(nslookup -type=A '{dom}' 127.0.0.1 2>/dev/null | awk '/^Address:/ && $2 !~ /^127\\.0\\.0\\.1/ && $2 !~ /:53$/{{print $2; exit}}'); "
            f"if [ -z \"$ip\" ]; then ip=$(nslookup '{dom}' 127.0.0.1 2>/dev/null | awk '/Address/ && !/127\\.0\\.0\\.1/ && !/#53/ && !/:53/{{print $NF; exit}}'); fi; "
            f"http=$(curl -s --max-time 6 -o /dev/null -w '%{{http_code}}/%{{time_total}}s' 'https://{dom}/' 2>/dev/null || echo '000/0s'); "
            f"echo \"IP=$ip\"; echo \"HTTP=$http\""
        )
        ok, out = self._run_remote(router_id, "route_check", script, timeout=15)
        if not ok:
            return False, tr("Ошибка проверки на {rid}: {out}", rid=router_id, out=out)
        ip_val, http_val = "", ""
        for ln in out.splitlines():
            if ln.startswith("IP="):
                ip_val = ln[3:].strip()
            elif ln.startswith("HTTP="):
                http_val = ln[5:].strip()
        is_fakeip = ip_val.startswith("198.18.") or ip_val.startswith("198.19.")
        route_txt = tr("🔀 Через прокси (FakeIP)") if is_fakeip else (tr("➡️ Напрямую (Direct)") if ip_val else tr("❓ Не удалось разрешить DNS"))
        return True, tr(
            "🧭 Маршрут {dom} ({rid}):\n• DNS IP: {ip}\n• Маршрут: {route}\n• HTTPS с роутера: {http}",
            dom=dom,
            rid=router_id,
            ip=ip_val or "—",
            route=route_txt,
            http=http_val or "—",
        )

    def get_global_check(self, router_id: str) -> tuple[bool, str]:
        script = (
            "if command -v tachyon >/dev/null 2>&1; then "
            "  eng='Tachyon'; "
            "  ver=$(tachyon --version 2>/dev/null | head -n1 || echo 'v1/v2'); "
            "  core=$(pgrep -f 'tachyon-core|sing-box' >/dev/null && echo 'UP' || echo 'DOWN'); "
            "elif command -v podkop >/dev/null 2>&1; then "
            "  eng='Podkop'; "
            "  ver=$(podkop show_version 2>/dev/null | head -n1 || echo 'installed'); "
            "  core=$(pgrep sing-box >/dev/null && echo 'UP' || echo 'DOWN'); "
            "else eng='None'; ver='—'; core='—'; fi; "
            "fip=$(nslookup -type=A youtube.com 127.0.0.1 2>/dev/null | awk '/Address/ && /198\\.1[89]\\./{print $NF; exit}'); "
            "nft_t=$(nft list tables 2>/dev/null | awk '{print $3}' | tr '\\n' ', ' | sed 's/, $//'); "
            "ram=$(free 2>/dev/null | awk '/Mem:/{printf \"%d/%d MB\", $3/1024, $2/1024}'); "
            "ov=$(df -h /overlay 2>/dev/null | awk 'NR==2{print $5}'); "
            "echo \"ENG=$eng ($ver)\"; echo \"CORE=$core\"; echo \"FAKEIP=${fip:-no}\"; echo \"NFT=$nft_t\"; echo \"RAM=$ram | Overlay $ov\""
        )
        ok, out = self._run_remote(router_id, "global_check", script, timeout=15)
        if not ok:
            return False, tr("Ошибка Global Check: {out}", out=out)
        kv = {}
        for ln in out.splitlines():
            if "=" in ln:
                k, v = ln.split("=", 1)
                kv[k.strip()] = v.strip()
        core_ico = "✅" if kv.get("CORE") == "UP" else "❌"
        fip_ico = "✅" if kv.get("FAKEIP", "no") != "no" else "⚠️"
        return True, tr(
            "🩺 Global Check ({rid})\n• Движок: {eng}\n• Ядро: {c_ico} {core}\n• FakeIP (youtube.com): {f_ico} {fip}\n• NFT таблицы: {nft}\n• Ресурсы: {ram}",
            rid=router_id,
            eng=kv.get("ENG", "—"),
            c_ico=core_ico,
            core=kv.get("CORE", "—"),
            f_ico=fip_ico,
            fip=kv.get("FAKEIP", "—"),
            nft=kv.get("NFT", "—"),
            ram=kv.get("RAM", "—"),
        )

    def repair_split5g(self, router_id: str) -> tuple[bool, str]:
        if "split5g" not in self.enabled_actions:
            return False, tr("Модуль split5g отключён в конфигурации.")
        if "mesh" in router_id.lower():
            return False, tr("Запрещено: mesh-узлы нельзя менять автоматически.")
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

    def repair_dns(self, router_id: str) -> tuple[bool, str]:
        if "dns" not in self.enabled_actions:
            return False, tr("Модуль dns отключён в конфигурации.")
        return self._run_remote(
            router_id,
            "dns_restart",
            "/etc/init.d/dnsmasq restart </dev/null >/dev/null 2>&1 && sleep 2 && pgrep dnsmasq | head -n1",
            timeout=25,
        )

    def get_router_logs(self, router_id: str) -> tuple[bool, str]:
        script = (
            "mem=$(free -m 2>/dev/null | awk '/Mem:/{printf \"%s/%s MB (free %s MB)\", $3, $2, $7}'); "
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
            return False, tr("❌ Нет связи с <code>{rid}</code> — автопочинка невозможна.", rid=html.escape(router_id))
        actions: list[str] = []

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
                actions.append(tr("{ico} Разделение 5G: <code>{out}</code>", ico="✅" if ok else "❌", out=html.escape(out)))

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
            return True, tr("✅ <b>Автопочинка <code>{rid}</code>:</b> проблем не обнаружено.\n\n", rid=html.escape(router_id)) + format_diag_report(router_id, d)
        return True, tr("🛠 <b>Автопочинка <code>{rid}</code> завершена:</b>\n", rid=html.escape(router_id)) + "\n".join(actions) + "\n\n" + format_diag_report(router_id, d)


def format_diag_report(router_id: str, d: dict[str, Any]) -> str:
    if not d.get("ok"):
        return tr("❌ Нет связи с <code>{rid}</code>: <code>{raw}</code>", rid=html.escape(router_id), raw=html.escape(str(d.get("raw", "")))[:200])
    lines = [tr("🔍 <b>Диагностика <code>{rid}</code></b>", rid=html.escape(router_id))]
    for ep in d.get("endpoints") or []:
        lines.append(f"• {html.escape(ep['name'])}: <code>{html.escape(ep['result'])}</code>")
    ts = d.get("TS") or tr("нет tailscale0")
    wh = d.get("WHITS", "0")
    lines.append(f"• Tailnet: <code>{html.escape(str(ts))}</code>")
    lines.append(tr("• Wi-Fi deauth/prune в логе: <code>{wh}</code>", wh=html.escape(str(wh))))
    serr = str(d.get("SERR") or "")[:240]
    if serr:
        lines.append(tr("• Ошибки sing-box:\n<code>{serr}</code>", serr=html.escape(serr)))
    return "\n".join(lines)
