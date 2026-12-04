# PyInstaller spec for the packaged Atlas app. Build from the repository root:
#   pyinstaller --noconfirm packaging/atlas.spec
# Produces dist/Atlas/ (a folder app). The Windows installer wraps that folder.
import os
from PyInstaller.utils.hooks import collect_all, collect_submodules

root = os.path.abspath(os.path.join(SPECPATH, ".."))
datas = [(os.path.join(root, "desktop", "dist"), "ui"), (os.path.join(root, ".env.example"), "."),
         # Bundled skill packs (with their licences), game-dev catalogues and the prompt library
         (os.path.join(root, "core", "atlas_core", "data"), os.path.join("atlas_core", "data"))]
binaries = []
hiddenimports = collect_submodules("uvicorn") + collect_submodules("atlas_core")
import sys
for pkg in ("yaml", "playwright", "mss", "anthropic", "httpx", "pypdf", "kokoro_onnx", "espeakng_loader", "phonemizer", "onnxruntime", "dlinfo", "joblib") + (("uiautomation", "comtypes", "pystray", "PIL", "winrt") if sys.platform == "win32" else ()):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

icon = os.path.join(root, "desktop", "src-tauri", "icons", "icon.ico")
if os.path.exists(icon):
    datas.append((icon, "."))  # the tray icon

a = Analysis([os.path.join(SPECPATH, "atlas_entry.py")], pathex=[os.path.join(root, "core")], binaries=binaries,
             datas=datas, hiddenimports=hiddenimports, excludes=["tkinter", "pytest"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Atlas", console=False,
          icon=icon if os.path.exists(icon) else None)
coll = COLLECT(exe, a.binaries, a.datas, name="Atlas")
