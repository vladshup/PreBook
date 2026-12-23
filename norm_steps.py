"""LLM-нормализация по шагам: редактируются только слова под pattern, остальной текст не трогается.

Идея и шаги взяты из LLMnorm-GUI (normalization_pipeline.yaml / vse_pipeline.yaml).
"""
from __future__ import annotations

import json
import re

NORM_SYSTEM = (
    "Ты строгий редактор текста для озвучки на русском. "
    "Верни ТОЛЬКО компактный JSON-массив строк: [\"строка1\", \"строка2\"], "
    "ровно по одной строке на каждую входную и в том же порядке. "
    "Меняй только слова, указанные в задании; пунктуацию, пробелы и все остальные слова сохраняй дословно."
)

# (имя, pattern, задание, режим: patch — только целевые токены, replace — вся строка)
NORM_STEPS: list[tuple[str, str, str, str]] = [
    (
        "все/всё",
        r"(?i)(?<!\w)вс[её](?!\w)",
        "Определи правильный вариант «все» или «всё» по контексту и поставь знак «+» ПЕРЕД ударной гласной (вс+е или вс+ё). "
        "«вс+е» — множественное число («все люди», «все вещи»); «вс+ё» — средний род единственного числа («всё понял»), "
        "«целиком» или усилительная частица («всё равно»). Примеры: «Они вс+е ушли», «Он вс+ё понял», «Это вс+ё, что есть».",
        "patch",
    ),
    (
        "числа",
        r"(?<!\w)(?:\d[\d\s.,/]*[¼½¾⅓⅔⅕⅖⅗⅘⅙⅚⅛⅜⅝⅞]?|[¼½¾⅓⅔⅕⅖⅗⅘⅙⅚⅛⅜⅝⅞]|\b[IVXLCDM]+\b)(?!\w)",
        "Замени числа (арабские, римские, дроби) на слова на русском, раскрой рядом стоящие сокращения единиц (шт., кг, руб., тыс., млн) "
        "в нужном падеже. Если число присоединено дефисом к слову, замени дефис на пробел. "
        "Примеры: «Глава IV» → «Глава четвёртая», «3 шт.» → «три штуки», «Нимбус-2000» → «Нимбус две тысячи».",
        "replace",
    ),
    (
        "латиница",
        r"[A-Za-z]+",
        "Замени английские слова на фонетическую кириллическую транслитерацию по американскому произношению. "
        "Слова, уже написанные на кириллице, не трогай. Примеры: «Apple» → «Эпл», «YouTube» → «Ютьюб».",
        "replace",
    ),
    (
        "капс",
        r"[А-ЯЁ]{2,}",
        "Слова, полностью написанные заглавными, переведи в нормальный регистр: в начале предложения «Первая буква заглавная», "
        "внутри — полностью строчными. Общепринятые аббревиатуры (МГУ, США, ООН) не трогай. "
        "Примеры: «НИКАКИХ КОНФЛИКТОВ!» → «Никаких конфликтов!», «Это ОЧЕНЬ важно» → «Это очень важно».",
        "replace",
    ),
    (
        "аббревиатуры",
        r"(?<!\w)[А-ЯЁ]{2,7}(?!\w)",
        "Замени аббревиатуры на их фонетическое чтение. Буквенные — через дефис с заглавной каждой буквы "
        "(СССР → Эс-Эс-Эс-Эр, ФСБ → Эф-Эс-Бэ), звуковые — как обычное слово с заглавной первой буквы (ВУЗ → Вуз, МХАТ → Мхат). "
        "Остальные слова не трогай.",
        "replace",
    ),
]

MAX_BATCH = 8


def _clean_index(text: str) -> tuple[str, list[int]]:
    chars, idx = [], []
    for i, ch in enumerate(text):
        if ch != "+":
            chars.append(ch)
            idx.append(i)
    return "".join(chars), idx


def _targets(text: str, pattern: re.Pattern[str]) -> list[tuple[int, int]]:
    clean, idx = _clean_index(text)
    spans = []
    for m in pattern.finditer(clean):
        start, end = idx[m.start()], idx[m.end() - 1] + 1
        while end < len(text) and text[end] == "+":
            end += 1
        while start > 0 and text[start - 1] == "+":
            start -= 1
        spans.append((start, end))
    return spans


def patch_targets(orig: str, reply: str, pattern: re.Pattern[str]) -> str:
    """Переносит в orig только совпавшие с pattern фрагменты из reply."""
    a, b = _targets(orig, pattern), _targets(reply, pattern)
    if not a or len(a) != len(b):
        return orig
    out, last = [], 0
    for (s, e), (rs, re_) in zip(a, b):
        out.append(orig[last:s])
        out.append(reply[rs:re_])
        last = e
    out.append(orig[last:])
    return "".join(out)


def _sentence_spans(text: str) -> list[tuple[int, int, bool]]:
    spans, last = [], 0
    for m in re.finditer(r"[^.!?…\n]+[.!?…]*|\n+|[.!?…]+", text):
        if m.start() > last:
            spans.append((last, m.start(), False))
        spans.append((m.start(), m.end(), not m.group(0).startswith("\n")))
        last = m.end()
    if last < len(text):
        spans.append((last, len(text), False))
    return spans


def normalize_llm(text: str, cfg, log, cancel, call_llm) -> str:
    for name, pattern_str, task, mode in NORM_STEPS:
        if cancel is not None and cancel.is_set():
            return text
        pattern = re.compile(pattern_str)
        spans = _sentence_spans(text)
        targets = [i for i, (s, e, is_sent) in enumerate(spans)
                   if is_sent and pattern.search(text[s:e].replace("+", ""))]
        if not targets:
            continue
        log(f"  нормализация: {name} ({len(targets)} фрагм.)")
        batch_size, pos = MAX_BATCH, 0
        failed = float("inf")
        while pos < len(targets):
            if cancel is not None and cancel.is_set():
                return text
            size = min(batch_size, len(targets) - pos)
            indices = targets[pos : pos + size]
            lines = [text[spans[i][0] : spans[i][1]] for i in indices]
            prompt = (f"{task}\n\nСтроки (JSON-массив):\n{json.dumps(lines, ensure_ascii=False)}\n"
                      "Верни JSON-массив тех же строк в том же порядке, изменив только целевые слова.")
            segs, _ = call_llm(prompt, cfg, log, NORM_SYSTEM)
            if segs and len(segs) == size and all(isinstance(x, str) for x in segs):
                for i, orig, reply in zip(indices, lines, segs):
                    if mode == "replace":
                        reply = re.sub(r"([.!?…,;:])(?=[^\s.!?…,;:])", r"\1 ", reply.strip())
                        patched = (reply if reply and len(reply) <= 3 * len(orig) + 20
                                   and '```' not in reply else orig)
                    else:
                        patched = patch_targets(orig, reply, pattern)
                    s, e, _ = spans[i]
                    text = text[:s] + patched + text[e:]
                    # сдвиг.offsets следующих span на разницу длин
                    delta = len(patched) - (e - s)
                    if delta:
                        spans = [(a, b, t) if b <= s else (a + delta, b + delta, t)
                                 for a, b, t in spans]
                pos += size
                if batch_size < MAX_BATCH:
                    batch_size = min(MAX_BATCH, batch_size + 2, failed - 1)
            elif batch_size > 1:
                failed = batch_size
                batch_size = (batch_size + 1) // 2
            else:
                log("  нормализация: шаг пропущен для проблемной строки")
                pos += 1
    # Drama 3 не понимает '+'-ударение, а ♂/♀-разметка для него основная — убираем всегда
    return text.replace("+", "")