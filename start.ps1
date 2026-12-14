# Starts the Bricked No More hub, and Matterbridge too with -Matter.
# Each runs in its own minimized window; close the window to stop it.
# With -Open, it also opens the dashboard in your browser once the hub is answering.
param([switch]$Matter, [switch]$Open)
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
# Skip anything already running, so a second click (or a startup shortcut) never starts a duplicate.
function Test-Listening($port) { [bool](Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) }
if (Test-Listening 8765) { Write-Host "Hub already running" }
else { Start-Process powershell -WindowStyle Minimized -ArgumentList "-NoExit", "-Command", "`$host.UI.RawUI.WindowTitle='Bricked No More hub'; python -u '$here\hub\bnm_hub.py'" }
if ($Matter) {
  if (Test-Listening 8283) { Write-Host "Matterbridge already running" }
  else {
    Start-Sleep -Seconds 3
    # cmd, not powershell: a new PowerShell window may refuse npm's matterbridge.ps1 shim (execution policy)
    Start-Process cmd -WindowStyle Minimized -ArgumentList "/k", "title Matterbridge && matterbridge -bridge"
  }
  Write-Host "Matterbridge page: http://localhost:8283"
}
Write-Host "Dashboard:         http://localhost:8765"
if ($Open) {
  for ($i = 0; $i -lt 30 -and -not (Test-Listening 8765); $i++) { Start-Sleep -Milliseconds 500 }
  Start-Process "http://localhost:8765"
}
