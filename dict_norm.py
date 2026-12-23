"""Простой словарь замен (формат LLMnorm-GUI: ключ=значение, ключ==значение точный)."""
from __future__ import annotations

import re
from pathlib import Path


def apply_dict(text: str, path: Path) -> str:
    if not path.is_file():
        return text
    rules = []
    for raw in path.read_text("utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        strict = line.startswith("$")
        if strict:
            line = line[1:].strip()
        sep = "==" if "==" in line else "="
        if sep not in line:
            continue
        key, value = line.split(sep, 1)
        key, value = key.strip(), value.strip()
        if not key:
            continue
        flags = 0 if strict or sep == "==" else re.IGNORECASE
        pattern = re.compile(r"(?<![\w+])" + re.escape(key) + r"(?![\w+])", flags)
        rules.append((len(key), pattern, value))
    for _, pattern, value in sorted(rules, key=lambda r: -r[0]):
        text = pattern.sub(lambda m: value, text)
    return text