# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller specification for VoicePanel Windows 11 standalone bundle."""

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

sd_datas = collect_data_files("_sounddevice_data")
sd_bins = collect_dynamic_libs("_sounddevice_data")

a = Analysis(
    ["voicepanel_win.py"],
    pathex=["."],
    binaries=sd_bins,
    datas=[
        ("voicepanel.svg", "."),
        ("voicepanel.ico", "."),
    ] + sd_datas,
    hiddenimports=[
        "audio_engine",
        "sounddevice",
        "_sounddevice_data",
        "cffi",
        "PySide6.QtSvg",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "gi",
        "cairo",
        "tkinter",
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineWidgets",
        "PySide6.Qt3DCore",
        "PySide6.QtMultimedia",
        "PySide6.QtQuick",
        "PySide6.QtQml",
        "PySide6.QtSql",
        "PySide6.QtNetwork",
        "PySide6.QtPdf",
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="VoicePanel",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="voicepanel.ico",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="VoicePanel",
)
