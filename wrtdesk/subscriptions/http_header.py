"""HTTP Subscription-Userinfo provider (HEAD + GET Range: bytes=0-0 fallback)."""
from __future__ import annotations

from ..http_client import HttpClient
from ..i18n import tr
from . import BaseSubProvider, SubInfo


def parse_userinfo_header(hdr: str) -> dict[str, int]:
    vals: dict[str, int] = {}
    for part in (hdr or "").split(";"):
        if "=" in part:
            k, v = part.strip().split("=", 1)
            try:
                vals[k.strip().lower()] = int(v.strip())
            except ValueError:
                pass
    return vals


class HttpHeaderSubProvider(BaseSubProvider):
    name = "http_header"

    def __init__(self, *, url_template: str = "", user_agent: str = "v2rayN/7.0", timeout: float = 6.0):
        self.url_template = url_template
        self.user_agent = user_agent
        self.timeout = timeout
        self.http = HttpClient(verify_tls=True)

    def _resolve_url(self, sub_ref: str) -> str:
        if sub_ref.startswith("http://") or sub_ref.startswith("https://"):
            return sub_ref
        if self.url_template:
            return self.url_template.replace("{sub_ref}", sub_ref)
        raise ValueError(tr("sub_ref не является URL и subscriptions.http_header.url_template не задан"))

    def fetch(self, sub_ref: str, client_name: str = "") -> SubInfo:
        try:
            url = self._resolve_url(sub_ref)
            hdrs = {"User-Agent": self.user_agent}
            resp = self.http.request("HEAD", url, headers=hdrs, timeout=self.timeout)
            hdr = resp.header("subscription-userinfo", "")
            if not hdr or resp.status in (403, 405, 501):
                resp = self.http.request(
                    "GET",
                    url,
                    headers={**hdrs, "Range": "bytes=0-0"},
                    timeout=self.timeout,
                )
                hdr = resp.header("subscription-userinfo", "")
            if not hdr:
                return SubInfo(ok=False, provider=self.name, client_name=client_name, error=tr("Заголовок Subscription-Userinfo пуст (HTTP {status})", status=resp.status))
            vals = parse_userinfo_header(hdr)
            return SubInfo(
                ok=True,
                provider=self.name,
                client_name=client_name,
                upload_bytes=vals.get("upload", 0),
                download_bytes=vals.get("download", 0),
                total_bytes=vals.get("total", 0),
                expire_ts=vals.get("expire", 0),
                enabled=True,
            )
        except Exception as e:
            return SubInfo(ok=False, provider=self.name, client_name=client_name, error=str(e)[:160])

    def healthcheck(self) -> tuple[bool, str]:
        return True, "http_header OK"
