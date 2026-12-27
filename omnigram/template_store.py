"""Named message templates on disk (templates.json next to accounts.json).

A template is a name -> text pair; the text uses omnigram.templates syntax. Both the mailing
dialogs and the listener's first-DM link read from here.
"""
from __future__ import annotations

import json
from pathlib import Path

from omnigram.settings import read_text, write_private


class TemplateStore:
    def __init__(self, path: Path):
        self.path = path

    def load(self) -> dict[str, str]:
        """{name: text}, sorted by name; a corrupt file loads as empty. One that can't be opened raises: as empty,
        the next upsert would replace every template with just the new one."""
        if not self.path.exists():
            return {}
        try:
            data = json.loads(read_text(self.path))
        except ValueError:
            return {}
        return {str(k): str(v) for k, v in sorted(data.items())} if isinstance(data, dict) else {}

    def save(self, templates: dict[str, str]):
        write_private(self.path, json.dumps(dict(sorted(templates.items())), ensure_ascii=False, indent=2))

    def upsert(self, name: str, text: str):
        templates = self.load()
        templates[name] = text
        self.save(templates)

    def remove(self, name: str):
        templates = self.load()
        if name in templates:
            del templates[name]
            self.save(templates)
