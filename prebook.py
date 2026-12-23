"""Предобработка текстов (.txt, .fb2, .fb2.zip) для Fish Audio Drama 3."""

from __future__ import annotations

import json
import re
import sys
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path

from dict_norm import apply_dict
from norm_steps import normalize_llm
from yo_norm import restore_yo

BASE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
VERSION = "0.2.1"

SYSTEM_PROMPT = """Ты редактор текста для многоголосой озвучки моделью Fish Audio Drama 3.
Расставляй теги, НЕ изменяя содержимое текста.

Теги:
1. <|speaker:N|> — номер голоса персонажа, N от 0 до 15. Ставь в начале каждой реплики при смене говорящего.
2. [короткая ремарка] — интонация, эмоция или звук: [очень тихо, шепотом], [с гневом], [грустно], [смеётся], [вздыхает]. Ставь короткую ремарку (1–4 слова) на выразительные реплики, где эмоция, громкость, жест или авторское пояснение явно задают тон; ориентир — примерно одна ремарка на 2–3 реплики. Максимум одна на реплику, ремарка не заменяет слова текста. Уже имеющиеся ремарки в квадратных скобках сохраняй.

Запрещено переписывать, сокращать, исправлять, добавлять или удалять слова исходного текста. Сохраняй пунктуацию и абзацы.

Повествование и авторские пояснения относи к голосу 0, не создавай новый номер только для них. Фразу вида «— Привет! — сказал Иван.» не разрывай на отдельные реплики.

Ответь только компактным JSON-массивом без пояснений:
[{"speaker": 0, "name": "Иван", "mark": "", "text": "..."}]
Поле text — дословный фрагмент входного текста. Конкатенация всех text должна совпадать с входным текстом."""

USER_PROMPT = """Известные голоса (имя -> номер): {known}

Разбей текст на реплики и верни JSON по правилам выше. Для известных персонажей используй их номер, для новых — следующий свободный.

ТЕКСТ:
<<<
{text}
>>>"""

TINY_SYSTEM_PROMPT = """Ты редактор аудиокниги для tiny-vanya: два голоса, M1 (мужской) и F1 (женский).
Разбей текст на реплики и для каждой укажи голос. Не переписывай, не сокращай и не исправляй текст:
поле text дословно повторяет входной текст, а конкатенация всех text равна входному тексту.
Сохраняй пунктуацию и порядок абзацев.

Повествование и авторские пояснения помечай ♂ (M1). Если внутри женской реплики есть авторское пояснение или указание на говорящего («— сказала Ульяна», «произнесла она», «глядя ему в глаза»), обязательно выдели его в ОТДЕЛЬНЫЙ фрагмент с голосом M1. Саму реплику без пояснений на части не разрывай.

Ответь только компактным JSON-массивом без пояснений:
[{"voice":"M1|F1","name":"Имя или пусто","text":"дословный фрагмент","mark":""}]
Поле mark — короткая ремарка или пусто; в текст её не включай."""

TINY_USER_PROMPT = """Известные персонажи (имя -> голос): {known}

Разбей текст на фрагменты по репликам. Для известных имён сохрани тот же голос.
ТЕКСТ:
<<<
{text}
>>>"""

SUPPORTED = {".txt", ".fb2", ".zip"}


@dataclass
class Config:
    profile: str = "drama3"  # drama3: <|speaker:N|>, tinyvanya: ♂/♀
    endpoint: str = "http://127.0.0.1:8080/v1/chat/completions"
    model: str = "gemma4"
    do_normalize: bool = True
    do_yo: bool = True
    do_llm_norm: bool = True
    do_intonation: bool = True
    do_voices: bool = True
    chunk_chars: int = 10000
    temperature: float = 0.2
    timeout: int = 600

    @classmethod
    def load(cls, path: Path) -> "Config":
        if not path.exists():
            return cls()
        try:
            data = json.loads(path.read_text("utf-8"))
        except (OSError, json.JSONDecodeError):
            return cls()
        fields = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        cfg = cls(**fields)
        if cfg.profile not in ("drama3", "tinyvanya"):
            cfg.profile = "drama3"
        return cfg

    def save(self, path: Path) -> None:
        path.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), "utf-8")


