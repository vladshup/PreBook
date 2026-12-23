import json
import re
import tempfile
import unittest
import zipfile
from unittest.mock import patch
from pathlib import Path

from prebook import (Config, _apply_segments, _tag_for, chunk_text, normalize,
                     read_fb2, read_input, run_batch)

FB2 = """<?xml version="1.0"?>
<FictionBook xmlns="http://www.fictionbook.org/NS/FictionBook2">
  <description><title-info><book-title>Тест</book-title></title-info></description>
  <body><title><p><strong>Глава</strong></p></title>
    <p>Привет, мир!</p><empty-line/><p>Как дела?</p>
  </body>
</FictionBook>"""


def strip_tags(text: str) -> str:
    return re.sub(r"<\|speaker:\d+\|>|\[[^\]]*\]", "", text)


class PreBookTests(unittest.TestCase):
    def test_fb2_extracts_only_body_text(self):
        text = read_fb2(FB2.encode("utf-8"))
        self.assertIn("Глава", text)
        self.assertIn("Привет, мир!", text)
        self.assertIn("Как дела?", text)
        self.assertNotIn("book-title", text)
        self.assertNotIn("<strong>", text)

    def test_zip_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "book.fb2.zip"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("book.fb2", FB2)
            self.assertEqual(read_input(path)[0][0], "book")

    def test_normalize_joins_hyphen_and_ellipsis(self):
        self.assertEqual(normalize("сло-\nво   ... тест"), "слово … тест\n")
        self.assertEqual(normalize("из-\nза"), "из-за\n")
        self.assertEqual(normalize("Это длинная\nстрока текста."), "Это длинная строка текста.\n")
        self.assertEqual(normalize("— Ты здесь?\n— Да."), "— Ты здесь?\n\n— Да.\n")

    def test_chunking_keeps_paragraphs(self):
        chunks = chunk_text("Абзац один.\n\nАбзац два.\n\nАбзац три.", 25)
        self.assertEqual(len(chunks), 2)
        self.assertEqual("".join(chunks).count("Абзац"), 3)

    def test_tinyvanya_profile_uses_voice_markers(self):
        cfg = Config(profile='tinyvanya')
        registry = {}
        self.assertEqual(_tag_for({'voice': 'M1', 'name': 'Иван'}, cfg, registry), '♂')
        self.assertEqual(_tag_for({'voice': 'F1', 'name': 'Мария'}, cfg, registry), '♀')
        self.assertEqual(_tag_for({'voice': 'F1', 'name': 'Иван'}, cfg, registry), '♂')  # голос закреплён за именем
        out = _apply_segments(
            'Привет.\n\nКак дела?',
            [{'voice': 'M1', 'name': 'Иван', 'text': 'Привет.'},
             {'voice': 'F1', 'name': 'Мария', 'text': 'Как дела?'}],
            cfg, registry)
        self.assertTrue(out.startswith('♂ Привет.'))
        self.assertIn('♀ Как дела?', out)
        self.assertNotIn('speaker', out)

    def test_dropped_dialogue_dash_stays_after_voice_tag(self):
        cfg = Config(profile='tinyvanya')
        out = _apply_segments(
            '— Привет.\n\n— Как дела?',
            [{'voice': 'M1', 'name': '', 'text': 'Привет.'},
             {'voice': 'F1', 'name': '', 'text': 'Как дела?'}],
            cfg, {})
        self.assertTrue(out.startswith('♂ — Привет.'))
        self.assertIn('♀ — Как дела?', out)

    def test_author_attribution_inside_replica_starts_new_male_line(self):
        cfg = Config(profile='tinyvanya')
        out = _apply_segments(
            '— Привет, – сказал Иван.',
            [{'voice': 'F1', 'name': '', 'text': '— Привет,'},
             {'voice': 'M1', 'name': '', 'text': '– сказал Иван.'}],
            cfg, {})
        self.assertEqual(out, '♀ — Привет,\n\n♂ – сказал Иван.')

    def test_segments_preserve_text_and_add_tags(self):
        original = "Привет.\n\nКак дела?"
        segments = [
            {"speaker": 0, "name": "Иван", "mark": "очень тихо, шепотом", "text": "Привет."},
            {"speaker": 1, "name": "Мария", "mark": "", "text": "Как дела?"},
        ]
        out = _apply_segments(original, segments, Config(), {})
        self.assertTrue(out.startswith("<|speaker:0|> [очень тихо, шепотом] Привет."))
        self.assertIn("<|speaker:1|> Как дела?", out)
        self.assertEqual(re.sub(r"\s+", "", strip_tags(out)), re.sub(r"\s+", "", original))


    def test_custom_dict_replaces_whole_words_only(self):
        from dict_norm import apply_dict
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'norm_dict.txt'
            path.write_text('СВО=эс-вэ-о\n$Точное=Замена\n', 'utf-8')
            self.assertEqual(
                apply_dict('Он на СВО погиб, своя книга, Точное и точное.', path),
                'Он на эс-вэ-о погиб, своя книга, Замена и точное.')

    def test_llm_norm_patches_only_target_tokens(self):
        from norm_steps import patch_targets
        pattern = re.compile(r'(?i)(?<!\w)вс[её](?!\w)')
        self.assertEqual(
            patch_targets('Они все ушли. 3 шт.', 'Они вс+е ушли. три штуки.', pattern),
            'Они вс+е ушли. 3 шт.')
        # при расхождении числа целевых слов исходник не трогаем
        self.assertEqual(patch_targets('3 шт.', 'три штуки', re.compile(r'\d')), '3 шт.')

    def test_llm_norm_drops_stress_for_all_profiles(self):
        from norm_steps import normalize_llm
        def fake_llm(prompt, cfg, log, system_prompt):
            items = json.loads(prompt.split('Строки (JSON-массив):\n', 1)[1].splitlines()[0])
            return [items[0].replace(' все ', ' вс+е '), items[1].replace(' все ', ' вс+ё ')], False
        src = 'Они все ушли. Он все понял.\n'
        drama = normalize_llm(src, Config(profile='drama3'), print, None, fake_llm)
        tiny = normalize_llm(src, Config(profile='tinyvanya'), print, None, fake_llm)
        self.assertEqual(drama, 'Они все ушли. Он всё понял.\n')
        self.assertEqual(tiny, 'Они все ушли. Он всё понял.\n')


    def test_yo_uses_process_yo_without_stress(self):
        import yo_norm

        class FakeAccentizer:
            def process_yo(self, text):
                return text.replace("елки", "ёлки")

            def process_all(self, text):
                raise AssertionError("process_all must not be called")

        with patch.object(yo_norm, "_ACCENTIZER", FakeAccentizer()):
            self.assertEqual(yo_norm.restore_yo("Все елки", lambda _: None), "Все ёлки")

    def test_batch_runs_yo_before_llm_normalization(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "input").mkdir()
            (root / "input" / "book.txt").write_text("Все елки зеленые.", "utf-8")
            cfg = Config(do_normalize=True, do_yo=True, do_llm_norm=True,
                         do_voices=False, do_intonation=False)
            events = []

            def yo(text, log):
                events.append("yo")
                return text.replace("елки", "ёлки")

            def llm(text, cfg, log, cancel, call_llm):
                events.append("llm")
                self.assertIn("ёлки", text)
                return text

            with patch("prebook.restore_yo", side_effect=yo), \
                    patch("prebook.normalize_llm", side_effect=llm):
                result = run_batch(root / "input", root / "output", cfg, log=lambda _: None)
            self.assertEqual(result, (1, 0))
            self.assertEqual(events, ["yo", "llm"])
            self.assertEqual((root / "output" / "book.txt").read_text("utf-8"),
                             "Все ёлки зеленые.\n")

    def test_batch_skips_yo_when_disabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "input").mkdir()
            (root / "input" / "book.txt").write_text("Все елки зеленые.", "utf-8")
            cfg = Config(do_normalize=False, do_yo=False, do_llm_norm=False,
                         do_voices=False, do_intonation=False)
            with patch("prebook.restore_yo", side_effect=AssertionError("yo must not run")):
                result = run_batch(root / "input", root / "output", cfg, log=lambda _: None)
            self.assertEqual(result, (1, 0))
            self.assertEqual((root / "output" / "book.txt").read_text("utf-8"),
                             "Все елки зеленые.")

    def test_yo_works_without_basic_normalization(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "input").mkdir()
            (root / "input" / "book.txt").write_text("Все елки", "utf-8")
            cfg = Config(do_normalize=False, do_yo=True, do_llm_norm=False,
                         do_voices=False, do_intonation=False)
            with patch("prebook.restore_yo", side_effect=lambda text, log: text.replace("елки", "ёлки")):
                result = run_batch(root / "input", root / "output", cfg, log=lambda _: None)
            self.assertEqual(result, (1, 0))
            self.assertEqual((root / "output" / "book.txt").read_text("utf-8"), "Все ёлки")


if __name__ == "__main__":
    unittest.main()