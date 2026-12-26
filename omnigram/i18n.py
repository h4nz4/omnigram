"""Interface language. `tr("English text", ...)` looks the English up in locale/<code>.json and formats it.

No Qt and no gettext build step: the headless server writes log lines too, and a language is one JSON file. English
is the key, so a missing entry simply shows in English. Never translate what the code compares, saves or sends to
the AI (job kinds, statuses, media labels, prompts); translate it where it is shown.
"""
import json
from pathlib import Path

LOCALE = Path(__file__).parent / "locale"
LANGUAGES = {"en": "English", "ru": "Русский"}  # code -> its own name; every code but "en" has a locale/<code>.json

language = "en"
_catalog: dict[str, str] = {}


def load(code: str) -> dict[str, str]:
    return {} if code == "en" else json.loads((LOCALE / f"{code}.json").read_text("utf-8"))


def use(code: str):
    """Switch the language for text produced from now on (widgets already built keep theirs). Unknown = English."""
    global language, _catalog
    code = code if code in LANGUAGES else "en"
    _catalog, language = load(code), code


def tr(text: str, *args) -> str:
    """`text` in the interface language, its {} fields filled with `args` (a translation may reorder them: {1} {0}).
    Without args the text is returned as is, so literal braces need no escaping."""
    text = _catalog.get(text, text)
    return text.format(*args) if args else text
