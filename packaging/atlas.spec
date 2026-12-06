# PyInstaller spec. Build from the repository root:  pyinstaller --noconfirm packaging/atlas.spec
# Makes dist/Atlas/ with Atlas.exe (the app, no console window) and atlas-cli.exe (same program, with a console, for
# `atlas-cli mcp list|add|doctor ...`). A folder app, not one big file: it starts faster and antivirus programs are
# much less likely to block it.
import os
from PyInstaller.utils.hooks import collect_submodules, collect_data_files

root = os.path.abspath(os.path.join(SPECPATH, ".."))
icon = os.path.join(SPECPATH, "icon.ico")
datas = [(os.path.join(root, "atlas", "ui"), os.path.join("atlas", "ui"))]
datas += collect_data_files("anthropic") + collect_data_files("certifi")
hidden = collect_submodules("uvicorn") + collect_submodules("atlas") + collect_submodules("anthropic") \
    + collect_submodules("httpx2") + collect_submodules("comtypes") + collect_submodules("pystray") \
    + ["PIL.PngImagePlugin", "PIL.JpegImagePlugin"]
datas += collect_data_files("docx") + collect_data_files("pptx") + collect_data_files("openpyxl") + collect_data_files("fpdf")

a = Analysis([os.path.join(SPECPATH, "entry.py")], pathex=[root], datas=datas, hiddenimports=hidden,
             excludes=["tkinter", "pytest"])
pyz = PYZ(a.pure)
app = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Atlas", console=False, icon=icon)
cli = EXE(pyz, a.scripts, [], exclude_binaries=True, name="atlas-cli", console=True, icon=icon)
coll = COLLECT(app, cli, a.binaries, a.datas, name="Atlas")