def _decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp1251", "utf-8", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def read_fb2(raw: bytes) -> str:
    root = ET.fromstring(raw)
    body = next((el for el in root.iter() if _local(el.tag) == "body"), None)
    if body is None:
        raise ValueError("в FB2 нет <body>")
    note_ps = {
        p
        for note in body.iter()
        if _local(note.tag) == "note"
        for p in note.iter()
        if _local(p.tag) == "p"
    }
    lines = []
    for el in body.iter():
        name = _local(el.tag)
        if name == "empty-line":
            lines.append("")
        elif name == "p" and el not in note_ps:
            text = "".join(el.itertext()).strip()
            if text:
                lines.append(text)
    return "\n\n".join(lines)


def read_input(path: Path) -> list[tuple[str, str]]:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".txt":
        return [(path.stem, _decode(path.read_bytes()))]
    if suffix == ".fb2":
        return [(path.stem, read_fb2(path.read_bytes()))]
    if suffix == ".zip":
        found = []
        with zipfile.ZipFile(path) as archive:
            for info in archive.infolist():
                name = info.filename.lower()
                if info.is_dir() or not name.endswith((".fb2", ".txt")):
                    continue
                raw = archive.read(info)
                text = read_fb2(raw) if name.endswith(".fb2") else _decode(raw)
                found.append((Path(info.filename).stem, text))
        if not found:
            raise ValueError("в архиве нет .fb2 или .txt")
        return found
    raise ValueError(f"неподдерживаемый формат: {suffix}")


_PREFIXES = frozenset("из до на за под над при про без от об во по".split())


def _join_hyphen(match: re.Match[str]) -> str:
    left, right = match.group(1), match.group(2)
    if left.lower() in _PREFIXES:  # из-за, по-русски и т.п. не склеиваем
        return match.group(0)
    return left + right


def _join_line(match: re.Match[str]) -> str:
    left, right = match.group(1), match.group(2)
    if right.startswith(("—", "-", "«")):
        return left + "\n\n" + right
    if left[-1] == "-":
        return left + right
    if left[-1].islower() or left[-1] in ",;:—–":
        return left + " " + right
    return left + "\n\n" + right


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).replace("\ufeff", "")
    text = re.sub(r"([^\W\d_]{2,})-[ \t]*\n[ \t]*([^\W\d_]{2,})", _join_hyphen, text)
    text = re.sub(r"\.\.\.", "…", text)
    text = re.sub(r"([^\n])\n([^\n])", _join_line, text)
    text = re.sub(r"[^\S\n]+", " ", text)
    text = "\n".join(line.strip() for line in text.split("\n"))
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip() + "\n"


def _units(text: str, max_chars: int):
    for para in re.split(r"\n{2,}", text.strip()):
        if len(para) <= max_chars:
            yield para
            continue
        buf = ""
        for sent in re.split(r"(?<=[.!?…])\s+", para):
            while len(sent) > max_chars:
                yield sent[:max_chars]
                sent = sent[max_chars:]
            if buf and len(buf) + 1 + len(sent) > max_chars:
                yield buf
                buf = ""
            buf = (buf + " " + sent).strip()
        if buf:
            yield buf


def chunk_text(text: str, max_chars: int) -> list[str]:
    chunks, cur = [], ""
    for unit in _units(text, max_chars):
        if cur and len(cur) + 2 + len(unit) > max_chars:
            chunks.append(cur + "\n\n")
            cur = unit
        else:
            cur = cur + "\n\n" + unit if cur else unit
    if cur:
        chunks.append(cur + "\n\n")
    return chunks


def _extract_json(content: str) -> list | None:
    content = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", content.strip()).strip()
    try:
        obj = json.loads(content)
    except json.JSONDecodeError:
        start, end = content.find("["), content.rfind("]")
        if start < 0 or end <= start:
            return None
        try:
            obj = json.loads(content[start : end + 1])
        except json.JSONDecodeError:
            return None
    return obj if isinstance(obj, list) else None


_CTX_CACHE: dict[str, int] = {}


def _context_size(cfg: Config) -> int | None:
    if cfg.endpoint in _CTX_CACHE:
        return _CTX_CACHE[cfg.endpoint]
    try:
        url = cfg.endpoint.rsplit("/v1/", 1)[0] + "/v1/models"
        with urllib.request.urlopen(url, timeout=5) as response:
            data = json.load(response)
        ctx = int(data["data"][0]["meta"]["n_ctx"])
    except Exception:
        return None
    _CTX_CACHE[cfg.endpoint] = ctx
    return ctx


