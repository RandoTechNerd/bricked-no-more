# Starts the Bricked No More hub, and Matterbridge too with -Matter.
# Each runs in its own minimized window; close the window to stop it.
param([switch]$Matter)
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
Start-Process powershell -WindowStyle Minimized -ArgumentList "-NoExit", "-Command", "`$host.UI.RawUI.WindowTitle='Bricked No More hub'; python -u '$here\hub\bnm_hub.py'"
if ($Matter) {
  Start-Sleep -Seconds 3
  # cmd, not powershell: a new PowerShell window may refuse npm's matterbridge.ps1 shim (execution policy)
  Start-Process cmd -WindowStyle Minimized -ArgumentList "/k", "title Matterbridge && matterbridge -bridge"
  Write-Host "Matterbridge page: http://localhost:8283"
}
Write-Host "Dashboard:         http://localhost:8765"
