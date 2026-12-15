"""Updating Atlas with a way back: when you press Update now, Atlas downloads the new installer from GitHub, checks it
is exactly the file published (its SHA-256 fingerprint must match the one GitHub lists), and keeps the installer of
the version you have now. Then a small helper, running on its own, closes Atlas, installs the new version, starts it
and runs the self-test. If installing fails or the self-test does not pass, the helper puts the previous version
back by itself. The result is shown the next time you open Atlas.

Nothing is installed without your press, nothing from anywhere but GitHub, and never a file whose fingerprint is
unknown or wrong.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import httpx

from .tools import ToolError

GITHUB = ("https://github.com/",)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def installer_of(release: dict, client: httpx.Client | None = None) -> tuple[str, str]:
    """(download link, expected SHA-256) of a release's installer. The fingerprint comes from GitHub's own listing of
    the file, or a checksum file published with the release; with neither, there is no update."""
    assets = release.get("assets") or []
    exe = next((a for a in assets if re.fullmatch(r"Atlas-Setup-[\w.-]+\.exe", str(a.get("name", "")))), None)
    if exe is None:
        raise ToolError("That release has no Atlas installer.")
    url = str(exe.get("browser_download_url", ""))
    if not url.startswith(GITHUB):
        raise ToolError("The installer is not on GitHub, so Atlas will not use it.")
    digest = str(exe.get("digest") or "")
    if digest.startswith("sha256:") and re.fullmatch(r"[0-9a-f]{64}", digest[7:]):
        return url, digest[7:]
    sums = next((a for a in assets if str(a.get("name", "")).upper() in ("SHA256SUMS", "SHA256SUMS.TXT",
                                                                       f"{exe['name']}.sha256".upper())), None)
    if sums is not None and str(sums.get("browser_download_url", "")).startswith(GITHUB):
        own = client is None
        client = client or httpx.Client(timeout=30, follow_redirects=True)
        try:
            text = client.get(sums["browser_download_url"]).text
        finally:
            if own:
                client.close()
        for line in text.splitlines():
            parts = line.replace("*", " ").split()
            if len(parts) == 2 and parts[1] == exe["name"] and re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
                return url, parts[0].lower()
            if len(parts) == 1 and re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
                return url, parts[0].lower()
    raise ToolError("GitHub lists no fingerprint (SHA-256) for that installer, so Atlas will not install it.")


def download(url: str, expected: str, dest: Path, client: httpx.Client | None = None) -> Path:
    """Download to dest and keep it only if its SHA-256 is the expected one."""
    if not url.startswith(GITHUB):
        raise ToolError("Atlas only downloads its installer from GitHub.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    own = client is None
    client = client or httpx.Client(timeout=120, follow_redirects=True, headers={"User-Agent": "Atlas updater"})
    try:
        with client.stream("GET", url) as r:
            if r.status_code != 200:
                raise ToolError(f"The download failed (status {r.status_code}).")
            with open(part, "wb") as f:
                for chunk in r.iter_bytes():
                    f.write(chunk)
    except httpx.HTTPError as exc:
        part.unlink(missing_ok=True)
        raise ToolError("The download failed; check the internet connection and try again.") from exc
    finally:
        if own:
            client.close()
    if sha256(part) != expected.lower():
        part.unlink(missing_ok=True)
        raise ToolError("The downloaded installer is not the published file (its fingerprint differs), so it was "
                        "deleted and nothing was installed.")
    part.replace(dest)
    return dest


def _q(x) -> str:
    return "'" + str(x).replace("'", "''") + "'"


def helper_script(new: Path, old: Path | None, app: Path, data: Path, result: Path, new_version: str) -> str:
    """The PowerShell helper that installs, checks and, if needed, puts the old version back."""
    return f"""
$ErrorActionPreference = 'Continue'
$new = {_q(new)}; $old = {_q(old or '')}; $app = {_q(app)}; $data = {_q(data)}; $result = {_q(result)}
$version = {_q(new_version)}
try {{ Start-Transcript -Path (Join-Path (Split-Path $result) 'helper.log') -Force | Out-Null }} catch {{ }}
function Port {{ try {{ [int](Get-Content (Join-Path $data 'port.txt') -ErrorAction Stop) }} catch {{ 8765 }} }}
function Up {{ try {{ (Invoke-RestMethod "http://127.0.0.1:$(Port)/api/health" -TimeoutSec 2).app -eq 'atlas' }} catch {{ $false }} }}
function StopAtlas {{
  if (Up) {{ Start-Process $app -ArgumentList '--stop' -Wait -WindowStyle Hidden }}
  for ($i = 0; $i -lt 60 -and (Up); $i++) {{ Start-Sleep 1 }}
}}
function Install($setup) {{
  if (-not $setup -or -not (Test-Path $setup)) {{ return $false }}
  $p = Start-Process $setup -ArgumentList '/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART' -PassThru
  if (-not $p.WaitForExit(900000)) {{ return $false }}
  return ($p.ExitCode -eq 0)
}}
function StartAndCheck {{
  Start-Process $app
  for ($i = 0; $i -lt 90 -and -not (Up); $i++) {{ Start-Sleep 1 }}
  if (-not (Up)) {{ return $false }}
  try {{
    $t = Invoke-RestMethod -Method Post "http://127.0.0.1:$(Port)/api/selftest" -Headers @{{ 'x-atlas-client' = '1' }} -ContentType 'application/json' -Body '{{}}' -TimeoutSec 120
    return ($t.total -gt 0 -and $t.passed -eq $t.total)
  }} catch {{ return $false }}
}}
function Say($ok, $back, $note) {{
  @{{ ok = $ok; rolled_back = $back; version = $version; note = $note; at = [DateTimeOffset]::Now.ToUnixTimeSeconds() }} |
    ConvertTo-Json | Out-File -FilePath $result -Encoding utf8
}}
StopAtlas
if ((Install $new) -and (StartAndCheck)) {{ Say $true $false "Updated to $version; the self-test passed."; exit 0 }}
StopAtlas
if (Install $old) {{
  $ok = StartAndCheck
  Say $false $true ("The update to $version did not pass its checks, so the previous version was put back" + $(if ($ok) {{ '.' }} else {{ ', but it did not answer either: run Repair Atlas.' }}))
}} else {{
  Say $false $false "The update to $version failed and there was no previous installer to put back: install Atlas again from the website."
  Start-Process $app
}}
exit 1
"""


def launch(new: Path, old: Path | None, app: Path, data: Path, new_version: str) -> Path:
    """Start the helper on its own (it outlives Atlas, which it closes); returns where its result will be."""
    if sys.platform != "win32":
        raise ToolError("Updating installs the Windows installer, so it works on Windows only.")
    result = data / "updates" / "last.json"
    result.parent.mkdir(parents=True, exist_ok=True)  # the helper writes its result (and its log) here
    result.unlink(missing_ok=True)
    script = Path(tempfile.mkdtemp(prefix="atlas-update-")) / "update.ps1"
    script.write_text(helper_script(new, old, app, data, result, new_version), encoding="utf-8-sig")
    # its own (hidden) console, independent of Atlas: Windows PowerShell does not start reliably without one
    flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    info = None
    if hasattr(subprocess, "STARTUPINFO"):
        info = subprocess.STARTUPINFO()
        info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        info.wShowWindow = 0  # hidden
    subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script)],
                     creationflags=flags, startupinfo=info, close_fds=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print(f"Update helper started: {script}", flush=True)
    return result


def last_result(data: Path) -> dict | None:
    try:
        return json.loads((data / "updates" / "last.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
