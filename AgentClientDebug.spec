# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['desktop_main.py'],
    pathex=[],
    binaries=[],
    datas=[('csagent', 'csagent'), ('data', 'data'), ('tools', 'tools')],
    hiddenimports=['csagent.desktop', 'csagent.web.app', 'csagent.web.page'],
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
    a.binaries,
    a.datas,
    [],
    name='AgentClientDebug',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
