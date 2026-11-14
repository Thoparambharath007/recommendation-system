# Adds the Kaggle MCP server (token auth) to Claude Desktop. The token is typed here and saved only on this PC.
$ErrorActionPreference = 'Stop'
Write-Host "== Kaggle MCP setup for Claude Desktop ==" -ForegroundColor Cyan
if (-not (Get-Command npx -ErrorAction SilentlyContinue)) {
  Write-Host "Node.js is not installed. Opening nodejs.org - install the LTS version, then run this again." -ForegroundColor Yellow
  Start-Process "https://nodejs.org/en/download"; Read-Host "Press Enter to exit"; exit 1
}
$secure = Read-Host "Paste your NEW Kaggle API token (starts with KGAT_)" -AsSecureString
$token = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)).Trim()
if (-not $token.StartsWith('KGAT_')) { Write-Host "That does not look like a KGAT_ token." -ForegroundColor Red; Read-Host "Press Enter to exit"; exit 1 }
$dir = Join-Path $env:APPDATA 'Claude'; New-Item -ItemType Directory -Force -Path $dir | Out-Null
$path = Join-Path $dir 'claude_desktop_config.json'
if (Test-Path $path) {
  Copy-Item $path "$path.backup" -Force
  $raw = Get-Content $path -Raw
  $config = if ($raw.Trim()) { $raw | ConvertFrom-Json } else { [pscustomobject]@{} }
} else { $config = [pscustomobject]@{} }
if (-not $config.PSObject.Properties['mcpServers']) { $config | Add-Member -NotePropertyName mcpServers -NotePropertyValue ([pscustomobject]@{}) }
$server = [pscustomobject]@{
  command = 'npx'
  args = @('-y','mcp-remote','https://www.kaggle.com/mcp','--header','Authorization:${KAGGLE_AUTH}')
  env = [pscustomobject]@{ KAGGLE_AUTH = "Bearer $token" }
}
if ($config.mcpServers.PSObject.Properties['kaggle-local']) { $config.mcpServers.'kaggle-local' = $server }
else { $config.mcpServers | Add-Member -NotePropertyName 'kaggle-local' -NotePropertyValue $server }
[IO.File]::WriteAllText($path, ($config | ConvertTo-Json -Depth 20), (New-Object Text.UTF8Encoding $false))
Write-Host "Saved to $path" -ForegroundColor Green
Write-Host "Now fully quit Claude (tray icon -> Quit), reopen it, and start a new chat in the SDC project." -ForegroundColor Green
Read-Host "Press Enter to close"
