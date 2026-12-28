"""Telegram Bot API wrapper with 429 RetryAfter handling."""
from __future__ import annotations

import json
import logging
import secrets
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from .http_client import HttpClient

log = logging.getLogger("wrtdesk.tg")


class TelegramClient:
    def __init__(self, token: str, *, base_url: str = "https://api.telegram.org"):
        self.token = token
        self.api_base = f"{base_url.rstrip('/')}/bot{token}"
        self.http = HttpClient(verify_tls=True)
        self.bot_id: int = 0
        self.bot_username: str = ""

    def call(self, method: str, payload: dict[str, Any] | None = None, *, timeout: float = 20.0, retries: int = 2) -> dict[str, Any]:
        url = f"{self.api_base}/{method}"
        for attempt in range(retries + 1):
            try:
                resp = self.http.request("POST", url, json_body=payload or {}, timeout=timeout)
                data = resp.json()
                if data.get("ok"):
                    return data
                if resp.status == 429 or data.get("error_code") == 429:
                    retry_after = int((data.get("parameters") or {}).get("retry_after") or 2)
                    if attempt < retries:
                        time.sleep(min(retry_after, 30))
                        continue
                return data
            except Exception as e:
                log.warning("TG %s error (attempt %d): %s", method, attempt + 1, e)
                if attempt < retries:
                    time.sleep(1.0)
                    continue
                return {"ok": False, "description": str(e)}
        return {"ok": False, "description": "max retries exceeded"}

    def get_me(self) -> dict[str, Any]:
        res = self.call("getMe", timeout=10.0, retries=1)
        if res.get("ok"):
            me = res["result"]
            self.bot_id = int(me.get("id") or 0)
            self.bot_username = str(me.get("username") or "")
        return res

    def get_updates(self, offset: int, timeout: int = 30) -> dict[str, Any]:
        url = f"{self.api_base}/getUpdates"
        try:
            resp = self.http.request(
                "GET",
                url,
                params={"timeout": timeout, "offset": offset},
                timeout=timeout + 10,
            )
            return resp.json()
        except Exception as e:
            log.warning("TG getUpdates error: %s", e)
            return {"ok": False, "description": str(e)}

    def send_msg(
        self,
        chat_id: int,
        text: str,
        *,
        reply_markup: dict[str, Any] | None = None,
        thread_id: int | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        if reply_markup:
            payload["reply_markup"] = reply_markup
        if thread_id:
            payload["message_thread_id"] = thread_id
        return self.call("sendMessage", payload)

    def edit_msg(
        self,
        chat_id: int,
        message_id: int | None,
        text: str,
        *,
        reply_markup: dict[str, Any] | None = None,
        thread_id: int | None = None,
    ) -> dict[str, Any]:
        if not message_id:
            return self.send_msg(chat_id, text, reply_markup=reply_markup, thread_id=thread_id)
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "message_id": int(message_id),
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        res = self.call("editMessageText", payload, retries=1)
        if res.get("ok"):
            return res
        desc = str(res.get("description") or "").lower()
        if "message is not modified" in desc:
            return {"ok": True, "unchanged": True}
        return self.send_msg(chat_id, text, reply_markup=reply_markup, thread_id=thread_id)

    def answer_cb(self, cb_id: str, text: str = "", *, alert: bool = False) -> dict[str, Any]:
        return self.call(
            "answerCallbackQuery",
            {"callback_query_id": cb_id, "text": text, "show_alert": alert},
            retries=0,
        )

    def create_forum_topic(self, chat_id: int, name: str) -> int | None:
        res = self.call("createForumTopic", {"chat_id": chat_id, "name": name[:128]}, retries=1)
        if res.get("ok"):
            return int(res["result"]["message_thread_id"])
        return None

    def send_document(
        self,
        chat_id: int,
        file_path: str | Path,
        *,
        caption: str = "",
        reply_markup: dict[str, Any] | None = None,
        thread_id: int | None = None,
        timeout: float = 35.0,
    ) -> dict[str, Any]:
        fp = Path(file_path)
        if not fp.exists():
            return {"ok": False, "description": f"file not found: {fp}"}
        file_bytes = fp.read_bytes()
        boundary = f"----WrtDeskBoundary{secrets.token_hex(12)}"
        parts: list[bytes] = []

        def add_field(name: str, value: str) -> None:
            parts.append(
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="{name}"\r\n\r\n'
                f"{value}\r\n".encode("utf-8")
            )

        add_field("chat_id", str(chat_id))
        if caption:
            add_field("caption", caption[:1024])
            add_field("parse_mode", "HTML")
        if thread_id:
            add_field("message_thread_id", str(thread_id))
        if reply_markup:
            add_field("reply_markup", json.dumps(reply_markup, ensure_ascii=False))

        parts.append(
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="document"; filename="{fp.name}"\r\n'
            f"Content-Type: application/gzip\r\n\r\n".encode("utf-8")
            + file_bytes
            + b"\r\n"
        )
        parts.append(f"--{boundary}--\r\n".encode("utf-8"))
        body = b"".join(parts)

        url = f"{self.api_base}/sendDocument"
        for attempt in range(2):
            req = urllib.request.Request(
                url,
                data=body,
                headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    data = json.loads(resp.read().decode("utf-8", "replace"))
                    if data.get("ok"):
                        return data
                    return data
            except urllib.error.HTTPError as e:
                raw = e.read().decode("utf-8", "replace")
                try:
                    data = json.loads(raw)
                except Exception:
                    data = {"ok": False, "description": f"HTTP {e.code}: {raw[:120]}"}
                if e.code == 429 and attempt == 0:
                    retry_after = int((data.get("parameters") or {}).get("retry_after") or 2)
                    time.sleep(min(retry_after, 30))
                    continue
                return data
            except Exception as e:
                log.warning("TG sendDocument error: %s", e)
                if attempt == 0:
                    time.sleep(1.0)
                    continue
                return {"ok": False, "description": str(e)}
        return {"ok": False, "description": "sendDocument failed"}
