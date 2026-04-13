# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['aw_qt\\__main__.py'],
    pathex=[],
    binaries=[],
    datas=[('resources\\aw-qt.desktop', '.'), ('media', 'media')],
    hiddenimports=['aw_qt.login_dialog', 'aw_qt.onetracker_sync'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='aw-qt',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['C:\\Users\\Pc\\Desktop\\onetracer-destop\\aw-qt\\media\\logo\\logo.ico'],
    contents_directory='.',
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='aw-qt',
)
