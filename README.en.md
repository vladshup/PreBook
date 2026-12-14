# PreBook

[![release](https://img.shields.io/badge/release-v0.1.1-green)](https://github.com/vladshup/PreBook/releases/tag/v0.1.1)

[Русский](README.md) · **English**

Text preprocessing for multi-voice narration: input `.txt`, `.fb2`, `.fb2.zip`; output `.txt` with markup. Two output formats: **Fish Audio Drama 3** (`<|speaker:N|>`) and **Tiny-Vanya** (`♂` / `♀`). Narration itself runs separately — the tool only prepares the text for it.

## What it does

1. **Normalization** (no LLM): joins hyphenated line breaks, NFKC, whitespace/ellipsis cleanup, line-break handling.
2. **Intonation**: tags like `[очень тихо, шепотом]`, compatible with Drama 3 point tags (`[sighs]`, `[laughs]`, etc.).
3. **Character voices**: `<|speaker:0|>` … `<|speaker:15|>` (Drama 3) or `♂` = M1 / `♀` = F1 (Tiny-Vanya). Names are bound to voices and carried across chunks. In Tiny-Vanya mode `[ ... ]` tags are dropped because the model does not understand them.

The text is never rewritten: before inserting tags the tool checks that the non-whitespace characters match the source. If they differ, the chunk is left untagged.

## Running the LLM

Recommended model: **Gemma 4 26B-A4B-it** (MoE, about 4B active parameters per token). Compared with the old dense `gemma-4-31B` it is much faster at the same instruction-following quality.

### Engines

- **Basalt** — recommended for Gemma 4: official `gemma4` support, NVFP4 packs, OpenAI- and Anthropic-compatible APIs, built-in drafter. Do not use the outdated fork pack `Bottega-Alu/Gemma-4-26B-A4B-it-Basalt`: it has been marked superseded since 2026-11-30.
- **Strata** — the parent engine (Basalt is a fork of it); also supports NVFP4 on Blackwell (sm_120) and the OpenAI API. Gemma 4 support depends on the version: the documented Strata model list does not include it, so use Basalt for Gemma 4.
- **llama.cpp server** — the simplest option with GGUF; suitable for Q6/Q8 quantizations.

### Option 1: Basalt + NVFP4 (fastest on 16 GB)

    hf download jesdga/Gemma-4-Basalt Gemma-4-26B-A4B-it-NVFP4-F8.basalt --local-dir models

`basalt_config.json`:

    {
      "version": 2,
      "server": { "host": "127.0.0.1", "port": 8080 },
      "models": [
        {
          "alias": "gemma4",
          "model": "models/Gemma-4-26B-A4B-it-NVFP4-F8.basalt",
          "kv": "fp8",
          "max-context": 8192
        }
      ]
    }

    .\bin\basalt.exe serve --config basalt_config.json

The 18.4 GB pack uses NVFP4 experts and FP8 attention/MLP; experts that do not fit in VRAM are streamed from system RAM. `kv: fp8` is required — the engine rejects `int8`.

Measured on an RTX 5060 Ti 16 GB: prefill ≈ 1600 tok/s, generation ≈ 160 tok/s.

### Option 2: llama.cpp + GGUF Q6_K / Q8_0 (higher accuracy)

    huggingface-cli download unsloth/gemma-4-26B-A4B-it-GGUF gemma-4-26B-A4B-it-Q8_0.gguf --local-dir models
    llama-server -m models/gemma-4-26B-A4B-it-Q8_0.gguf --alias gemma4 --port 8080 -c 16384 -ngl 99

Q6_K ≈ 23 GB and Q8_0 ≈ 27 GB do not fit into 16 GB of VRAM, so some layers are offloaded to the CPU. This is slower than the NVFP4 pack but closer to BF16 in quality. For comparison, Basalt reports KLD 0.0293 for NVFP4-F8 versus 0.0146 for GGUF Q4_K_M.

Important: `-c` (or `--max-context`) should be at least 8192, preferably 16384. At 4096 the reply to a 10k-character chunk is cut off with `finish_reason: length`; the tool splits such chunks automatically, but that is noticeably slower. The tool also sends `reasoning_effort: none` so that model reasoning does not leak into the JSON.

## Usage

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