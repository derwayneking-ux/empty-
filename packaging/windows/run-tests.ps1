# Run every Atlas test on this Windows PC with one command, including the Windows-only ones
# (UI Automation of real Notepad/Calculator windows, Phone Link reading) that the cloud can't run.
#
#   Right-click this file > Run with PowerShell
#   or:  powershell -ExecutionPolicy Bypass -File packaging\windows\run-tests.ps1
#   add  -InstallPython  to let it install Python 3.12 with winget if it is missing (it asks nothing else)
#
# It works in its own folder (%LOCALAPPDATA%\AtlasTests). It does not touch your Atlas settings, keys or memory:
# every test uses a temporary folder. For about a minute it opens and types into Notepad and Calculator windows;
# leave the mouse and keyboard alone until it says it is done.
# The report is written to %USERPROFILE%\.atlas\test-report\TEST_REPORT.md (Claude can read it from there).

param([switch]$InstallPython)
$ErrorActionPreference = "Stop"
$Repo = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$Work = Join-Path $env:LOCALAPPDATA "AtlasTests"
$Out = Join-Path $env:USERPROFILE ".atlas\test-report"
New-Item -ItemType Directory -Force -Path $Work, $Out | Out-Null

function Find-Python {
    foreach ($c in @(@("py", "-3.12"), @("py", "-3.13"), @("py", "-3.11"), @("python"))) {
        try {
            $v = & $c[0] $c[1..9] -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
            if ($LASTEXITCODE -eq 0 -and [version]$v -ge [version]"3.11") { return ,$c }
        } catch {}
    }
    return $null
}

$py = Find-Python
if (-not $py) {
    if ($InstallPython) {
        Write-Host "Installing Python 3.12 with winget..."
        winget install --id Python.Python.3.12 -e --accept-source-agreements --accept-package-agreements
        $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
        $py = Find-Python
    }
    if (-not $py) {
        Write-Host "Python 3.11 or newer is needed. Run this again with -InstallPython, or install it from python.org." -ForegroundColor Yellow
        exit 2
    }
}

$venv = Join-Path $Work "venv"
if (-not (Test-Path (Join-Path $venv "Scripts\python.exe"))) {
    Write-Host "Making a private Python environment in $venv ..."
    & $py[0] $py[1..9] -m venv $venv
}
$vpy = Join-Path $venv "Scripts\python.exe"
Write-Host "Installing Atlas's test requirements (first time takes a few minutes)..."
& $vpy -m pip install -q --upgrade pip
& $vpy -m pip install -q -e (Join-Path $Repo "core[dev]")
& $vpy -m playwright install chromium | Out-Null

if ((Get-Command npm -ErrorAction SilentlyContinue) -and -not (Test-Path (Join-Path $Repo "desktop\node_modules"))) {
    Push-Location (Join-Path $Repo "desktop"); npm ci --silent; Pop-Location
}

Write-Host "Running every test. Leave the mouse and keyboard alone for a minute..." -ForegroundColor Cyan
Push-Location $Repo
& $vpy (Join-Path $Repo "core\scripts\test_report.py") --out $Out --reruns 2
$code = $LASTEXITCODE
Pop-Location
Write-Host ""
Write-Host "Done. Report: $Out\TEST_REPORT.md" -ForegroundColor Green
exit $code
