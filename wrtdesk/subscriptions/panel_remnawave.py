"""Remnawave v3.x REST API subscription provider (Bearer auth)."""
from __future__ import annotations

import urllib.parse
from datetime import datetime
from typing import Any

from ..http_client import HttpClient
from . import BaseSubProvider, SubInfo


def _parse_iso_ts(val: Any) -> int:
    if not val:
        return 0
    if isinstance(val, (int, float)):
        return int(val // 1000) if val > 10_000_000_000 else int(val)
    s = str(val).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        return int(datetime.fromisoformat(s).timestamp())
    except ValueError:
        return 0


class PanelRemnawaveProvider(BaseSubProvider):
    name = "remnawave"

    def __init__(self, *, base_url: str, api_token: str, timeout: float = 8.0, verify_tls: bool = True):
        self.base_url = base_url.rstrip("/")
        self.api_token = api_token
        self.timeout = timeout
        self.http = HttpClient(verify_tls=verify_tls)

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_token}",
            "Accept": "application/json",
        }

    def _get_json(self, path: str) -> tuple[int, dict[str, Any]]:
        resp = self.http.request("GET", f"{self.base_url}{path}", headers=self._headers(), timeout=self.timeout)
        try:
            return resp.status, resp.json()
        except Exception:
            return resp.status, {}

    def fetch(self, sub_ref: str, client_name: str = "") -> SubInfo:
        try:
            if sub_ref.startswith("short:"):
                endpoint = f"/api/users/by-short-uuid/{urllib.parse.quote(sub_ref[6:], safe='')}"
            elif sub_ref.startswith("uuid:"):
                endpoint = f"/api/users/{urllib.parse.quote(sub_ref[5:], safe='')}"
            else:
                endpoint = f"/api/users/by-username/{urllib.parse.quote(sub_ref, safe='')}"

            status, data = self._get_json(endpoint)
            if status == 404 and not sub_ref.startswith(("short:", "uuid:")):
                status, data = self._get_json(f"/api/users/by-short-uuid/{urllib.parse.quote(sub_ref, safe='')}")
            if status != 200:
                return SubInfo(ok=False, provider=self.name, client_name=client_name, error=f"Remnawave HTTP {status}")

            user = data.get("response") if isinstance(data.get("response"), dict) else data
            exp_ts = _parse_iso_ts(user.get("expireAt"))
            used = int(user.get("usedTrafficBytes") or 0)
            limit = int(user.get("trafficLimitBytes") or 0)
            st_val = str(user.get("status") or "ACTIVE").upper()
            last_req = str(user.get("subLastUserAgent") or user.get("subLastOpenedAt") or "")
            return SubInfo(
                ok=True,
                provider=self.name,
                client_name=str(client_name or user.get("username") or ""),
                upload_bytes=0,
                download_bytes=used,
                total_bytes=limit,
                expire_ts=exp_ts,
                enabled=(st_val == "ACTIVE"),
                last_sub_request=last_req,
            )
        except Exception as e:
            return SubInfo(ok=False, provider=self.name, client_name=client_name, error=str(e)[:160])

    def healthcheck(self) -> tuple[bool, str]:
        try:
            status, _ = self._get_json("/api/users?size=1&start=0")
            return (True, "remnawave OK") if status == 200 else (False, f"remnawave HTTP {status}")
        except Exception as e:
            return False, f"remnawave недоступен: {e}"
