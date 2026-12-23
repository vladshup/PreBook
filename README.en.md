# PreBook

[![release](https://img.shields.io/badge/release-v0.2.0-green)](https://github.com/vladshup/PreBook/releases/tag/v0.2.0)

[Русский](README.md) · **English**

Text preprocessing for multi-voice narration: input `.txt`, `.fb2`, `.fb2.zip`; output `.txt` with markup. Two output formats: **Fish Audio Drama 3** (`<|speaker:N|>`) and **Tiny-Vanya** (`♂` / `♀`). Narration itself runs separately — the tool only prepares the text for it.

## What it does

1. **Normalization** (code + LLM): deterministic cleanup (hyphenated line breaks, NFKC, whitespace/ellipsis) plus a step-by-step LLM pipeline inspired by LLMnorm-GUI: `все/всё`, numbers to words, Latin transliteration, ALL-CAPS fixing, phonetic abbreviation reading. The `все/всё` step replaces only the target word, leaving the rest of the text byte-for-byte; other steps run only on sentences matching a regex. The stress mark `+` is always removed: Drama 3 does not understand it, and `♂/♀` markup is used for Drama 3 too. Basic normalization and `ё`-restoration are controlled by “Normalization”; LLM steps by “LLM normalization”. After basic normalization, `norm_dict.txt` next to the exe/project is applied (`key=value` case-insensitive, `key==value` exact, `$key=value` strict), then RUaccent `process_yo` restores `ё` without adding stress marks; LLM steps follow, starting with `все/всё`.
2. **Intonation**: tags like `[очень тихо, шепотом]`, compatible with Drama 3 point tags (`[sighs]`, `[laughs]`, etc.).
3. **Character voices**: `<|speaker:0|>` … `<|speaker:15|>` (Drama 3) or `♂` = M1 / `♀` = F1 (Tiny-Vanya). Names are bound to voices and carried across chunks. In Tiny-Vanya mode `[ ... ]` tags are dropped because the model does not understand them; author attributions inside a line (e.g. `– сказала Ульяна`) are split into a separate `♂` (M1) segment.

On first use RUaccent downloads its models to the Hugging Face cache. If they are unavailable, `ё`-restoration is skipped with a log message and the remaining processing continues.

The text is never rewritten: before inserting tags the tool checks that the non-whitespace characters match the source. If they differ, the chunk is left untagged.

## Running the LLM

Recommended model: **Muse Glimmer 1.5 30B** (Basalt STQ 3.00bpw pack, ≈14.9 GB, alias `museglimmer`). On an RTX 5060 Ti 16 GB: ≈1600 tok/s prefill, ≈160 tok/s generation. On the `testbooks/` samples it preserved the text verbatim in every chunk and assigned voices consistently; intonation marks are moderate — the prompt is tuned for this model.

Alternative: **Gemma 4 26B-A4B-it** (MoE, ≈4B active parameters): richer intonation marks, but on a 10k-character chunk it made a one-word typo that made the strict check drop all tags for that chunk. If you use Gemma, set `chunk_chars` to 2000–3000.

### Engines

- **Basalt** — recommended: OpenAI- and Anthropic-compatible API, NVFP4/STQ packs, built-in drafter. Do not use the outdated fork pack `Bottega-Alu/Gemma-4-26B-A4B-it-Basalt` (superseded since 2026-11-30).
- **Strata** — the parent engine (Basalt is a fork of it), also supports NVFP4 on Blackwell (sm_120). Gemma 4 support depends on the version — use Basalt for Gemma 4.
- **llama.cpp server** — fallback option with GGUF (Q6_K/Q8_0 for Gemma 4 26B).

### Option 1: Basalt + Muse Glimmer 1.5 (recommended)

    hf download florian862-art/Muse-Glimmer-1.5-30B-STQ-Basalt Muse-Glimmer-1.5-30B-STQ-3.00bpw-Attn3.50.basalt --local-dir models

`basalt_config.json`:

    {
      "version": 2,
      "server": { "host": "127.0.0.1", "port": 8080 },
      "models": [
        {
          "alias": "museglimmer",
          "model": "models/Muse-Glimmer-1.5-30B-STQ-3.00bpw-Attn3.50.basalt",
          "gpu": "0", "kv": "int8", "max-context": 131072, "max-running": 1, "vision": "dynamic"
        }
      ]
    }

    .\bin\basalt.exe serve --config basalt_config.json

Your Basalt build must include the `museglimmer` architecture. Check `http://127.0.0.1:8080/health` → `"loaded": true`, then set “Model (alias)” to `museglimmer` in the GUI.

### Option 2: Gemma 4 26B-A4B (alternative)

    hf download jesdga/Gemma-4-Basalt Gemma-4-26B-A4B-it-NVFP4-F8.basalt --local-dir models
    .\bin\basalt.exe serve --config Gemma-4-26B-A4B-it-NVFP4-F8.json   # alias gemma4, kv fp8

Or GGUF via llama.cpp:

    huggingface-cli download unsloth/gemma-4-26B-A4B-it-GGUF gemma-4-26B-A4B-it-Q8_0.gguf --local-dir models
    llama-server -m models/gemma-4-26B-A4B-it-Q8_0.gguf --alias gemma4 --port 8080 -c 16384 -ngl 99

Q6_K ≈ 23 GB and Q8_0 ≈ 27 GB do not fit into 16 GB of VRAM, so some layers are offloaded to the CPU: slower than the NVFP4 pack, but closer to BF16 in quality (KLD 0.0146 for GGUF Q4_K_M versus 0.0293 for NVFP4-F8).

Important: context should be at least 8192, preferably 16384+. At 4096 the reply to a 10k-character chunk is cut off with `finish_reason: length`; the tool splits such chunks automatically, but that is noticeably slower. The tool also sends `reasoning_effort: none` so model reasoning does not leak into the JSON## Usage

HTML GUI (recommended):

    python web_gui.py        # opens http://127.0.0.1:8767

Or the ready-made exe (after `build.bat`): `dist\PreBook.exe` — it unpacks the GUI internally, nothing to install. The interface has an RU/EN switch in the top right; Russian is the default.

Old tkinter GUI: `python gui.py`. CLI (batch folder processing): `python prebook.py input output`.

Settings (address, model, format, flags, chunk size) are saved in `settings.json`; the CLI and both GUIs read the same file.

## Example output

    <|speaker:0|> [очень тихо, шепотом] — Ты здесь?
    <|speaker:1|> Да, я тут. [вздыхает]

For Tiny-Vanya (profile `tinyvanya`):

    ♂ — Ты здесь?
    ♀ Да, я тут.

## Building the exe

    build.bat

This produces `dist\PreBook.exe` (one-file, windowed build). The LLM server (Basalt, Strata or llama.cpp) and the model are not included — start them separately.

## Tests

    python -m unittest -v test_prebook.py

Limitation: the hyphenation heuristic does not know every compound word — check `_PREFIXES` in `prebook.py` if you see a glued "из-за".
## Credits

The LLM normalization pipeline (`все/всё`, numbers, ALL-CAPS, abbreviations, surgical `patch`) is inspired by **[LLMnorm-GUI](https://4pda.to/forum/index.php?showtopic=1110815)**. Thanks to its author — [azimutspb](https://4pda.to/forum/index.php?showuser=143832).

The `ё` restoration uses [RUaccent](https://github.com/Den4ikAI/ruaccent), inspired by [RUaccent-GUI](https://4pda.to/forum/index.php?showtopic=1110815&st=4960#entry145272491).
