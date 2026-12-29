# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller specification for WolfKatharsis (onedir for instant startup)."""

from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

spec_dir = Path(SPECPATH)
repo_root = spec_dir.parent

datas = [
    (str(repo_root / "frontend" / "dist"), "frontend/dist"),
    (str(repo_root / "src" / "dqt" / "rules"), "dqt/rules"),
]
datas += collect_data_files("ftfy")
datas += collect_data_files("phonenumbers")

hiddenimports = [
    "api_server",
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
]
hiddenimports += collect_submodules("dqt")

icon_path = repo_root / "packaging" / "assets" / "wolfkatharsis.ico"

a = Analysis(
    [str(repo_root / "launch_dqt.py")],
    pathex=[str(repo_root), str(repo_root / "src")],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="WolfKatharsis",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(icon_path) if icon_path.is_file() else None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="WolfKatharsis",
)
