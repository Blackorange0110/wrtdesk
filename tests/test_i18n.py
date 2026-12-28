"""i18n guard tests: every tr("...") key has an English translation and no
user-visible Russian literal is left outside tr() in Python sources."""
from __future__ import annotations

import ast
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from wrtdesk import i18n  # noqa: E402

CYR = re.compile(r"[А-Яа-яЁё]")
PKG = ROOT / "wrtdesk"
# Constants allowed to stay Russian: the RU default-messages table and huge
# embedded HTML/JS templates (they carry their own JS dictionaries).
ALLOWED_ASSIGN_NAMES = {"DEFAULT_MESSAGES"}
MAX_TEMPLATE_LEN = 1500
TR_FUNCS = {"tr", "tr_lang"}


def _py_files() -> list[Path]:
    return [p for p in PKG.rglob("*.py") if "__pycache__" not in p.parts and p.name != "i18n.py"]


def _tr_key(call: ast.Call) -> ast.AST | None:
    fn = call.func
    name = fn.id if isinstance(fn, ast.Name) else fn.attr if isinstance(fn, ast.Attribute) else ""
    if name not in TR_FUNCS or not call.args:
        return None
    return call.args[1] if name == "tr_lang" and len(call.args) > 1 else call.args[0]


def _scan(path: Path) -> tuple[set[str], list[str], list[str]]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    keys: set[str] = set()
    bad_keys: list[str] = []
    allowed: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = getattr(node, "body", [])
            if body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant):
                allowed.add(id(body[0].value))
        if isinstance(node, ast.Call):
            k = _tr_key(node)
            if k is not None:
                if isinstance(k, ast.Constant) and isinstance(k.value, str):
                    keys.add(k.value)
                    allowed.add(id(k))
                else:
                    bad_keys.append(f"{path.name}:{node.lineno} tr() key must be a plain string literal")
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(isinstance(t, ast.Name) and t.id in ALLOWED_ASSIGN_NAMES for t in targets):
                for sub in ast.walk(node):
                    allowed.add(id(sub))
    stray: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in allowed:
            if CYR.search(node.value) and len(node.value) <= MAX_TEMPLATE_LEN:
                stray.append(f"{path.relative_to(ROOT)}:{getattr(node, 'lineno', '?')}: {node.value[:60]!r}")
    return keys, bad_keys, stray


class I18nTests(unittest.TestCase):
    def setUp(self) -> None:
        i18n._catalogs.clear()

    def tearDown(self) -> None:
        i18n.set_language("ru")

    def test_tr_switches_language_and_formats(self) -> None:
        i18n._catalogs["en"] = {"Роутер {rid} оффлайн": "Router {rid} is offline"}
        i18n._lang = "en"
        self.assertEqual(i18n.tr("Роутер {rid} оффлайн", rid="r1"), "Router r1 is offline")
        self.assertEqual(i18n.tr("Нет перевода"), "Нет перевода")
        i18n._lang = "ru"
        self.assertEqual(i18n.tr("Роутер {rid} оффлайн", rid="r1"), "Роутер r1 оффлайн")
        self.assertEqual(i18n.normalize_lang("en-US"), "en")
        self.assertEqual(i18n.normalize_lang("de"), "ru")

    def test_all_tr_keys_translated_and_no_stray_russian(self) -> None:
        en = i18n.load_catalog("en")
        missing: list[str] = []
        bad: list[str] = []
        stray: list[str] = []
        for p in _py_files():
            keys, b, s = _scan(p)
            bad += b
            stray += s
            missing += [f"{p.name}: {k[:70]!r}" for k in sorted(keys) if k not in en or not en[k].strip()]
        self.assertEqual(bad, [], "\n".join(bad))
        self.assertEqual(missing, [], "Missing EN translations:\n" + "\n".join(missing))
        self.assertEqual(stray, [], "Russian literals outside tr():\n" + "\n".join(stray))

    def test_en_translations_keep_placeholders(self) -> None:
        ph = re.compile(r"\{[a-zA-Z_][a-zA-Z0-9_]*\}")
        errors = [
            f"{k[:50]!r}" for k, v in i18n.load_catalog("en").items()
            if sorted(ph.findall(k)) != sorted(ph.findall(v))
        ]
        self.assertEqual(errors, [], "Placeholder mismatch:\n" + "\n".join(errors))


if __name__ == "__main__":
    unittest.main()