def _call_llm(prompt: str, cfg: Config, log,
              system_prompt: str = SYSTEM_PROMPT) -> tuple[list | None, bool]:
    body = {
        "model": cfg.model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ],
        "temperature": cfg.temperature,
        "reasoning_effort": "none",
    }
    ctx = _context_size(cfg)
    if ctx:  # русский у Gemma ~0.8 токена/символ — считаем по верхней границе
        body["max_tokens"] = max(256, min(8192, ctx - len(prompt) - len(system_prompt) - 64))
    payload = json.dumps(body).encode("utf-8")
    for attempt in range(2):
        try:
            request = urllib.request.Request(
                cfg.endpoint, data=payload, headers={"Content-Type": "application/json"}
            )
            with urllib.request.urlopen(request, timeout=cfg.timeout) as response:
                data = json.load(response)
            choice = data["choices"][0]
            truncated = choice.get("finish_reason") == "length"
            parsed = _extract_json(choice["message"]["content"])
            if parsed is not None:
                return parsed, False
            if truncated:
                return None, True
            log("  LLM вернул не JSON, повторяю")
        except Exception as exc:  # сеть, сервер, таймаут
            log(f"  ошибка LLM (попытка {attempt + 1}): {exc}")
    return None, False


def _ws_index(text: str) -> tuple[str, list[int]]:
    chars, idx = [], []
    for i, ch in enumerate(text):
        if not ch.isspace():
            chars.append(ch)
            idx.append(i)
    return "".join(chars), idx


def _tag_for(seg: dict, cfg: Config, registry: dict) -> str:
    name = str(seg.get("name") or "").strip()
    if cfg.profile == "tinyvanya":
        voice = str(seg.get("voice") or "").strip().upper()
        if name in registry:  # закрепляем первое назначение, как в drama3
            voice = registry[name]
        elif voice in ("M1", "F1") and name:
            registry[name] = voice
        if cfg.do_voices and voice in ("M1", "F1"):
            return "♂" if voice == "M1" else "♀"
        return ""
    sid = seg.get("speaker")
    tag = ""
    if (
        cfg.do_voices
        and isinstance(sid, int)
        and not isinstance(sid, bool)
        and 0 <= sid <= 15
    ):
        if name:
            if name in registry:
                sid = registry[name]
            elif sid in registry.values():
                sid = next(i for i in range(16) if i not in registry.values())
                registry[name] = sid
            else:
                registry[name] = sid
        tag = f"<|speaker:{sid}|>"
    mark = str(seg.get("mark") or "").strip().strip("[]").strip()
    if cfg.do_intonation and mark:
        tag += (" " if tag else "") + f"[{mark}]"
    return tag


def _apply_segments(original: str, segments: list, cfg: Config, registry: dict[str, int]) -> str | None:
    norm_orig, idx = _ws_index(original)
    out, cursor, norm_cursor = [], 0, 0
    for seg in segments:
        if not isinstance(seg, dict):
            return None
        frag_norm = re.sub(r"\s+", "", str(seg.get("text") or ""))
        if not frag_norm:
            continue
        k = norm_orig.find(frag_norm, norm_cursor)
        if k < 0:  # модель изменила текст — не доверяем всему фрагменту
            return None
        start, end = idx[k], idx[k + len(frag_norm) - 1] + 1
        prefix, frag = original[cursor:start], original[start:end]
        tag = _tag_for(seg, cfg, registry)
        if tag:
            # модель иногда роняет тире реплики — не ставим метку после тире
            line = prefix.rsplit("\n", 1)[-1]
            dash = re.search(r"([—–-]+)[ \t]*$", line)
            if dash and not frag.lstrip().startswith(("—", "–", "-")):
                cut = len(prefix) - len(line) + dash.start(1)
                prefix = prefix[:cut] + prefix[cut + len(dash.group(1)) :]
                frag = dash.group(1) + " " + frag.lstrip()
            if "\n" in prefix:
                trimmed = prefix.rstrip(" \t")
                head = trimmed.rstrip("\n")
                sep = "\n\n" if len(trimmed) - len(head) >= 2 else (" " if head else "")
            else:  # смена голоса внутри строки — начинаем новую реплику с абзаца
                head = prefix.rstrip(" \t")
                sep = "\n\n" if prefix and out else ""
            out.extend((head, sep, tag + " ", frag.lstrip()))
        else:
            out.extend((prefix, frag))
        cursor, norm_cursor = end, k + len(frag_norm)
    out.append(original[cursor:])
    return "".join(out)


