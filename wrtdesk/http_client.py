"""Lightweight stdlib HTTP client (zero external runtime dependency)."""
from __future__ import annotations

import http.cookiejar
import json
import ssl
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any


@dataclass
class HttpResponse:
    status: int
    headers: dict[str, str]
    body: bytes

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")

    def json(self) -> Any:
        return json.loads(self.text)

    def header(self, name: str, default: str = "") -> str:
        low = name.lower()
        for k, v in self.headers.items():
            if k.lower() == low:
                return v
        return default


class HttpClient:
    """Thin wrapper over urllib with optional cookie jar and TLS toggle."""

    def __init__(self, *, verify_tls: bool = True, use_cookies: bool = False):
        self.verify_tls = verify_tls
        self.cookie_jar = http.cookiejar.CookieJar() if use_cookies else None
        handlers: list[Any] = []
        if not verify_tls:
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            handlers.append(urllib.request.HTTPSHandler(context=ctx))
        if self.cookie_jar is not None:
            handlers.append(urllib.request.HTTPCookieProcessor(self.cookie_jar))
        self._opener = urllib.request.build_opener(*handlers)

    def request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        json_body: Any = None,
        raw_body: bytes | None = None,
        form_body: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        timeout: float = 10.0,
    ) -> HttpResponse:
        if params:
            sep = "&" if "?" in url else "?"
            url = f"{url}{sep}{urllib.parse.urlencode(params)}"
        hdrs = dict(headers or {})
        data: bytes | None = None
        if raw_body is not None:
            data = raw_body
        elif json_body is not None:
            data = json.dumps(json_body).encode("utf-8")
            hdrs.setdefault("Content-Type", "application/json")
        elif form_body is not None:
            data = urllib.parse.urlencode(form_body).encode("utf-8")
            hdrs.setdefault("Content-Type", "application/x-www-form-urlencoded")

        req = urllib.request.Request(url, data=data, headers=hdrs, method=method.upper())
        try:
            with self._opener.open(req, timeout=timeout) as resp:
                raw_headers = {k: v for k, v in resp.headers.items()}
                return HttpResponse(status=resp.status, headers=raw_headers, body=resp.read())
        except urllib.error.HTTPError as e:
            raw_headers = {k: v for k, v in e.headers.items()} if e.headers else {}
            body = e.read() if hasattr(e, "read") else b""
            return HttpResponse(status=e.code, headers=raw_headers, body=body)
