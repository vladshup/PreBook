# -*- mode: python ; coding: utf-8 -*-
import sys
from PyInstaller.utils.hooks import collect_submodules

sys.setrecursionlimit(10000)

a = Analysis(
    ['web_gui.py'],
    pathex=['.'],
    binaries=[],
    datas=[('static', 'static')],
    hiddenimports=['fastapi', 'pydantic', 'uvicorn'] + collect_submodules('uvicorn'),
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
)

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
