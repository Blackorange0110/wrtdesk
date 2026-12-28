"""SQLite WAL storage with versioned migrations and SHA-256 bind tokens."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import sqlite3
import time
from pathlib import Path
from typing import Iterator

from .i18n import tr


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


class Storage:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_db()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        con = sqlite3.connect(str(self.db_path), timeout=10.0)
        try:
            con.execute("PRAGMA journal_mode=WAL;")
            con.execute("PRAGMA busy_timeout=5000;")
            yield con
        finally:
            con.close()

    def init_db(self) -> None:
        with self._connect() as con:
            con.executescript(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version INTEGER PRIMARY KEY,
                    applied_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT
                );
                CREATE TABLE IF NOT EXISTS router_owners (
                    router_id TEXT NOT NULL,
                    telegram_id INTEGER NOT NULL,
                    username TEXT,
                    bound_at INTEGER NOT NULL,
                    PRIMARY KEY (router_id, telegram_id)
                );
                CREATE TABLE IF NOT EXISTS bind_tokens (
                    token_hash TEXT PRIMARY KEY,
                    router_id TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    used INTEGER DEFAULT 0,
                    used_at INTEGER DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS router_topics (
                    router_id TEXT PRIMARY KEY,
                    thread_id INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS router_subs (
                    router_id TEXT PRIMARY KEY,
                    client_name TEXT NOT NULL DEFAULT '',
                    provider TEXT NOT NULL DEFAULT '',
                    sub_ref TEXT NOT NULL,
                    updated_at INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS external_subs (
                    router_id TEXT PRIMARY KEY,
                    client_name TEXT NOT NULL DEFAULT '',
                    expire_ts INTEGER NOT NULL DEFAULT 0,
                    upload_bytes INTEGER NOT NULL DEFAULT 0,
                    download_bytes INTEGER NOT NULL DEFAULT 0,
                    total_bytes INTEGER NOT NULL DEFAULT 0,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    billing_url TEXT NOT NULL DEFAULT '',
                    updated_at INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS managed_routers (
                    router_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL DEFAULT '',
                    ssh_host TEXT NOT NULL DEFAULT '127.0.0.1',
                    ssh_port INTEGER NOT NULL DEFAULT 22,
                    ssh_user TEXT NOT NULL DEFAULT 'root',
                    model TEXT NOT NULL DEFAULT 'OpenWrt',
                    release TEXT NOT NULL DEFAULT '—',
                    uptime INTEGER NOT NULL DEFAULT 0,
                    temp TEXT NOT NULL DEFAULT '—',
                    status_json TEXT NOT NULL DEFAULT '{}',
                    last_seen INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS alert_state (
                    router_id TEXT PRIMARY KEY,
                    was_offline INTEGER DEFAULT 0,
                    last_alert INTEGER DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS expiry_notified (
                    router_id TEXT NOT NULL,
                    tag TEXT NOT NULL,
                    sent_at INTEGER NOT NULL,
                    PRIMARY KEY (router_id, tag)
                );
                CREATE TABLE IF NOT EXISTS audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts INTEGER NOT NULL,
                    actor_id INTEGER NOT NULL,
                    router_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    ok INTEGER NOT NULL,
                    summary TEXT NOT NULL DEFAULT ''
                );
                """
            )
            con.execute(
                "INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES(1, ?)",
                (int(time.time()),),
            )
            con.commit()

    def get_setting(self, key: str, default: str = "") -> str:
        with self._connect() as con:
            row = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
            return row[0] if row and row[0] is not None else default

    def set_setting(self, key: str, value: str) -> None:
        with self._connect() as con:
            con.execute("INSERT OR REPLACE INTO settings(key, value) VALUES(?, ?)", (key, str(value)))
            con.commit()

    # --- Owners ---
    def bind_owner(self, router_id: str, telegram_id: int, username: str) -> None:
        with self._connect() as con:
            con.execute(
                "INSERT OR REPLACE INTO router_owners(router_id, telegram_id, username, bound_at) VALUES(?, ?, ?, ?)",
                (router_id, int(telegram_id), username, int(time.time())),
            )
            con.commit()

    def get_user_routers(self, telegram_id: int) -> list[str]:
        with self._connect() as con:
            rows = con.execute(
                "SELECT router_id FROM router_owners WHERE telegram_id=? ORDER BY bound_at",
                (int(telegram_id),),
            ).fetchall()
        return [r[0] for r in rows]

    def get_router_owners(self, router_id: str) -> list[int]:
        with self._connect() as con:
            rows = con.execute(
                "SELECT telegram_id FROM router_owners WHERE router_id=?",
                (router_id,),
            ).fetchall()
        return [int(r[0]) for r in rows]

    def list_all_owners(self) -> list[tuple[str, int, str]]:
        with self._connect() as con:
            rows = con.execute(
                "SELECT router_id, telegram_id, username FROM router_owners ORDER BY router_id, bound_at"
            ).fetchall()
        return [(r[0], int(r[1]), r[2] or "") for r in rows]

    def list_distinct_owner_ids(self, exclude_ids: set[int]) -> list[int]:
        with self._connect() as con:
            rows = con.execute("SELECT DISTINCT telegram_id FROM router_owners").fetchall()
        return [int(r[0]) for r in rows if int(r[0]) not in exclude_ids]

    def unbind_user(self, telegram_id: int, router_id: str | None = None) -> int:
        with self._connect() as con:
            if router_id:
                cur = con.execute(
                    "DELETE FROM router_owners WHERE router_id=? AND telegram_id=?",
                    (router_id, int(telegram_id)),
                )
            else:
                cur = con.execute("DELETE FROM router_owners WHERE telegram_id=?", (int(telegram_id),))
            con.commit()
            return cur.rowcount

    # --- Bind tokens (SHA-256 hashed) ---
    def create_bind_token(self, raw_token: str, router_id: str) -> None:
        now = int(time.time())
        with self._connect() as con:
            con.execute(
                "INSERT INTO bind_tokens(token_hash, router_id, created_at, used, used_at) VALUES(?, ?, ?, 0, 0)",
                (hash_token(raw_token), router_id, now),
            )
            con.commit()

    def consume_bind_token(self, raw_token: str, ttl_sec: int) -> tuple[str, str | None]:
        """Return (status, router_id): status in {'ok', 'invalid', 'used', 'expired'}."""
        th = hash_token(raw_token)
        now = int(time.time())
        with self._connect() as con:
            row = con.execute(
                "SELECT router_id, used, created_at FROM bind_tokens WHERE token_hash=?",
                (th,),
            ).fetchone()
            if not row:
                return "invalid", None
            rid, used, created_at = row
            if used:
                return "used", rid
            if now - int(created_at or 0) > ttl_sec:
                return "expired", rid
            con.execute("UPDATE bind_tokens SET used=1, used_at=? WHERE token_hash=?", (now, th))
            con.commit()
            return "ok", rid

    # --- Topics ---
    def get_topic(self, router_id: str) -> int | None:
        with self._connect() as con:
            row = con.execute("SELECT thread_id FROM router_topics WHERE router_id=?", (router_id,)).fetchone()
        return int(row[0]) if row else None

    def set_topic(self, router_id: str, thread_id: int) -> None:
        with self._connect() as con:
            con.execute(
                "INSERT OR REPLACE INTO router_topics(router_id, thread_id) VALUES(?, ?)",
                (router_id, int(thread_id)),
            )
            con.commit()

    def router_by_topic(self, thread_id: int) -> str | None:
        with self._connect() as con:
            row = con.execute("SELECT router_id FROM router_topics WHERE thread_id=?", (int(thread_id),)).fetchone()
        return row[0] if row else None

    # --- Subscriptions mapping ---
    def set_router_sub(self, router_id: str, sub_ref: str, client_name: str = "", provider: str = "") -> None:
        with self._connect() as con:
            con.execute(
                "INSERT OR REPLACE INTO router_subs(router_id, client_name, provider, sub_ref, updated_at) VALUES(?, ?, ?, ?, ?)",
                (router_id, client_name, provider, sub_ref, int(time.time())),
            )
            con.commit()

    def get_router_sub(self, router_id: str) -> tuple[str, str, str] | None:
        """Return (client_name, provider, sub_ref)."""
        with self._connect() as con:
            row = con.execute(
                "SELECT client_name, provider, sub_ref FROM router_subs WHERE router_id=?",
                (router_id,),
            ).fetchone()
        return (row[0] or "", row[1] or "", row[2]) if row else None

    def list_router_subs(self) -> list[tuple[str, str, str, str]]:
        with self._connect() as con:
            rows = con.execute(
                "SELECT router_id, client_name, provider, sub_ref FROM router_subs ORDER BY router_id"
            ).fetchall()
        return [(r[0], r[1] or "", r[2] or "", r[3]) for r in rows]

    # --- External pushed subscriptions (from shop bots / CRM) ---
    def upsert_external_sub(
        self,
        router_id: str,
        *,
        client_name: str = "",
        expire_ts: int = 0,
        upload_bytes: int = 0,
        download_bytes: int = 0,
        total_bytes: int = 0,
        enabled: bool = True,
        billing_url: str = "",
    ) -> None:
        with self._connect() as con:
            con.execute(
                """
                INSERT OR REPLACE INTO external_subs(
                    router_id, client_name, expire_ts, upload_bytes, download_bytes,
                    total_bytes, enabled, billing_url, updated_at
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    router_id,
                    client_name,
                    int(expire_ts or 0),
                    int(upload_bytes or 0),
                    int(download_bytes or 0),
                    int(total_bytes or 0),
                    1 if enabled else 0,
                    billing_url,
                    int(time.time()),
                ),
            )
            con.commit()

    def get_external_sub(self, router_id: str) -> dict | None:
        with self._connect() as con:
            row = con.execute(
                "SELECT client_name, expire_ts, upload_bytes, download_bytes, total_bytes, enabled, billing_url, updated_at "
                "FROM external_subs WHERE router_id=?",
                (router_id,),
            ).fetchone()
        if not row:
            return None
        return {
            "client_name": row[0] or "",
            "expire_ts": int(row[1] or 0),
            "upload_bytes": int(row[2] or 0),
            "download_bytes": int(row[3] or 0),
            "total_bytes": int(row[4] or 0),
            "enabled": bool(row[5]),
            "billing_url": row[6] or "",
            "updated_at": int(row[7] or 0),
        }

    def list_external_subs(self) -> list[tuple[str, dict]]:
        with self._connect() as con:
            rows = con.execute(
                "SELECT router_id, client_name, expire_ts, upload_bytes, download_bytes, total_bytes, enabled, billing_url, updated_at "
                "FROM external_subs ORDER BY router_id"
            ).fetchall()
        return [
            (
                r[0],
                {
                    "client_name": r[1] or "",
                    "expire_ts": int(r[2] or 0),
                    "upload_bytes": int(r[3] or 0),
                    "download_bytes": int(r[4] or 0),
                    "total_bytes": int(r[5] or 0),
                    "enabled": bool(r[6]),
                    "billing_url": r[7] or "",
                    "updated_at": int(r[8] or 0),
                },
            )
            for r in rows
        ]

    # --- Alerts & expiry dedup ---
    def get_alert_state(self, router_id: str) -> tuple[int, int]:
        with self._connect() as con:
            row = con.execute(
                "SELECT was_offline, last_alert FROM alert_state WHERE router_id=?",
                (router_id,),
            ).fetchone()
        return (int(row[0]), int(row[1])) if row else (0, 0)

    def set_alert_state(self, router_id: str, was_offline: int) -> None:
        with self._connect() as con:
            con.execute(
                "INSERT OR REPLACE INTO alert_state(router_id, was_offline, last_alert) VALUES(?, ?, ?)",
                (router_id, int(was_offline), int(time.time())),
            )
            con.commit()

    def was_expiry_notified(self, router_id: str, tag: str) -> bool:
        with self._connect() as con:
            row = con.execute(
                "SELECT 1 FROM expiry_notified WHERE router_id=? AND tag=?",
                (router_id, tag),
            ).fetchone()
        return row is not None

    def mark_expiry_notified(self, router_id: str, tag: str) -> None:
        with self._connect() as con:
            con.execute(
                "INSERT OR REPLACE INTO expiry_notified(router_id, tag, sent_at) VALUES(?, ?, ?)",
                (router_id, tag, int(time.time())),
            )
            con.commit()

    # --- Audit ---
    def log_audit(self, actor_id: int, router_id: str, action: str, ok: bool, summary: str = "") -> None:
        with self._connect() as con:
            con.execute(
                "INSERT INTO audit_log(ts, actor_id, router_id, action, ok, summary) VALUES(?, ?, ?, ?, ?, ?)",
                (int(time.time()), int(actor_id), router_id, action, 1 if ok else 0, summary[:500]),
            )
            con.commit()

    def list_recent_audit(self, limit: int = 12) -> list[tuple[int, int, str, str, bool, str]]:
        with self._connect() as con:
            rows = con.execute(
                "SELECT ts, actor_id, router_id, action, ok, summary FROM audit_log ORDER BY id DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
        return [(int(r[0]), int(r[1]), str(r[2]), str(r[3]), bool(r[4]), str(r[5] or "")) for r in rows]

    # --- Native WrtDesk Agent routers ---
    def upsert_managed_router(
        self,
        router_id: str,
        *,
        name: str = "",
        ssh_host: str = "127.0.0.1",
        ssh_port: int = 22,
        ssh_user: str = "root",
        model: str = "OpenWrt",
        release: str = "—",
        uptime: int = 0,
        temp: str = "—",
        status_json: str = "{}",
    ) -> None:
        with self._connect() as con:
            con.execute(
                """
                INSERT OR REPLACE INTO managed_routers(
                    router_id, name, ssh_host, ssh_port, ssh_user,
                    model, release, uptime, temp, status_json, last_seen
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    router_id,
                    name or router_id,
                    ssh_host or "127.0.0.1",
                    int(ssh_port or 22),
                    ssh_user or "root",
                    model or "OpenWrt",
                    release or "—",
                    int(uptime or 0),
                    temp or "—",
                    status_json or "{}",
                    int(time.time()),
                ),
            )
            con.commit()

    def list_managed_routers(self) -> list[dict]:
        with self._connect() as con:
            rows = con.execute(
                "SELECT router_id, name, ssh_host, ssh_port, ssh_user, model, release, uptime, temp, status_json, last_seen "
                "FROM managed_routers ORDER BY router_id"
            ).fetchall()
        return [
            {
                "id": r[0],
                "name": r[1] or r[0],
                "ssh_host": r[2] or "127.0.0.1",
                "ssh_port": int(r[3] or 22),
                "ssh_user": r[4] or "root",
                "model": r[5] or "OpenWrt",
                "release": r[6] or "—",
                "uptime": int(r[7] or 0),
                "temp": r[8] or "—",
                "status_json": r[9] or "{}",
                "last_seen": int(r[10] or 0),
            }
            for r in rows
        ]

    def allocate_next_ssh_port(self, router_id: str, start: int = 20101, end: int = 20999) -> int:
        with self._connect() as con:
            existing = con.execute(
                "SELECT ssh_port FROM managed_routers WHERE router_id=?",
                (router_id,),
            ).fetchone()
            if existing and start <= int(existing[0] or 0) <= end:
                return int(existing[0])
            used = {
                int(r[0])
                for r in con.execute("SELECT ssh_port FROM managed_routers WHERE ssh_port IS NOT NULL").fetchall()
            }
        for port in range(int(start), int(end) + 1):
            if port not in used:
                return port
        raise RuntimeError(tr("Нет свободных портов в диапазоне {start}..{end}", start=start, end=end))

    def reserve_managed_router(self, router_id: str, ssh_port: int, ssh_user: str = "root") -> None:
        with self._connect() as con:
            row = con.execute("SELECT 1 FROM managed_routers WHERE router_id=?", (router_id,)).fetchone()
            if row:
                con.execute(
                    "UPDATE managed_routers SET ssh_port=?, ssh_user=? WHERE router_id=?",
                    (int(ssh_port), ssh_user or "root", router_id),
                )
            else:
                con.execute(
                    """
                    INSERT INTO managed_routers(
                        router_id, name, ssh_host, ssh_port, ssh_user,
                        model, release, uptime, temp, status_json, last_seen
                    ) VALUES(?, ?, '127.0.0.1', ?, ?, 'OpenWrt', '—', 0, '—', '{}', 0)
                    """,
                    (router_id, router_id, int(ssh_port), ssh_user or "root"),
                )
            con.commit()

    def rebind_router(self, old_id: str, new_id: str) -> dict[str, Any]:
        """Atomically move owners and subscriptions from old_id to new_id in one transaction."""
        if not old_id or not new_id or old_id == new_id:
            return {"ok": False, "error": tr("Укажите два разных router_id.")}
        with self._connect() as con:
            try:
                con.execute("BEGIN IMMEDIATE")
                old_owners = [
                    (int(r[0]), str(r[1] or ""))
                    for r in con.execute(
                        "SELECT telegram_id, username FROM router_owners WHERE router_id=?",
                        (old_id,),
                    ).fetchall()
                ]
                old_sub = con.execute("SELECT 1 FROM router_subs WHERE router_id=?", (old_id,)).fetchone()
                old_ext = con.execute("SELECT 1 FROM external_subs WHERE router_id=?", (old_id,)).fetchone()
                if not old_owners and not old_sub and not old_ext:
                    con.execute("ROLLBACK")
                    return {"ok": False, "error": tr("На {old_id} нет привязанных клиентов и подписок.", old_id=old_id)}

                new_owners = con.execute("SELECT 1 FROM router_owners WHERE router_id=?", (new_id,)).fetchone()
                new_sub = con.execute("SELECT 1 FROM router_subs WHERE router_id=?", (new_id,)).fetchone()
                new_ext = con.execute("SELECT 1 FROM external_subs WHERE router_id=?", (new_id,)).fetchone()
                if new_owners or (old_sub and new_sub) or (old_ext and new_ext):
                    con.execute("ROLLBACK")
                    return {
                        "ok": False,
                        "error": tr("На целевом роутере {new_id} уже есть привязанный клиент или подписка. Сначала отвяжите его.", new_id=new_id),
                    }

                con.execute("UPDATE router_owners SET router_id=? WHERE router_id=?", (new_id, old_id))
                if old_sub:
                    con.execute("UPDATE router_subs SET router_id=? WHERE router_id=?", (new_id, old_id))
                if old_ext:
                    con.execute("UPDATE external_subs SET router_id=? WHERE router_id=?", (new_id, old_id))
                con.commit()
                return {
                    "ok": True,
                    "moved_owners": old_owners,
                    "moved_sub": bool(old_sub),
                    "moved_ext_sub": bool(old_ext),
                }
            except Exception as e:
                try:
                    con.execute("ROLLBACK")
                except Exception:
                    pass
                return {"ok": False, "error": str(e)}
