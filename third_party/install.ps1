# Fetch the projects combined into Atlas into third_party\src\. Arguments are passed on; see install.py --help.
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
$py = if (Get-Command py -ErrorAction SilentlyContinue) { "py" } else { "python" }
& $py third_party/install.py @args
exit $LASTEXITCODE
