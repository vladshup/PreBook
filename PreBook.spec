# -*- mode: python ; coding: utf-8 -*-
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_submodules

sys.setrecursionlimit(10000)

a = Analysis(
    ['web_gui.py'],
    pathex=['.'],
    binaries=[],
    datas=[('static', 'static')] + ([('norm_dict.txt', '.')] if Path('norm_dict.txt').exists() else []),
    hiddenimports=['fastapi', 'pydantic', 'uvicorn'] + collect_submodules('uvicorn') + collect_submodules('ruaccent'),
    hookspath=[],
    runtime_hooks=[],
    # ruaccent needs transformers/onnxruntime only; its optional torch/pandas/
    # diffusers/gradio backends must not bloat the exe (they are import-guarded).
    excludes=['torch', 'torchvision', 'torchaudio', 'diffusers', 'gradio', 'gradio_client',
              'pandas', 'scipy', 'sklearn', 'accelerate', 'bitsandbytes', 'numba', 'llvmlite',
              'sympy', 'networkx', 'numexpr', 'tables', 'pyarrow', 'matplotlib'],
)

# CPU-only ONNX + YO tokenizer: drop GPU/audio DLLs pulled by optional hooks.
_DROP = ('\\torch\\lib\\', 'onnxruntime_providers_cuda', 'onnxruntime_providers_tensorrt',
         '\\av.libs\\', '\\_soundfile_data\\', 'onnx_cpp2py_export')
a.binaries = [x for x in a.binaries if not any(s in x[1].lower() for s in _DROP)]

pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name='PreBook',
    debug=False,
    strip=False,
    upx=False,
    console=False,
    icon=None,
)