def _tag_chunk(chunk: str, cfg: Config, log, cancel, registry: dict[str, int], depth: int = 0) -> str:
    if cancel is not None and cancel.is_set():
        return chunk
    known = "; ".join(
        f"{name} -> {sid}" for name, sid in sorted(registry.items(), key=lambda x: str(x[1]))
    ) or "нет"
    system_prompt = TINY_SYSTEM_PROMPT if cfg.profile == "tinyvanya" else SYSTEM_PROMPT
    user_prompt = TINY_USER_PROMPT if cfg.profile == "tinyvanya" else USER_PROMPT
    segments, truncated = _call_llm(
        user_prompt.format(known=known, text=chunk), cfg, log, system_prompt)
    result = _apply_segments(chunk, segments, cfg, registry) if segments else None
    if result is None and depth < 4 and len(chunk) > 400:
        middle = len(chunk) // 2
        split = chunk.find("\n\n", middle)
        if split < 0 or split > middle + middle // 2:
            split = chunk.rfind("\n\n", middle - middle // 2, middle)
        if split < 0:
            split = middle
        log(f"  дроблю фрагмент ({len(chunk)} симв.)")
        return _tag_chunk(chunk[: split + 2], cfg, log, cancel, registry, depth + 1) + _tag_chunk(
            chunk[split + 2 :], cfg, log, cancel, registry, depth + 1
        )
    if result is None:
        log("  фрагмент оставлен без тегов")
        return chunk
    return result


def tag_text(text: str, cfg: Config, log=print, cancel=None) -> str:
    if not cfg.do_intonation and not cfg.do_voices:
        return text
    registry: dict[str, int] = {}
    parts = []
    for number, chunk in enumerate(chunk_text(text, cfg.chunk_chars), 1):
        if cancel is not None and cancel.is_set():
            return text
        log(f"  LLM: фрагмент {number} ({len(chunk)} симв.)")
        parts.append(_tag_chunk(chunk, cfg, log, cancel, registry))
    result = "".join(parts)
    if cfg.profile == "tinyvanya":
        # ремарки tiny-vanya не понимает — убираем и их, и сноски [1]
        result = re.sub(r"\[[^\]]*\]", "", result)
    return result


def run_batch(in_dir: Path, out_dir: Path, cfg: Config, log=print, cancel=None) -> tuple[int, int]:
    in_dir, out_dir = Path(in_dir), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(
        p for p in in_dir.iterdir()
        if p.is_file() and (p.suffix.lower() in SUPPORTED or p.suffix.lower() == ".zip")
    )
    ok = errors = 0
    for number, path in enumerate(files, 1):
        if cancel is not None and cancel.is_set():
            break
        log(f"[{number}/{len(files)}] {path.name}")
        try:
            for stem, text in read_input(path):
                if cfg.do_normalize:
                    text = normalize(text)
                    text = apply_dict(text, BASE / "norm_dict.txt")
                if cfg.do_yo and not (cancel is not None and cancel.is_set()):
                    text = restore_yo(text, log)
                if cfg.do_llm_norm and not (cancel is not None and cancel.is_set()):
                    text = normalize_llm(text, cfg, log, cancel, _call_llm)
                text = tag_text(text, cfg, log, cancel)
                target = out_dir / f"{stem}.txt"
                target.write_text(text, "utf-8")
                log(f"  -> {target.name}")
                ok += 1
        except Exception as exc:
            log(f"  ОШИБКА: {exc}")
            errors += 1
    log(f"Готово: файлов {ok}, ошибок {errors}")
    return ok, errors


def main() -> None:
    in_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("input")
    out_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("output")
    run_batch(in_dir, out_dir, Config.load(Path(__file__).with_name("settings.json")))


if __name__ == "__main__":
    main()