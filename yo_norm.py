"""Восстановление буквы «ё» без расстановки ударений."""
from __future__ import annotations

_ACCENTIZER = None


def _load():
    global _ACCENTIZER
    if _ACCENTIZER is None:
        from ruaccent import RUAccent

        accentizer = RUAccent()
        # tiny_mode исключает predictor ударений; process_yo не ставит '+'
        accentizer.load(omograph_model_size="tiny", use_dictionary=False, tiny_mode=True)
        _ACCENTIZER = accentizer
    return _ACCENTIZER


def restore_yo(text: str, log=print) -> str:
    """Применяет только RUaccent.process_yo; при ошибке сохраняет исходный текст."""
    log("  ё-фикация (RUaccent)")
    try:
        return _load().process_yo(text)
    except Exception as exc:
        log(f"  ё-фикация пропущена: {exc}")
        return text
