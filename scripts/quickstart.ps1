$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
if (-not (Test-Path ".venv/Scripts/python.exe")) {
  py -3 -m venv .venv
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  & .venv/Scripts/python.exe -m pip install -r requirements.txt
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
$installBrowser = $env:MEDAEVORA_EVIDENCE_INSTALL_BROWSER
if ($null -eq $installBrowser) { $installBrowser = $env:METASEARCH_INSTALL_BROWSER }
if ($installBrowser -eq "1") {
  & .venv/Scripts/python.exe -m playwright install chromium
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
& .venv/Scripts/python.exe -m medaevora_evidence studio serve @args
exit $LASTEXITCODE
