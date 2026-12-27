"""3x-ui (MHSanaei) subscription provider (v3.x clients API + legacy v2.x inbounds)."""
from __future__ import annotations

import json
import urllib.parse
from typing import Any

from ..http_client import HttpClient
from . import BaseSubProvider, SubInfo


class Panel3xuiProvider(BaseSubProvider):
    name = "3xui"

    def __init__(
        self,
        *,
        base_url: str,
        web_base_path: str = "",
        username: str = "",
        password: str = "",
        api_variant: str = "v3",
        timeout: float = 8.0,
        verify_tls: bool = True,
    ):
        self.base_url = base_url.rstrip("/")
        wbp = web_base_path.strip("/")
        self.prefix = f"/{wbp}" if wbp else ""
        self.username = username
        self.password = password
        self.api_variant = api_variant.lower()
        self.timeout = timeout
        self.http = HttpClient(verify_tls=verify_tls, use_cookies=True)
        self._logged_in = False

    def _url(self, path: str) -> str:
        return f"{self.base_url}{self.prefix}{path}"

    def login(self) -> bool:
        resp = self.http.request(
            "POST",
            self._url("/login"),
            form_body={"username": self.username, "password": self.password},
            timeout=self.timeout,
        )
        if resp.status != 200:
            self._logged_in = False
            return False
        try:
            data = resp.json()
            self._logged_in = bool(data.get("success", True))
            return self._logged_in
        except Exception:
            self._logged_in = False
            return False

    def _authed_get(self, path: str) -> dict[str, Any]:
        if not self._logged_in:
            self.login()
        resp = self.http.request("GET", self._url(path), timeout=self.timeout)
        if resp.status in (401, 403) or (resp.status == 200 and not resp.text.strip().startswith("{")):
            if self.login():
                resp = self.http.request("GET", self._url(path), timeout=self.timeout)
        if resp.status != 200:
            raise RuntimeError(f"3x-ui HTTP {resp.status}")
        return resp.json()

    def _parse_client(self, obj: dict[str, Any], fallback_name: str) -> SubInfo:
        exp_ms = int(obj.get("expiryTime") or 0)
        exp_ts = exp_ms // 1000 if exp_ms > 10_000_000_000 else exp_ms
        up = int(obj.get("up") or 0)
        down = int(obj.get("down") or 0)
        total = int(obj.get("total") or obj.get("totalGB") or 0)
        return SubInfo(
            ok=True,
            provider=self.name,
            client_name=str(fallback_name or obj.get("email") or ""),
            upload_bytes=up,
            download_bytes=down,
            total_bytes=total,
            expire_ts=max(0, exp_ts),
            enabled=bool(obj.get("enable", True)),
        )

    def fetch(self, sub_ref: str, client_name: str = "") -> SubInfo:
        try:
            ref_q = urllib.parse.quote(sub_ref, safe="")
            if self.api_variant == "v3":
                # Поддерживаем префикс subId:xxx или прямой поиск по email -> fallback subId
                if sub_ref.startswith("subId:"):
                    data = self._authed_get(f"/panel/api/clients/get/subId/{urllib.parse.quote(sub_ref[6:], safe='')}")
                else:
                    data = self._authed_get(f"/panel/api/clients/traffic/{ref_q}")
                    if not data.get("obj"):
                        data = self._authed_get(f"/panel/api/clients/get/{ref_q}")
                obj = data.get("obj")
                if isinstance(obj, list) and obj:
                    obj = obj[0]
                if not isinstance(obj, dict):
                    return SubInfo(ok=False, provider=self.name, client_name=client_name, error="Клиент не найден в 3x-ui")
                return self._parse_client(obj, client_name)

            # legacy_inbounds (v2.x)
            data = self._authed_get("/panel/api/inbounds/list")
            for inbound in data.get("obj") or []:
                for st in inbound.get("clientStats") or []:
                    if st.get("email") == sub_ref:
                        return self._parse_client(st, client_name)
                try:
                    settings = json.loads(inbound.get("settings") or "{}")
                except Exception:
                    settings = {}
                for cl in settings.get("clients") or []:
                    if cl.get("email") == sub_ref or cl.get("subId") == sub_ref:
                        return self._parse_client(cl, client_name)
            return SubInfo(ok=False, provider=self.name, client_name=client_name, error="Клиент не найден в 3x-ui inbounds")
        except Exception as e:
            return SubInfo(ok=False, provider=self.name, client_name=client_name, error=str(e)[:160])

    def healthcheck(self) -> tuple[bool, str]:
        try:
            ok = self.login()
            return (True, f"3x-ui OK ({self.api_variant})") if ok else (False, "3x-ui ошибка авторизации")
        except Exception as e:
            return False, f"3x-ui недоступен: {e}"
