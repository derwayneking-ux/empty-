#!/usr/bin/env bash
# Build Atlas-Setup-<version>.exe on Ubuntu 24.04 without a Windows machine (used 26 Nov 2026 while GitHub's free
# Windows minutes were used up). Windows Python comes from conda-forge via micromamba and runs under Wine; the
# installer is NSIS (packaging/windows/atlas.nsi), since Inno Setup can't be downloaded from the build container.
# Result is NOT tested on real Windows by this script: test it there before trusting it.
set -euo pipefail
W=${WORK:-$PWD/.winbuild}; REPO=$(cd "$(dirname "$0")/../.." && pwd)
mkdir -p "$W" /run/user/0 && cd "$W"
sudo dpkg --add-architecture i386 2>/dev/null || dpkg --add-architecture i386
apt-get install -y wine64 wine32:i386 nsis
[ -x mm/bin/micromamba ] || { mkdir -p mm; curl -sL -o mm.tar.bz2 https://conda.anaconda.org/conda-forge/linux-64/micromamba-2.10.0-0.tar.bz2; tar xjf mm.tar.bz2 -C mm; }
MAMBA_ROOT_PREFIX=$W/mroot ./mm/bin/micromamba create -y -p "$W/winpy" --platform win-64 -c conda-forge python=3.12
# pip isn't in a cross-created env: unpack the pip wheel into it.
python3 -m pip download -q pip --no-deps -d whl && python3 -c "import zipfile,glob;zipfile.ZipFile(glob.glob('whl/pip-*.whl')[0]).extractall('winpy/Lib/site-packages')"
# Wine 9 lacks KERNEL32.CopyFile2: make shutil skip it only when running under Wine (real Windows unaffected).
python3 - <<'P'
p='winpy/Lib/shutil.py'; s=open(p).read()
if '_under_wine' not in s:
    s=s.replace('    if hasattr(_winapi, "CopyFile2"):','    if hasattr(_winapi, "CopyFile2") and not _under_wine():',1)
    s=s.replace('def copy2(','def _under_wine():\n    try:\n        import ctypes\n        return hasattr(ctypes.WinDLL("ntdll"), "wine_get_version")\n    except Exception:\n        return False\n\n\ndef copy2(',1)
    open(p,'w').write(s)
P
rm -rf src && mkdir src && git -C "$REPO" archive HEAD | tar x -C src
(cd src/desktop && npm ci && npm run build && rm -rf node_modules)
export WINEPREFIX=$W/pfx WINEDEBUG=-all XDG_RUNTIME_DIR=/run/user/0 WINEDLLOVERRIDES="ucrtbase=n,b" WINEPATH="Z:${W//\//\\}\\winpy\\Library\\bin"
wine wineboot -i </dev/null 2>&1 | cat >/dev/null || true
cd src
# Wine's Python needs a real stdin and a pipe (not a file) for output.
wine ../winpy/python.exe -m pip install ./core pyinstaller </dev/null 2>&1 | cat
wine ../winpy/python.exe -m PyInstaller --noconfirm packaging/atlas.spec </dev/null 2>&1 | cat
V=$(grep -m1 __version__ core/atlas_core/__init__.py | cut -d'"' -f2)
makensis -DAppVersion="$V" packaging/windows/atlas.nsi
sha256sum dist/Atlas-Setup-"$V".exe
