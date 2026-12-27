"""CLI utility for WrtDesk: run, init, doctor, healthcheck, keygen, issue-license, verify-license."""
from __future__ import annotations

import argparse
import logging
import os
import stat
import sys
import time
from pathlib import Path

from . import __version__
from .bot import WrtDeskBot
from .config import load_config
from .inventory import build_inventory
from .license import generate_keypair, issue_license, verify_license
from .subscriptions import build_subscriptions
from .telegram_api import TelegramClient


def cmd_doctor(args: argparse.Namespace) -> int:
    cfg = load_config(config_path=args.config, env_path=args.env, messages_path=args.messages, data_dir=args.data_dir)
    ok_all = True

    def report(ok: bool, name: str, detail: str) -> None:
        nonlocal ok_all
        if not ok:
            ok_all = False
        print(f"[{'OK' if ok else 'FAIL'}] {name}: {detail}")

    report(cfg.config_path.exists(), "config.yaml", str(cfg.config_path))
    report(bool(cfg.bot_token), "BOT_TOKEN", "задан" if cfg.bot_token else "не задан в .env")
    report(bool(cfg.admin_ids), "admin_ids", str(sorted(cfg.admin_ids)) if cfg.admin_ids else "не задан ни один админ")

    bot_id = 0
    if cfg.bot_token:
        tg = TelegramClient(cfg.bot_token)
        me = tg.get_me()
        if me.get("ok"):
            bot_id = tg.bot_id
            report(True, "Telegram getMe", f"@{tg.bot_username} (id={tg.bot_id})")
        else:
            report(False, "Telegram getMe", str(me.get("description")))

    lic = verify_license(cfg.license_key, expected_bot_id=bot_id)
    report(True, "License", f"tier={lic.tier}, max_routers={lic.max_routers}, status={lic.reason}")

    inv = build_inventory(cfg, lic)
    if not inv.providers:
        report(False, "Inventory", "не включён ни один провайдер (hub_api / hub_db / yaml)")
    for p in inv.providers:
        p_ok, p_msg = p.healthcheck()
        report(p_ok, f"Inventory:{p.name}", p_msg)

    subs = build_subscriptions(cfg, lic)
    for name, sp in subs.providers.items():
        s_ok, s_msg = sp.healthcheck()
        report(s_ok, f"Subscriptions:{name}", s_msg)

    ssh_key = str(cfg.raw.get("ssh", {}).get("default_key") or "")
    if ssh_key:
        kp = Path(ssh_key)
        if kp.exists():
            mode = stat.S_IMODE(kp.stat().st_mode)
            safe_perm = (mode & 0o077) == 0 or os.name == "nt"
            report(safe_perm, "SSH key", f"{ssh_key} (mode={oct(mode)})")
        else:
            report(False, "SSH key", f"файл не найден: {ssh_key}")

    return 0 if ok_all else 1


def cmd_healthcheck(args: argparse.Namespace) -> int:
    cfg = load_config(config_path=args.config, env_path=args.env, messages_path=args.messages, data_dir=args.data_dir)
    if not cfg.heartbeat_path.exists():
        return 1
    try:
        ts = int(cfg.heartbeat_path.read_text(encoding="utf-8").strip())
        return 0 if (time.time() - ts) < 120 else 1
    except Exception:
        return 1


def cmd_init(args: argparse.Namespace) -> int:
    target = Path(args.dir or ".")
    (target / "config").mkdir(parents=True, exist_ok=True)
    (target / "data").mkdir(parents=True, exist_ok=True)
    (target / "keys").mkdir(parents=True, exist_ok=True)

    root = Path(__file__).resolve().parent.parent
    examples_dir = root / "examples" if (root / "examples").exists() else root
    copies = [
        ("config.example.yaml", target / "config" / "config.yaml"),
        ("messages.ru.example.yaml", target / "config" / "messages.yaml"),
        ("routers.example.yaml", target / "config" / "routers.yaml"),
        (".env.example", target / ".env"),
    ]
    for src_name, dst in copies:
        src = examples_dir / src_name
        if src.exists() and not dst.exists():
            dst.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
            print(f"Created {dst}")
        elif dst.exists():
            print(f"Exists  {dst} (skipped)")
    print("Готово. Заполните .env и config/config.yaml, затем запустите: python -m wrtdesk.cli doctor")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    cfg = load_config(config_path=args.config, env_path=args.env, messages_path=args.messages, data_dir=args.data_dir)
    bot = WrtDeskBot(cfg)
    bot.run_forever()
    return 0


def cmd_keygen(_: argparse.Namespace) -> int:
    priv, pub = generate_keypair()
    print(f"PRIVATE_KEY (хранить в секрете вне Git!):\n{priv}\n")
    print(f"PUBLIC_KEY (вшить в wrtdesk/license.py или WRTDESK_LICENSE_PUBKEY):\n{pub}")
    return 0


def cmd_issue_license(args: argparse.Namespace) -> int:
    key = issue_license(
        args.private_key,
        tier=args.tier,
        customer=args.customer,
        bot_id=args.bot_id,
        max_routers=args.max_routers,
        updates_until=args.updates_until,
    )
    print(key)
    return 0


def cmd_verify_license(args: argparse.Namespace) -> int:
    st = verify_license(args.license_key, expected_bot_id=args.bot_id, public_key_b64=args.public_key)
    print(f"valid={st.valid} tier={st.tier} max_routers={st.max_routers} customer={st.customer!r} updates_until={st.updates_until!r} reason={st.reason}")
    return 0 if st.valid else 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="wrtdesk", description=f"WrtDesk CLI v{__version__}")
    p.add_argument("--config", default=None)
    p.add_argument("--env", default=None)
    p.add_argument("--messages", default=None)
    p.add_argument("--data-dir", default=None)

    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run", help="Запустить Telegram-бота").set_defaults(func=cmd_run)
    sub.add_parser("doctor", help="Самопроверка конфигурации и подключений").set_defaults(func=cmd_doctor)
    sub.add_parser("healthcheck", help="Docker healthcheck по heartbeat").set_defaults(func=cmd_healthcheck)

    p_init = sub.add_parser("init", help="Создать стартовые конфиги")
    p_init.add_argument("--dir", default=".")
    p_init.set_defaults(func=cmd_init)

    sub.add_parser("keygen", help="Сгенерировать пару ключей Ed25519").set_defaults(func=cmd_keygen)

    p_iss = sub.add_parser("issue-license", help="Выпустить офлайн-ключ лицензии")
    p_iss.add_argument("--private-key", required=True)
    p_iss.add_argument("--tier", required=True, choices=["demo", "starter", "pro", "fleet"])
    p_iss.add_argument("--customer", required=True)
    p_iss.add_argument("--bot-id", type=int, default=0)
    p_iss.add_argument("--max-routers", type=int, default=None)
    p_iss.add_argument("--updates-until", default="")
    p_iss.set_defaults(func=cmd_issue_license)

    p_ver = sub.add_parser("verify-license", help="Проверить ключ лицензии")
    p_ver.add_argument("--license-key", required=True)
    p_ver.add_argument("--public-key", required=True)
    p_ver.add_argument("--bot-id", type=int, default=0)
    p_ver.set_defaults(func=cmd_verify_license)

    args = p.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
