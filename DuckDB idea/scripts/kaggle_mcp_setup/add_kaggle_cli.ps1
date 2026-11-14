# Adds the "kaggle-cli" local MCP server to Claude Desktop, reusing the token already saved for kaggle-local.
# Also restores any MCP servers from the earlier backup that are missing now.
$ErrorActionPreference = 'Stop'
Write-Host "== Adding kaggle-cli to Claude Desktop ==" -ForegroundColor Cyan
$path = Join-Path $env:APPDATA 'Claude\claude_desktop_config.json'
$config = Get-Content $path -Raw | ConvertFrom-Json
$token = $null
if ($config.mcpServers.PSObject.Properties['kaggle-local']) { $token = ($config.mcpServers.'kaggle-local'.env.KAGGLE_AUTH -replace '^Bearer\s+','').Trim() }
if (-not $token -or -not $token.StartsWith('KGAT_')) {
  $secure = Read-Host "Paste your Kaggle API token (KGAT_...)" -AsSecureString
  $token = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)).Trim()
}
$uv = (Get-Command uv -ErrorAction SilentlyContinue).Source
if (-not $uv) { $uv = Join-Path $env:USERPROFILE '.local\bin\uv.exe' }
if (-not (Test-Path $uv)) { Write-Host "uv not found. Install it: powershell -c ""irm https://astral.sh/uv/install.ps1 | iex""" -ForegroundColor Red; Read-Host "Enter to exit"; exit 1 }
$server = Join-Path $PSScriptRoot 'kaggle_cli_server.py'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..\..')).Path
$entry = [pscustomobject]@{
  command = $uv
  args = @('run','--no-project','--with','kaggle','--with','mcp','--with','six','python',$server)
  env = [pscustomobject]@{ KAGGLE_API_TOKEN = $token; KAGGLE_WORK_ROOT = $root }
}
# Pre-download the Kaggle client and test the token (so Claude does not time out on first start)
Write-Host "Downloading the Kaggle client and testing your token (first time can take 1-2 minutes)..." -ForegroundColor Cyan
$env:KAGGLE_API_TOKEN = $token
$ErrorActionPreference = 'Continue'
$test = "import sys; from kaggle.cli import main; sys.argv=['kaggle','datasets','list','--mine']; main()"
$out = & $uv run --no-project --with kaggle --with mcp --with six python -c $test 2>&1 | Out-String
$out = $out -replace 'KGAT_[A-Za-z0-9]+','KGAT_***'
Write-Host $out
if ($LASTEXITCODE -ne 0) { Write-Host "Kaggle test FAILED (see above). Send a screenshot of this window." -ForegroundColor Red } else { Write-Host "Kaggle token works." -ForegroundColor Green }
$ErrorActionPreference = 'Stop'
Copy-Item $path "$path.before_kaggle_cli" -Force
if ($config.mcpServers.PSObject.Properties['kaggle-cli']) { $config.mcpServers.'kaggle-cli' = $entry } else { $config.mcpServers | Add-Member -NotePropertyName 'kaggle-cli' -NotePropertyValue $entry }
$backup = "$path.backup"
if (Test-Path $backup) {
  $old = Get-Content $backup -Raw | ConvertFrom-Json
  if ($old.mcpServers) { foreach ($p in $old.mcpServers.PSObject.Properties) {
    if (-not $config.mcpServers.PSObject.Properties[$p.Name]) { $config.mcpServers | Add-Member -NotePropertyName $p.Name -NotePropertyValue $p.Value; Write-Host "Restored: $($p.Name)" } } }
}
[IO.File]::WriteAllText($path, ($config | ConvertTo-Json -Depth 20), (New-Object Text.UTF8Encoding $false))
Write-Host "Done. Project root for kaggle-cli: $root" -ForegroundColor Green
Write-Host "Now fully quit Claude (tray icon -> Quit) and reopen it." -ForegroundColor Green
Read-Host "Press Enter to close"
