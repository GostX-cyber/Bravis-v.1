param(
  [string]$BravisUrl = "http://127.0.0.1:8765"
)
$ErrorActionPreference = "Stop"
$edge = @(
  "$env:ProgramFiles(x86)\Microsoft\Edge\Application\msedge.exe",
  "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe",
  "$env:LOCALAPPDATA\Microsoft\Edge\Application\msedge.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $edge) { throw "Microsoft Edge was not found. Install Edge or create a browser shortcut manually." }
$startup = [Environment]::GetFolderPath("Startup")
$desktop = [Environment]::GetFolderPath("Desktop")
$wsh = New-Object -ComObject WScript.Shell
foreach ($folder in @($startup,$desktop)) {
  $shortcut = $wsh.CreateShortcut((Join-Path $folder "Bravis Web.lnk"))
  $shortcut.TargetPath = $edge
  $shortcut.Arguments = "--app=$BravisUrl"
  $shortcut.WorkingDirectory = Split-Path $edge
  $shortcut.Description = "Open Bravis personal AI"
  $shortcut.Save()
}
Write-Host "Bravis Web shortcut created on Desktop and in Startup."
Write-Host "It opens $BravisUrl when you sign in. Remove Bravis Web.lnk from Startup to disable it."
